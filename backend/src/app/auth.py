import hashlib
import hmac
import logging
import secrets
import uuid
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Annotated, Literal
from urllib.parse import urlencode

import httpx
from cryptography.fernet import Fernet, InvalidToken
from fastapi import APIRouter, Depends, Header, HTTPException, Request, Response
from fastapi.responses import JSONResponse, RedirectResponse
from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from .config import Settings, get_settings
from .database import get_session, get_session_factory
from .models import AuthSession, GitHubCredential, OAuthFlow, OAuthIdentity, User

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/api/auth", tags=["authentication"])
Session = Annotated[AsyncSession, Depends(get_session)]
SESSION_COOKIE = "cloned_chat_session"
FLOW_COOKIE = "cloned_chat_oauth"
SESSION_TTL = timedelta(days=30)
FLOW_TTL = timedelta(minutes=10)
Provider = Literal["google", "github"]


@dataclass(frozen=True)
class AuthenticatedUser:
    id: uuid.UUID
    email: str
    display_name: str


def _digest(value: str) -> str:
    return hashlib.sha256(value.encode()).hexdigest()


def _cipher(settings: Settings) -> Fernet:
    key = settings.github_token_encryption_key.get_secret_value()
    if not key:
        raise RuntimeError("GITHUB_TOKEN_ENCRYPTION_KEY must be configured")
    try:
        return Fernet(key.encode())
    except (ValueError, TypeError) as exc:
        raise RuntimeError("GITHUB_TOKEN_ENCRYPTION_KEY must be a Fernet key") from exc


def _client_credentials(provider: Provider, settings: Settings) -> tuple[str, str]:
    if provider == "google":
        client_id = settings.google_oauth_client_id
        secret = settings.google_oauth_client_secret
    else:
        client_id = settings.github_oauth_client_id
        secret = settings.github_oauth_client_secret
    if not client_id or not secret or not secret.get_secret_value():
        raise HTTPException(503, f"{provider.title()} sign-in is not configured")
    return client_id, secret.get_secret_value()


def _callback_url(provider: Provider, settings: Settings) -> str:
    return f"{settings.oauth_redirect_base_url}/api/auth/{provider}/callback"


async def get_optional_user(request: Request) -> AuthenticatedUser | None:
    token = request.cookies.get(SESSION_COOKIE)
    if not token:
        return None
    if not get_settings().auth_account_access_enabled:
        raise HTTPException(503, "Account access is temporarily unavailable")
    async with get_session_factory()() as session:
        auth_session = await session.scalar(
            select(AuthSession).where(
                AuthSession.token_hash == _digest(token),
                AuthSession.expires_at > datetime.now(UTC),
            )
        )
        if auth_session is None:
            return None
        user = await session.get(User, auth_session.user_id)
        if user is None:
            return None
        return AuthenticatedUser(user.id, user.email, user.display_name)


async def get_required_user(request: Request) -> AuthenticatedUser:
    user = await get_optional_user(request)
    if user is None:
        raise HTTPException(401, "Sign in is required")
    return user


def require_expected_identity(expected_identity: str, user: AuthenticatedUser | None) -> None:
    current_identity = str(user.id) if user else "guest"
    if expected_identity != current_identity:
        raise HTTPException(
            409,
            detail={
                "code": "AUTH_STATE_CHANGED",
                "message": "Account state changed. Refresh the page before continuing.",
            },
        )


def _set_cookie(response: Response, key: str, value: str, settings: Settings, max_age: int) -> None:
    response.set_cookie(
        key,
        value,
        max_age=max_age,
        httponly=True,
        secure=settings.auth_cookie_secure,
        samesite="lax",
        path="/",
    )


def _clear_cookie(response: Response, key: str, settings: Settings) -> None:
    response.delete_cookie(
        key, httponly=True, secure=settings.auth_cookie_secure, samesite="lax", path="/"
    )


def _redirect(settings: Settings, *, success: str | None = None, error: str | None = None):
    query = {"auth": success} if success else {"auth_error": error}
    return RedirectResponse(f"{settings.auth_frontend_url.rstrip('/')}/?{urlencode(query)}")


