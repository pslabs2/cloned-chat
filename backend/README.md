# Backend

FastAPI service managed with [uv](https://docs.astral.sh/uv/).

```bash
uv sync
uv run alembic upgrade head
uv run uvicorn app.main:app --reload --env-file .env   # http://localhost:8000/docs
uv run pytest
uv run ruff check . && uv run ruff format .
```

## API

Configure `DATABASE_URL` with a `postgresql+asyncpg` URL; `DATABASE_POOL_SIZE` and
`DATABASE_MAX_OVERFLOW` control the connection pool (defaults 5 and 10). See the root README
for local PostgreSQL and deployment setup. The container applies Alembic migrations at startup.
For integration tests, set `TEST_DATABASE_URL` to a **disposable** PostgreSQL database; the tests
run migrations and delete conversations from that database.

- `GET /api/health` – health check
- `POST /api/conversations`, `GET /api/conversations`, `GET /api/conversations/{id}`,
  `PATCH /api/conversations/{id}` (`{"title": "..."}`), and
  `DELETE /api/conversations/{id}` manage history.
- `POST /api/conversations/{id}/messages` accepts `{"content": "...", "model": "...",
  "mcp_servers": []}` or `{"retry": true}` for the latest failed response. The user message
  is committed before generation. Only completed, user-facing assistant text is saved and
  included in future model history; intermediate tool text and tool details are not stored.
  Since a model can retract text when it invokes a tool, assistant text is buffered until the
  agent completes, then committed before its SSE token is emitted. Tool events still stream as
  they happen. Stopped or failed responses can therefore contain no unconfirmed text. Abandoned
  streaming responses are marked failed after a two-minute heartbeat timeout and can be retried.
- `GET /api/models` – the models users can choose from:
  `{"models": [{"id": "ollama:llama3.2", "provider": "ollama", "name": "llama3.2"}], "default": "ollama:llama3.2"}`
- `POST /api/chat` – body `{"messages": [{"role": "user", "content": "..."}], "model": "ollama:llama3.2"}`
  (`model` is optional and defaults to the first configured model; unknown ids get `422`); streams
  Server-Sent Events: `token` (`{"content": "..."}`), `retract` (`{}`: discard the text
  streamed so far), `tool_start` (`{"id": "...", "name": "pods_list", "args": {...}}`),
  `tool_end` (`{"id": "...", "status": "success" | "error", "output": "..."}`, output
  truncated to 4,000 characters), `done`, `error` (`{"message": "..."}`).
- `WS /api/transcribe` – live transcription, relayed to the speaches realtime API at
  `STT_URL` (`/v1/realtime`, `STT_MODEL`, `STT_LANGUAGE`). The client sends binary frames of
  16-bit little-endian, 24 kHz mono PCM (≤ 48,000 bytes each), then `{"type": "stop"}`. The
  server sends `{"type": "ready"}`, `{"type": "speech_started"}`, and
  `{"type": "transcript", "text": "..."}` after each spoken phrase, then closes with `1000`
  once the last phrase is transcribed. Error close codes: `4400` invalid audio, `4502`
  speech-to-text failed or unreachable, `4503` `STT_URL` unset. Browser connections whose
  `Origin` isn't in `CORS_ORIGINS` are rejected with `403`.

## Speech-to-text

The composer's microphone button streams microphone audio to `/api/transcribe`; each phrase
is appended to the message box as soon as you pause, for review before sending.
In the homelab cluster, point the backend at the shared speaches server from
[`pslabs2/infra`](https://github.com/pslabs2/infra):

```bash
STT_URL=http://whisper.whisper.svc.cluster.local:8000
STT_MODEL=Systran/faster-distil-whisper-small.en
# The public frontend origin; required even when nginx serves the app from the same origin.
CORS_ORIGINS=https://my-app.example.com
```

Locally, forward it to a port the backend isn't using and point `STT_URL` there:

```bash
kubectl --context k3d-homelab -n whisper port-forward svc/whisper 8001:8000
STT_URL=http://localhost:8001 uv run uvicorn app.main:app --reload
```

## LLM providers

`src/app/llm.py` is a provider-independent LLM service built on LangChain's
`init_chat_model`. `LLM_MODELS` lists the models users can pick from in the UI as
comma-separated `provider:model` ids (the first is the default), e.g.
`LLM_MODELS=google_genai:gemini-3.5-flash-lite,ollama:llama3.2:3b`. Each model's provider is
built on first use and cached; the chat endpoint only depends on `ChatProvider.stream`.

| Provider          | Example id                      | Credentials / endpoint                    |
| ----------------- | ------------------------------- | ----------------------------------------- |
| Offline (default) | `echo`                          | none                                      |
| OpenAI            | `openai:gpt-4o-mini`            | `OPENAI_API_KEY`                          |
| Anthropic         | `anthropic:claude-sonnet-4-5`   | `ANTHROPIC_API_KEY`                       |
| Gemini            | `google_genai:gemini-3.5-flash-lite` | `GOOGLE_API_KEY`                          |
| Ollama (local)    | `ollama:llama3.2:3b`            | `OLLAMA_HOST=http://localhost:11434`      |
| OpenAI-compatible | `openai:<served model name>`    | `OPENAI_BASE_URL=http://localhost:8001/v1` |

Credentials and endpoints are read by each provider from its own env vars; locally, put them
in `.env` and start uvicorn with `--env-file .env`. A model whose credentials are missing
still shows up in the list and reports the error when chosen. `LLM_TEMPERATURE` defaults
to `0.7`; `LLM_SYSTEM_PROMPT` sets the agent's system prompt (empty disables it). Local
OpenAI-compatible servers (vLLM, LM Studio, llama.cpp) usually accept any non-empty key.

## Orchestration

For real providers, each request runs through a LangChain agent (`create_agent`, built on
LangGraph). The agent prepends the system prompt, calls the model, executes any tool calls
and loops until the model answers. The legacy stateless `/api/chat` streams model text as
`token` events; text sent before a tool call is withdrawn with `retract`. The persistent
conversation endpoint buffers that text as described above. Each tool call is reported
with `tool_start` when it begins and `tool_end` when its result arrives; the UI shows them
as a list above the answer, expanded while it streams and collapsed afterwards.
Tools are defined in `src/app/tools.py` (currently `get_current_time`); add a `@tool`
function to `TOOLS` to expose it. The offline `echo` provider bypasses the agent.

## MCP tools

`src/app/mcp.py` discovers tools from MCP servers with `langchain-mcp-adapters` and gives
them to the agent alongside `TOOLS`. The servers the app knows are listed in its
`MCP_SERVERS` registry; each is turned on by setting its URL:

| Server | Settings | Tools |
| --- | --- | --- |
| `kubernetes` | `KUBERNETES_MCP_URL` | Read-only cluster access, e.g. "which pods are failing?" |
| `context7` | `CONTEXT7_MCP_URL`, optional `CONTEXT7_API_KEY` | Up-to-date library docs |

`GET /api/mcp-servers` lists the configured servers with their availability and tools.
Chat requests may send `mcp_servers` (ids from that list) to choose which servers the
agent may use; all configured ones when omitted, none for `[]`. Selection is per request, so
the selection can change mid-conversation. The UI's tools button (in the composer) lets
users toggle servers per conversation; New chat enables them all again. To add a server,
add a `McpServerSpec` to `MCP_SERVERS` with its settings.

Each server is discovered independently at startup. If one is unreachable, chat works
without its tools and discovery is retried on a later request (at most every 30 s).

**Kubernetes**: use the read-only
[kubernetes-mcp-server](https://github.com/containers/kubernetes-mcp-server) from
[`pslabs2/infra`](https://github.com/pslabs2/infra) (its NetworkPolicy only admits this
app's backend):

```bash
KUBERNETES_MCP_URL=http://kubernetes-mcp-server.mcp.svc.cluster.local:8080/mcp
```

Locally, port-forwarding bypasses the NetworkPolicy:

```bash
kubectl --context k3d-homelab -n mcp port-forward svc/kubernetes-mcp-server 8002:8080
KUBERNETES_MCP_URL=http://localhost:8002/mcp uv run uvicorn app.main:app --reload
```

**Context7**: use the hosted server. An API key (free at
[context7.com/dashboard](https://context7.com/dashboard)) raises its rate limits and is
sent as `Authorization: Bearer <key>`:

```bash
CONTEXT7_MCP_URL=https://mcp.context7.com/mcp
CONTEXT7_API_KEY=ctx7sk-...
```
