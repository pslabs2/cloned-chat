# Backend

FastAPI service managed with [uv](https://docs.astral.sh/uv/).

```bash
uv sync
uv run uvicorn app.main:app --reload   # http://localhost:8000/docs
uv run pytest
uv run ruff check . && uv run ruff format .
```

## API

- `GET /api/health` – health check
- `POST /api/chat` – body `{"messages": [{"role": "user", "content": "..."}]}`; streams
  Server-Sent Events: `token` (`{"content": "..."}`), `retract` (`{}`: discard the text
  streamed so far), `done`, `error` (`{"message": "..."}`).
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
`init_chat_model`. The chat endpoint only depends on `ChatProvider.stream`, so switching
models is a config change (see `.env.example`):

| Provider          | `LLM_PROVIDER` | Example `LLM_MODEL` | Credentials / endpoint                  |
| ----------------- | -------------- | ------------------- | --------------------------------------- |
| Offline (default) | `echo`         | –                   | none                                    |
| OpenAI            | `openai`       | `gpt-4o-mini`       | `OPENAI_API_KEY`                        |
| Anthropic         | `anthropic`    | `claude-sonnet-4-5` | `ANTHROPIC_API_KEY`                     |
| Gemini            | `google_genai` | `gemini-2.5-flash`  | `GOOGLE_API_KEY`                        |
| Ollama (local)    | `ollama`       | `llama3.2`          | `LLM_BASE_URL=http://localhost:11434`   |
| OpenAI-compatible | `openai`       | served model name   | `LLM_BASE_URL=http://localhost:8001/v1` |

`LLM_API_KEY` optionally overrides the provider's own key variable; `LLM_TEMPERATURE`
defaults to `0.7`; `LLM_SYSTEM_PROMPT` sets the agent's system prompt (empty disables it). Local OpenAI-compatible servers (vLLM, LM Studio, llama.cpp) usually
accept any non-empty key.

## Orchestration

For real providers, each request runs through a LangChain agent (`create_agent`, built on
LangGraph). The agent prepends the system prompt, calls the model, executes any tool calls
and loops until the model answers. Only the model's text is streamed as `token` events;
text a model sends before calling a tool (e.g. "Let me check") is streamed too, then
withdrawn with a `retract` event once the tool call arrives.
Tools are defined in `src/app/tools.py` (currently `get_current_time`); add a `@tool`
function to `TOOLS` to expose it. The offline `echo` provider bypasses the agent.