async def _start_flow(
    provider: Provider,
    mode: Literal["login", "link"],
    user: AuthenticatedUser | None,
    session: AsyncSession,
    settings: Settings,
) -> RedirectResponse:
    if not settings.auth_account_access_enabled:
        raise HTTPException(503, "Account access is temporarily unavailable")
    client_id, _ = _client_credentials(provider, settings)
    if mode == "link" and user is None:
        raise HTTPException(401, "Sign in before connecting GitHub")
    await session.execute(delete(OAuthFlow).where(OAuthFlow.expires_at <= datetime.now(UTC)))
    browser = secrets.token_urlsafe(32)
    state = secrets.token_urlsafe(32)
    session.add(
        OAuthFlow(
            state_hash=_digest(state),
            browser_hash=_digest(browser),
            provider=provider,
            mode=mode,
            user_id=user.id if mode == "link" and user else None,
            expires_at=datetime.now(UTC) + FLOW_TTL,
        )
    )
    await session.commit()
    base = (
        "https://accounts.google.com/o/oauth2/v2/auth"
        if provider == "google"
        else "https://github.com/login/oauth/authorize"
    )
    params = {
        "client_id": client_id,
        "redirect_uri": _callback_url(provider, settings),
        "response_type": "code",
        "state": state,
        "scope": "openid email profile" if provider == "google" else "read:user user:email",
    }
    if provider == "google":
        params["prompt"] = "select_account"
    response = RedirectResponse(f"{base}?{urlencode(params)}")
    _set_cookie(response, FLOW_COOKIE, browser, settings, int(FLOW_TTL.total_seconds()))
    return response


@router.get("/{provider}/start")
async def start_login(
    provider: Provider, session: Session, settings: Annotated[Settings, Depends(get_settings)]
) -> RedirectResponse:
    return await _start_flow(provider, "login", None, session, settings)


@router.post("/github/link")
async def start_github_link(
    session: Session,
    settings: Annotated[Settings, Depends(get_settings)],
    user: Annotated[AuthenticatedUser | None, Depends(get_optional_user)],
    expected_identity: Annotated[str, Header(alias="X-Expected-Identity", min_length=1)],
) -> JSONResponse:
    require_expected_identity(expected_identity, user)
    flow = await _start_flow("github", "link", user, session, settings)
    response = JSONResponse({"url": flow.headers["location"]})
    response.headers.append("set-cookie", flow.headers["set-cookie"])
    return response


async def _exchange_code(provider: Provider, code: str, settings: Settings) -> dict:
    client_id, client_secret = _client_credentials(provider, settings)
    if provider == "google":
        url = "https://oauth2.googleapis.com/token"
        headers = {"Accept": "application/json"}
    else:
        url = "https://github.com/login/oauth/access_token"
        headers = {"Accept": "application/json"}
    async with httpx.AsyncClient(timeout=10) as client:
        data = {
            "client_id": client_id,
            "client_secret": client_secret,
            "code": code,
            "redirect_uri": _callback_url(provider, settings),
        }
        if provider == "google":
            data["grant_type"] = "authorization_code"
        response = await client.post(
            url,
            headers=headers,
            data=data,
        )
    if response.is_error:
        logger.warning("%s OAuth code exchange failed with HTTP %s", provider, response.status_code)
        raise HTTPException(502, "Sign-in provider could not complete authentication")
    try:
        payload = response.json()
    except ValueError as exc:
        raise HTTPException(502, "Sign-in provider returned an invalid response") from exc
    if not payload.get("access_token"):
        raise HTTPException(400, "Sign-in provider returned no access token")
    return payload


