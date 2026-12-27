# template-chat

A modern chatbot: FastAPI backend (`backend/`) + Vite/React frontend (`frontend/`)
with token streaming over Server-Sent Events.

## Quick start

```bash
# Start a local database (choose a local-only password).
export POSTGRES_PASSWORD='<local-password>'
docker compose up -d --wait postgres
cp backend/.env.example backend/.env
# Set DATABASE_URL in backend/.env to match POSTGRES_PASSWORD (URL-encode special characters).

# terminal 1
cd backend && uv sync && uv run alembic upgrade head && uv run uvicorn app.main:app --reload --env-file .env

# terminal 2
cd frontend && npm install && npm run dev
```

Open http://localhost:5173. The backend uses a placeholder echo provider — see
`backend/README.md` to wire up a real LLM.

Conversation history is stored in PostgreSQL. The Compose volume survives container restarts;
deleting the volume deletes the history. Alembic migrations must run before starting the backend.

## Container images

`.github/workflows/cd.yaml` builds multi-arch images on pull requests (without pushing) and
publishes them to GHCR on pushes to `main` and `v*` tags:

- `ghcr.io/<owner>/<repo>-backend` – FastAPI on port 8000
- `ghcr.io/<owner>/<repo>-frontend` – unprivileged nginx on port 8080 serving the static build
  and proxying `/api` to `BACKEND_URL` (default `http://backend:8000`)

```bash
docker network create chat
docker run -d --name backend --network chat --env-file /path/to/backend.env ghcr.io/<owner>/<repo>-backend
docker run -d --network chat -p 8080:8080 ghcr.io/<owner>/<repo>-frontend
```

## Deployment

`.github/workflows/onboarding.yaml` (run manually, once) onboards the app onto
[`pslabs2/infra`](https://github.com/pslabs2/infra)'s Argo CD app of apps, using
`deploy/values.yaml` and the route host `<repo>.pukarsubedi.com`. Afterwards
`apps/<repo>/values.yaml` in the infra repo is the source of truth.

Every push to `main` then deploys automatically: the `deploy` job in
`.github/workflows/cd.yaml` sets the backend and frontend image tags and digests in that file to
the images just published, and Argo CD rolls them out.

Both need the `INFRA_APP_CLIENT_ID` variable and `INFRA_APP_PRIVATE_KEY` secret (a GitHub App
with contents write on infra), or an `INFRA_TOKEN` secret.

**Access control:** Google and GitHub OAuth provide user sessions and private conversation
ownership. Guest chat remains available without signing in; guest conversations are separate from
signed-in users and remain accessible to other guests. Copilot models are only offered to signed-in
users whose linked GitHub authorization has Copilot model access. The API and transcription routes
remain publicly reachable for guest use; use Cloudflare Zero Trust Access if deployment policy
requires restricting the app, and prevent direct-origin bypass. CORS is not authentication.

The companion infra configuration provisions one internal-only PostgreSQL instance and a 10 GiB
`local-path` PVC. Before enabling it, create a `cloned-chat-db` Secret in namespace `cloned-chat`
outside Git containing `POSTGRES_PASSWORD` and `DATABASE_URL`. The URL must use
`postgresql+asyncpg://chat:<url-encoded-password>@cloned-chat-postgres.cloned-chat.svc.cluster.local:5432/chat`
and the password must match `POSTGRES_PASSWORD`. For example, use
`kubectl -n cloned-chat create secret generic cloned-chat-db --from-env-file=/secure/path/db.env`
after creating the namespace and an appropriately protected env file. Do not commit the file.
Create the secret before syncing the infra changes; the backend also requires it. The container
runs migrations at startup, serialized by a PostgreSQL advisory lock. Deploy the application image
after PostgreSQL is ready. The PVC survives pod restarts but is not a backup; local-path storage
does not protect against node/disk loss. Arrange independent backups before relying on the data.

OAuth deployments also need a `cloned-chat-auth` Secret in the same namespace containing
`GOOGLE_OAUTH_CLIENT_ID`, `GOOGLE_OAUTH_CLIENT_SECRET`, `GITHUB_OAUTH_CLIENT_ID`,
`GITHUB_OAUTH_CLIENT_SECRET`, and `GITHUB_TOKEN_ENCRYPTION_KEY`. Set
`OAUTH_REDIRECT_BASE_URL` and `AUTH_FRONTEND_URL` to the browser-visible frontend/API-proxy origin,
and `AUTH_COOKIE_SECURE=true` in the backend environment. OAuth flow cookies are host-only, so
route callback paths through that same public host and proxy `/api/*` to the backend. Register
`https://<app-host>/api/auth/google/callback` and
`https://<app-host>/api/auth/github/callback` as the respective provider callback URLs; using a
separate backend hostname for callbacks will prevent OAuth state validation from receiving its
cookie.
**First authenticated deployment requires a maintenance cutover:** stop and isolate all old
backend instances before enabling account access, then follow the full cutover procedure in
`backend/README.md`. `AUTH_ACCOUNT_ACCESS_ENABLED` defaults to `false` and must remain disabled
until that verification is complete. A rolling deployment over an ownership-unaware version can
expose private history.
The cloned-chat `deploy/values.yaml` now references this Secret; copy that `envFrom` entry into
`apps/cloned-chat/values.yaml` in `pslabs2/infra` after onboarding, and create the Secret outside
Git before syncing. Keep the Fernet encryption key stable and back it up separately: rotating it
without re-encrypting the database makes stored GitHub credentials unreadable. The Copilot SDK
downloads its signed runtime from GitHub Releases on first use, so allow backend egress to GitHub
Releases and provide writable `/tmp` storage in read-only containers.
