import uuid
from types import SimpleNamespace

import anyio

from app import copilot_adapter
from app.config import Settings
from app.schemas import Message


def test_model_discovery_uses_the_user_token_without_cli_auth_fallback(monkeypatch) -> None:
    options = {}

    class Client:
        def __init__(self, **kwargs):
            options.update(kwargs)

        async def __aenter__(self):
            return self

        async def __aexit__(self, *_args):
            return None

        async def list_models(self):
            return [SimpleNamespace(id="gpt-dynamic", name="Dynamic model")]

    monkeypatch.setattr(copilot_adapter, "CopilotClient", Client)
    monkeypatch.setenv("GH_TOKEN", "shared-admin-token")
    models = anyio.run(copilot_adapter.list_copilot_models, "individual-user-token")

    assert models == [("gpt-dynamic", "Dynamic model")]
    assert options["github"] == {
        "token": "individual-user-token",
        "use_logged_in_user": False,
    }
    assert options["mode"] == "empty"
    runtime = options["runtime"]
    assert runtime.env["COPILOT_TELEMETRY_DISABLED"] == "true"
    assert "GH_TOKEN" not in runtime.env
    assert runtime.base_directory is not None
    assert runtime.working_directory == runtime.base_directory


def test_stream_session_allowlists_only_custom_selected_tools(monkeypatch) -> None:
    captured = {}

    class Session:
        def on(self, _handler):
            return lambda: None

        async def send_and_wait(self, _prompt, *, timeout):
            assert timeout == 600

        async def disconnect(self):
            return None

    class Client:
        def __init__(self, **_kwargs):
            pass

        async def __aenter__(self):
            return self

        async def __aexit__(self, *_args):
            return None

        async def create_session(self, **kwargs):
            captured.update(kwargs)
            return Session()

    class Mcp:
        async def get_tools(self, _selected):
            return {}

    monkeypatch.setattr(copilot_adapter, "CopilotClient", Client)
    monkeypatch.setattr(copilot_adapter, "_fit_messages", lambda messages, *_args: messages)
    monkeypatch.setattr(copilot_adapter, "build_knowledge_tools", lambda _settings: [])
    provider = copilot_adapter.CopilotProvider(
        token="user-token",
        model="dynamic-model",
        user_id=uuid.uuid4(),
        settings=Settings(),
        mcp=Mcp(),
    )

    async def run():
        return [
            item
            async for item in provider.stream(
                [Message(role="user", content="hello")],
            )
        ]

    assert anyio.run(run) == []
    tools = captured["tools"]
    assert tools["definitions"]
    assert tools["available_tools"] == [tool.name for tool in tools["definitions"]]
    assert captured["events"] == {"streaming": True}
    assert captured["skills"] == {"enabled": False}
    assert captured["mcp"] == {"enable_apps": False}
    assert captured["state"] == {
        "infinite_sessions": {"enabled": False},
        "memory": {"enabled": False},
    }


def test_runtime_environment_strips_all_shared_github_credentials(monkeypatch) -> None:
    monkeypatch.setenv("COPILOT_GITHUB_TOKEN", "shared-copilot-token")
    monkeypatch.setenv("GH_TOKEN", "shared-gh-token")
    monkeypatch.setenv("GITHUB_TOKEN", "shared-github-token")

    environment = copilot_adapter._runtime_env()

    assert all(
        name not in environment for name in ("COPILOT_GITHUB_TOKEN", "GH_TOKEN", "GITHUB_TOKEN")
    )
    assert environment["COPILOT_TELEMETRY_DISABLED"] == "true"


def test_copilot_errors_explain_recovery_without_returning_provider_details() -> None:
    assert "allowance is exhausted" in copilot_adapter._copilot_error_message(
        RuntimeError("quota exceeded")
    )
    assert "Reconnect GitHub" in copilot_adapter._copilot_error_message(
        RuntimeError("401 token expired")
    )
    assert "no longer available" in copilot_adapter._copilot_error_message(
        RuntimeError("model not found")
    )
    assert "shared-admin-token" not in copilot_adapter._copilot_error_message(
        RuntimeError("request failed")
    )