async def _identity(provider: Provider, access_token: str) -> tuple[str, str, str, str | None]:
    headers = {"Authorization": f"Bearer {access_token}", "Accept": "application/json"}
    async with httpx.AsyncClient(timeout=10) as client:
        if provider == "google":
            response = await client.get(
                "https://openidconnect.googleapis.com/v1/userinfo", headers=headers
            )
            if response.is_error:
                raise HTTPException(401, "Google identity could not be verified")
            try:
                data = response.json()
            except ValueError as exc:
                raise HTTPException(502, "Google returned an invalid identity response") from exc
            if not data.get("email_verified") or not data.get("email"):
                raise HTTPException(400, "A verified Google email is required")
            return (
                str(data["sub"]),
                data["email"].strip().lower(),
                data.get("name") or data["email"],
                None,
            )

        response = await client.get("https://api.github.com/user", headers=headers)
        if response.is_error:
            raise HTTPException(401, "GitHub identity could not be verified")
        try:
            data = response.json()
        except ValueError as exc:
            raise HTTPException(502, "GitHub returned an invalid identity response") from exc
        emails = await client.get("https://api.github.com/user/emails", headers=headers)
        verified_email = None
        if emails.is_success:
            email_data = emails.json()
            verified_email = next(
                (
                    item["email"]
                    for item in email_data
                    if item.get("primary") and item.get("verified")
                )
                if isinstance(email_data, list)
                else iter(()),
                None,
            )
        if not verified_email:
            raise HTTPException(400, "A verified GitHub email is required")
        return (
            str(data["id"]),
            verified_email.strip().lower(),
            data.get("name") or data["login"],
            data["login"],
        )


async def _store_github_credential(
    session: AsyncSession, user_id: uuid.UUID, payload: dict, settings: Settings
) -> None:
    cipher = _cipher(settings)
    now = datetime.now(UTC)
    expires_at = (
        now + timedelta(seconds=int(payload["expires_in"])) if payload.get("expires_in") else None
    )
    refresh_expires_at = (
        now + timedelta(seconds=int(payload["refresh_token_expires_in"]))
        if payload.get("refresh_token_expires_in")
        else None
    )
    credential = await session.get(GitHubCredential, user_id)
    if credential is None:
        credential = GitHubCredential(user_id=user_id)
        session.add(credential)
    credential.access_token = cipher.encrypt(payload["access_token"].encode()).decode()
    credential.refresh_token = (
        cipher.encrypt(payload["refresh_token"].encode()).decode()
        if payload.get("refresh_token")
        else None
    )
    credential.expires_at = expires_at
    credential.refresh_token_expires_at = refresh_expires_at


async def _complete_flow(
    provider: Provider,
    state: str,
    code: str,
    request: Request,
    session: AsyncSession,
    settings: Settings,
) -> str:
    if not settings.auth_account_access_enabled:
        raise HTTPException(503, "Account access is temporarily unavailable")
    browser = request.cookies.get(FLOW_COOKIE)
    flow = await session.get(OAuthFlow, _digest(state))
    if (
        not browser
        or flow is None
        or flow.provider != provider
        or flow.expires_at <= datetime.now(UTC)
        or not hmac.compare_digest(flow.browser_hash, _digest(browser))
    ):
        raise HTTPException(400, "OAuth state is invalid or expired")
    await session.delete(flow)
    await session.commit()
    token_data = await _exchange_code(provider, code, settings)
    subject, email, display_name, login = await _identity(provider, token_data["access_token"])
    identity = await session.scalar(
        select(OAuthIdentity).where(
            OAuthIdentity.provider == provider, OAuthIdentity.subject == subject
        )
    )

    if flow.mode == "link":
        current_user = await get_optional_user(request)
        if current_user is None or current_user.id != flow.user_id:
            raise HTTPException(401, "Sign in again before connecting GitHub")
        if identity is not None and identity.user_id != current_user.id:
            raise HTTPException(409, "This GitHub account is already linked to another account")
        existing_provider = await session.scalar(
            select(OAuthIdentity).where(
                OAuthIdentity.provider == provider, OAuthIdentity.user_id == current_user.id
            )
        )
        if existing_provider is not None and existing_provider.subject != subject:
            raise HTTPException(409, "An account from this provider is already linked")
        if identity is None:
            session.add(
                OAuthIdentity(
                    user_id=current_user.id, provider=provider, subject=subject, login=login
                )
            )
        await _store_github_credential(session, current_user.id, token_data, settings)
        await session.commit()
        return "connected"

    user = await session.get(User, identity.user_id) if identity else None
    if user is None:
        existing_email_user = await session.scalar(select(User).where(User.email == email))
        if existing_email_user is not None:
            raise HTTPException(
                409, "Account already exists; sign in and explicitly connect this provider"
            )
        user = User(email=email, display_name=display_name[:200])
        session.add(user)
        await session.flush()
        session.add(OAuthIdentity(user_id=user.id, provider=provider, subject=subject, login=login))
    if provider == "github":
        await _store_github_credential(session, user.id, token_data, settings)
    await session.commit()
    return str(user.id)


@router.get("/{provider}/callback")
async def oauth_callback(
    provider: Provider,
    request: Request,
    session: Session,
    settings: Annotated[Settings, Depends(get_settings)],
    state: str | None = None,
    code: str | None = None,
    error: str | None = None,
) -> RedirectResponse:
    if error or not state or not code:
        browser = request.cookies.get(FLOW_COOKIE)
        if state and browser:
            flow = await session.get(OAuthFlow, _digest(state))
            if (
                flow is not None
                and flow.provider == provider
                and hmac.compare_digest(flow.browser_hash, _digest(browser))
            ):
                await session.delete(flow)
                await session.commit()
        response = _redirect(settings, error="oauth_failed")
        _clear_cookie(response, FLOW_COOKIE, settings)
        return response
    try:
        result = await _complete_flow(provider, state, code, request, session, settings)
    except (HTTPException, httpx.HTTPError, ValueError) as exc:
        await session.rollback()
        logger.warning("%s OAuth callback failed", provider)
        response = _redirect(
            settings,
            error="account_exists"
            if isinstance(exc, HTTPException) and exc.status_code == 409
            else "oauth_failed",
        )
        _clear_cookie(response, FLOW_COOKIE, settings)
        return response
    response = _redirect(settings, success=result if result == "connected" else "signed_in")
    _clear_cookie(response, FLOW_COOKIE, settings)
    if result != "connected":
        token = secrets.token_urlsafe(32)
        user_id = uuid.UUID(result)
        await session.execute(
            delete(AuthSession).where(AuthSession.expires_at <= datetime.now(UTC))
        )
        session.add(
            AuthSession(
                user_id=user_id,
                token_hash=_digest(token),
                expires_at=datetime.now(UTC) + SESSION_TTL,
            )
        )
        await session.commit()
        _set_cookie(response, SESSION_COOKIE, token, settings, int(SESSION_TTL.total_seconds()))
    return response


@router.get("/me")
async def get_me(
    user: Annotated[AuthenticatedUser | None, Depends(get_optional_user)],
) -> dict:
    if user is None:
        return {"user": None, "github": None}
    async with get_session_factory()() as session:
        identity = await session.scalar(
            select(OAuthIdentity).where(
                OAuthIdentity.user_id == user.id, OAuthIdentity.provider == "github"
            )
        )
        google_identity = await session.scalar(
            select(OAuthIdentity).where(
                OAuthIdentity.user_id == user.id, OAuthIdentity.provider == "google"
            )
        )
    return {
        "user": {"id": str(user.id), "email": user.email, "display_name": user.display_name},
        "github": {
            "connected": identity is not None,
            "login": identity.login if identity else None,
            "can_disconnect": google_identity is not None,
        },
    }


@router.post("/logout", status_code=204)
async def logout(
    request: Request,
    response: Response,
    settings: Annotated[Settings, Depends(get_settings)],
) -> Response:
    token = request.cookies.get(SESSION_COOKIE)
    if token:
        async with get_session_factory()() as session:
            auth_session = await session.scalar(
                select(AuthSession).where(AuthSession.token_hash == _digest(token))
            )
            if auth_session:
                await session.delete(auth_session)
                await session.commit()
    _clear_cookie(response, SESSION_COOKIE, settings)
    response.status_code = 204
    return response


@router.delete("/github", status_code=204)
async def disconnect_github(
    session: Session,
    settings: Annotated[Settings, Depends(get_settings)],
    user: Annotated[AuthenticatedUser | None, Depends(get_optional_user)],
    expected_identity: Annotated[str, Header(alias="X-Expected-Identity", min_length=1)],
) -> Response:
    require_expected_identity(expected_identity, user)
    if user is None:
        raise HTTPException(401, "Sign in is required")
    google_identity = await session.scalar(
        select(OAuthIdentity).where(
            OAuthIdentity.user_id == user.id, OAuthIdentity.provider == "google"
        )
    )
    if google_identity is None:
        raise HTTPException(409, "Connect a Google account before disconnecting GitHub")
    identity = await session.scalar(
        select(OAuthIdentity).where(
            OAuthIdentity.user_id == user.id, OAuthIdentity.provider == "github"
        )
    )
    credential = await session.get(
        GitHubCredential, user.id, with_for_update=True, populate_existing=True
    )
    if identity is None:
        raise HTTPException(404, "GitHub is not connected")
    if credential is not None:
        client_id, client_secret = _client_credentials("github", settings)
        try:
            access_token = _cipher(settings).decrypt(credential.access_token.encode()).decode()
        except InvalidToken as exc:
            raise HTTPException(500, "Stored GitHub credential could not be decrypted") from exc
        try:
            async with httpx.AsyncClient(timeout=10) as client:
                response = await client.request(
                    "DELETE",
                    f"https://api.github.com/applications/{client_id}/grant",
                    auth=(client_id, client_secret),
                    json={"access_token": access_token},
                    headers={"Accept": "application/vnd.github+json"},
                )
        except httpx.HTTPError as exc:
            raise HTTPException(502, "GitHub authorization could not be revoked") from exc
        if response.is_error and response.status_code != 404:
            raise HTTPException(502, "GitHub authorization could not be revoked")
        await session.delete(credential)
    await session.delete(identity)
    await session.commit()
    return Response(status_code=204)


async def get_github_access_token(
    session: AsyncSession, user_id: uuid.UUID, settings: Settings
) -> str | None:
    credential = await session.get(
        GitHubCredential, user_id, with_for_update=True, populate_existing=True
    )
    if credential is None:
        return None
    cipher = _cipher(settings)
    now = datetime.now(UTC)
    try:
        if (
            credential.expires_at is None
            or credential.expires_at > now + timedelta(minutes=5)
            or (credential.refresh_token is None and credential.expires_at > now)
        ):
            return cipher.decrypt(credential.access_token.encode()).decode()
        refresh_token = (
            cipher.decrypt(credential.refresh_token.encode()).decode()
            if credential.refresh_token
            else None
        )
    except InvalidToken as exc:
        raise RuntimeError("Stored GitHub credential could not be decrypted") from exc
    if not refresh_token:
        await session.delete(credential)
        await session.commit()
        return None
    if credential.refresh_token_expires_at and credential.refresh_token_expires_at <= now:
        await session.delete(credential)
        await session.commit()
        return None
    client_id, client_secret = _client_credentials("github", settings)
    try:
        async with httpx.AsyncClient(timeout=10) as client:
            response = await client.post(
                "https://github.com/login/oauth/access_token",
                headers={"Accept": "application/json"},
                data={
                    "client_id": client_id,
                    "client_secret": client_secret,
                    "grant_type": "refresh_token",
                    "refresh_token": refresh_token,
                },
            )
    except httpx.HTTPError as exc:
        raise HTTPException(503, "GitHub authorization could not be refreshed") from exc
    try:
        payload = response.json()
    except ValueError:
        payload = {}
    if response.is_error or not payload.get("access_token"):
        if response.status_code in (400, 401):
            await session.delete(credential)
            await session.commit()
            return None
        raise HTTPException(503, "GitHub authorization could not be refreshed")
    credential.access_token = cipher.encrypt(payload["access_token"].encode()).decode()
    if payload.get("refresh_token"):
        credential.refresh_token = cipher.encrypt(payload["refresh_token"].encode()).decode()
    now = datetime.now(UTC)
    credential.expires_at = (
        now + timedelta(seconds=int(payload["expires_in"])) if payload.get("expires_in") else None
    )
    credential.refresh_token_expires_at = (
        now + timedelta(seconds=int(payload["refresh_token_expires_in"]))
        if payload.get("refresh_token_expires_in")
        else credential.refresh_token_expires_at
    )
    await session.commit()
    return payload["access_token"]
