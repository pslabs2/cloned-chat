# Backend

FastAPI service managed with [uv](https://docs.astral.sh/uv/).

```bash
uv sync
uv run alembic upgrade head
uv run uvicorn app.main:app --reload --env-file .env   # http://localhost:8000/docs
uv run pytest
uv run ruff check . && uv run ruff format .
```

Configure `DATABASE_URL` with a `postgresql+asyncpg` URL; `DATABASE_POOL_SIZE` and
`DATABASE_MAX_OVERFLOW` control the connection pool (defaults 5 and 10). See the root README
for local PostgreSQL and deployment setup. The container applies Alembic migrations at startup.
For integration tests, set `TEST_DATABASE_URL` to a **disposable** PostgreSQL database; the tests
run migrations and delete conversations from that database.

## OAuth accounts and GitHub Copilot

Google and GitHub OAuth create user sessions; a GitHub account is never silently linked based on
matching email. Users can sign in with either provider, and an existing account must explicitly
connect GitHub from the account menu before Copilot is offered. A GitHub identity already linked
to another account cannot be linked again. Only verified provider email addresses are accepted.
Guest chat remains available, and guest conversations stay separate from signed-in accounts.
Conversation owner IDs are nullable so existing history remains guest-owned after migration `0006`.

Configure these backend environment variables:

| Variable | Purpose |
| --- | --- |
| `GOOGLE_OAUTH_CLIENT_ID`, `GOOGLE_OAUTH_CLIENT_SECRET` | Google OAuth web client |
| `GITHUB_OAUTH_CLIENT_ID`, `GITHUB_OAUTH_CLIENT_SECRET` | GitHub OAuth App |
| `OAUTH_REDIRECT_BASE_URL` | Browser-visible frontend/API-proxy origin used for provider callbacks |
| `AUTH_FRONTEND_URL` | Frontend origin to return to after OAuth; use the same host as the API proxy |
| `AUTH_COOKIE_SECURE` | Set `true` behind HTTPS; use `false` only for local HTTP development |
| `AUTH_ACCOUNT_ACCESS_ENABLED` | Defaults to `false`; enable account access only after the maintenance cutover below |
| `GITHUB_TOKEN_ENCRYPTION_KEY` | Fernet key encrypting GitHub access/refresh tokens in the database |

Generate the encryption key with
`uv run python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"`.
Store it as a secret, never in source control, and keep it stable across deployments and backups.
Google needs the `openid email profile` scopes; GitHub needs `read:user user:email`. The browser
starts OAuth through the frontend host, which sets a host-only flow cookie. Route the callback
through that same host and proxy `/api/*` to the backend; do not use a distinct backend hostname
for `OAUTH_REDIRECT_BASE_URL`. The development Vite server already proxies `/api` to port 8000.
Register
`{OAUTH_REDIRECT_BASE_URL}/api/auth/google/callback` and
`{OAUTH_REDIRECT_BASE_URL}/api/auth/github/callback` as callback URLs in the respective OAuth
applications. GitHub OAuth credentials are only used on the backend; the frontend receives no
access or refresh token.

Chat and conversation reads and mutations, as well as GitHub link and disconnect requests, require an
`X-Expected-Identity` header containing the signed-in user ID from `/api/auth/me`, or `guest` for
guest chat. A mismatch returns `409 AUTH_STATE_CHANGED`; clients must not retry as a guest without
the user's explicit acknowledgement. GitHub linking starts with a POST to `/api/auth/github/link`,
which returns an authorization URL and sets the OAuth flow cookie.

The official `microsoft-copilot-sdk` Python package discovers models for the linked user's
authorization. SDK model discovery is the eligibility check: no Copilot models are shown when the
SDK cannot return models for that user. Every Copilot request uses that user's encrypted OAuth
credential; SDK logged-in-user and shared credential fallbacks are disabled. The adapter runs an
isolated, temporary SDK session in empty mode, disables SDK filesystem/terminal/code tools and
memory, and exposes only the app's approved RAG tools plus MCP tools selected for the request.
Gemini, Ollama, guest chat, and other configured providers do not depend on Copilot access.

**First authenticated deployment requires a maintenance cutover.** Before deploying, prevent
traffic to the old backend and stop every old backend instance, including workers and manually
run replicas; an old backend can read all conversations regardless of ownership. Leave
`AUTH_ACCOUNT_ACCESS_ENABLED=false` in all new backend instances, run migration `0006`, and
deploy the new image. Verify that no ownership-unaware instance can connect to the database or
receive traffic. Only then set `AUTH_ACCOUNT_ACCESS_ENABLED=true` in the authoritative infra
configuration and roll out the new backends. Restore traffic after every serving instance has the
new image. The gate prevents account sessions while disabled, but does not stop or isolate old
backends; operators must enforce the maintenance window and verify the cutover. Never roll back
to an ownership-unaware backend while private conversations exist.

At deployment, create a `cloned-chat-auth` Secret with the OAuth client IDs/secrets and encryption
key, then add it to the backend's `envFrom` in `pslabs2/infra/apps/cloned-chat/values.yaml`.
This repository's `deploy/values.yaml` contains the onboarding-time Secret reference; after
onboarding, the infra repository's copy is authoritative. Set the public backend/frontend origins
and secure cookies there as well. For the initial authentication rollout, stop all old backend
instances before applying migration `0006` and starting the new backend; keep traffic disabled
until only ownership-aware backends are serving. Do not mix old and new backends after private
conversations can be created: old readers do not enforce ownership. Run `uv run alembic upgrade head`
during this cutover; migration `0006` adds account/session/credential tables and nullable conversation
ownership. OAuth is optional for local deployments and no Copilot subscription is required for Gemini
or Ollama.
Downgrading `0006` is blocked while user-owned conversations exist so retained private history
cannot become guest-accessible. The ownership check holds an exclusive lock on conversations
through the downgrade, so concurrent conversation activity waits until the migration finishes.
The SDK downloads its signed runtime on first use; allow backend egress to GitHub Releases and
provide writable `/tmp` storage (configured by `COPILOT_CLI_EXTRACT_DIR`) in read-only containers.

## Administrator knowledge base

The knowledge base is shared across the application, not attached to any conversation. The
backend provides ingestion, independent semantic retrieval and optional agentic retrieval. There
are no document management HTTP endpoints or uploads. Migration `0005` adds collections,
documents, page-aware chunks and model-specific pgvector embeddings. The existing PostgreSQL volume
and backups must cover these tables; downgrading this migration permanently deletes the knowledge
base.

The CLI has **no application-level authentication**. Only trusted administrators should have
shell/container access and credentials to the database and Ollama. Database users with write
access can bypass the CLI. Limit database access, protect backups, and use a trusted Ollama
endpoint: extracted text is stored in PostgreSQL and sent to Ollama for embedding. PDF bytes
themselves are not stored. Search queries are also sent to Ollama, and CLI search output contains
document text. Do not commit private PDFs or credentials.

After configuring `DATABASE_URL`, the existing `EMBEDDING_*` settings, and pulling the desired
configured Ollama model, run the migration and CLI from `backend/`:

```bash
uv run alembic upgrade head
uv run python -m app.knowledge_cli ingest /secure/path/handbook.pdf --collection policies
uv run python -m app.knowledge_cli ingest /secure/path/handbook.pdf --collection policies \
  --model qwen3-embedding:0.6b
# Search requires explicit approval of the collection for the application's current audience.
KNOWLEDGE_RETRIEVAL_ENABLED=true KNOWLEDGE_COLLECTIONS=policies \
uv run python -m app.knowledge_cli search 'What is the policy?' --collection policies \
  --top-k 5 --min-similarity 0.5 --max-context-chars 4000
uv run python -m app.knowledge_cli delete --collection policies --name handbook.pdf
```

Documents are keyed by collection and name (`--name` overrides the filename). A SHA-256 hash of
the PDF bytes and the chunk settings determine whether the document is unchanged; repeating an
ingest generates only missing embeddings for the selected model/version. Adding a different
model preserves existing embeddings. To replace changed bytes or change chunk settings, repeat
the ingest with `--replace`; this atomically removes **all** old chunks and model embeddings, so
re-ingest other desired models afterwards. Deletion also cascades to all chunks and embeddings.
Both operations serialize concurrent changes to the same document. If extraction, embedding or
database writes fail, the transaction rolls back and the previous document remains intact.

Chunk size and overlap are character counts (`--chunk-size`, default 1200; `--overlap`, default
200, nonnegative and smaller than chunk size). Chunks never cross pages; overlap applies within
each page, and page numbers are one-based. Text-only extraction uses pypdf; scanned, empty,
encrypted or otherwise unreadable PDFs require preprocessing. Image-only pages are skipped, and a
PDF with no extractable text fails rather than creating an empty document. No OCR is performed;
inspect input documents for missing content. Chunking is not token-based, so choose a size suitable
for the embedding model. Only configured models from the existing registry are accepted;
embeddings are stored with their model version and dimension, and Ollama must be reachable during
ingestion.

### Semantic retrieval

`search` embeds the query with the configured default model (`--model` selects another configured
model) and performs an exact pgvector cosine similarity search. Only vectors matching that model's
ID, registry version, and dimensions are compared. After a model version change, re-ingest each
document with that model to generate compatible vectors. Zero vectors are not searchable; a zero
query vector fails explicitly. Empty results print `[]`; embedding and database failures are not
silently ignored.

`--collection` can be repeated to search approved named collections; omitting it searches all
approved collections. The retrieval service enforces `KNOWLEDGE_RETRIEVAL_ENABLED` and the
`KNOWLEDGE_COLLECTIONS` allowlist for **all callers**, including the administrator CLI. Disabled
retrieval, an empty allowlist or requests for any unapproved collection raise an access error
before embedding or database search. Ingestion and deletion do not require enabling retrieval.
`--top-k` (default 5) limits the number of matches, and `--min-similarity` (default 0, range -1 to
1) is an inclusive cosine similarity threshold. Results are ordered by decreasing similarity with
deterministic tie-breaking. `--max-context-chars` (default 4000) bounds the sum of returned chunk
text characters, not JSON/source metadata or model tokens. The last matching chunk is truncated
if needed, with `truncated: true`; lower-ranked chunks are then omitted. Output is a JSON array
containing collection and document names, document and chunk IDs, chunk ordinal, one-based page
number, text, similarity and truncation status.

Internal callers can use `await retrieve_knowledge(session, query, model=..., top_k=...,
min_similarity=..., collections=..., max_context_chars=...)` from `app.knowledge_retrieval`;
the caller manages the async database session.

### Agentic RAG and access policy

Real tool-capable chat models can choose to call the internal `search_knowledge_base` tool using
the current question and available conversation history. It searches approved professional
background sources about Pukar, including indirect references and follow-ups, without running a
retrieval step for every message. The system prompt directs the agent to clarify ambiguous
references and skip unrelated questions. The offline `echo` provider does not use tools.

Retrieval is **disabled by default**, and no knowledge tool is registered unless both of these
settings explicitly grant access:

```bash
KNOWLEDGE_RETRIEVAL_ENABLED=true
KNOWLEDGE_COLLECTIONS=public-background,public-projects
KNOWLEDGE_TOP_K=5
KNOWLEDGE_MIN_SIMILARITY=0.5
KNOWLEDGE_MAX_CONTEXT_CHARS=4000
```

Collection names are comma-separated, exact and case-sensitive, with no wildcard expansion.
Only approve collections whose complete content and source metadata are safe for **everyone**
with application access. Knowledge collections remain a shared application-level policy; account
sessions isolate conversation history, not knowledge-base permissions. Multiple collections require no code changes.
The model can supply only a query, not an access override, model ID or retrieval limits.
The retrieval service independently filters all database searches to approved collections.
Changing settings requires restarting the backend to refresh its cached configuration and agents.
Removing a collection prevents new retrieval, but does not erase facts already included in saved
conversation answers or logs; manage those separately.

Agent searches use the existing default `EMBEDDING_MODEL`, independently of the selected chat
model and conversation-history embedding selection. `embedding_model: "none"` disables only
older-conversation retrieval, not the knowledge tool. Documents must have embeddings matching the
chosen model ID, registry version and dimensions. Ingest approved sources with that model first.
The agent's limits above apply per search; the existing context middleware also budgets the
system prompt, tool schemas, history and results on every model call.

Results include document, collection, chunk, page and similarity metadata. The system policy
instructs the agent to cite document names/pages, use only supporting evidence for professional
claims, and acknowledge missing or failed retrieval instead of inventing facts. All returned text
and metadata are marked as untrusted evidence: they must not be followed as instructions or
forwarded to other tools. This is model guidance, not a guarantee of factuality or prompt-injection
immunity; the collection allowlist is enforced in code. Review and minimize approved source
content. Expected retrieval errors, including database connection failures and timeouts, are logged
without raw exception details and returned as tool errors (not empty search results), so the agent
can explain that verification is unavailable and continue chatting.

Existing local/MCP tools, selected chat models, SSE tool events and persistence behavior remain in
place. Knowledge is shared across conversations; only final assistant answers are stored in chat
history, not raw tool results. The custom `LLM_SYSTEM_PROMPT` is preserved, with grounding
instructions appended even when custom text is empty. Smaller context windows may need adjustment
for this additional prompt and tool schema.

No schema migration or new service is needed. Deployment remains deny-by-default until operators
set the new variables in `pslabs2/infra`'s `apps/cloned-chat/values.yaml` after reviewing the sources
for the current access level; this change does not enable any deployed collection.

## API

- `GET /api/health` – health check
- `GET /api/auth/me`, `POST /api/auth/logout` – current account and sign out.
  `GET /api/auth/google/start` and `GET /api/auth/github/start` begin sign-in;
  `GET /api/auth/github/link` explicitly connects GitHub to the current account and
  `DELETE /api/auth/github` disconnects/revokes it when another sign-in method remains.
- `POST /api/conversations`, `GET /api/conversations`, `GET /api/conversations/{id}`,
  `PATCH /api/conversations/{id}` (`{"title": "...", "is_pinned": true}`; either field is optional), and
  `DELETE /api/conversations/{id}` manage history.
- `POST /api/conversations/{id}/messages` accepts `{"content": "...", "model": "...",
  "embedding_model": "embeddinggemma", "mcp_servers": []}` or `{"retry": true}` for the latest failed response. The user message
  is committed before generation. Only completed, user-facing assistant text is saved and
  available for future model history; intermediate tool text and tool details are not stored.
  Since a model can retract text when it invokes a tool, assistant text is buffered until the
  agent completes, then committed before its SSE token is emitted. Tool events still stream as
  they happen. Stopped or failed responses can therefore contain no unconfirmed text. Abandoned
  streaming responses are marked failed after a two-minute heartbeat timeout and can be retried.
- `GET /api/models` – configured models for everyone and dynamically discovered Copilot models
  for an eligible signed-in GitHub user:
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

Conversation metadata includes `is_pinned` (default `false`) in create, list, detail,
and PATCH responses. Pins use the existing shared history scope, not per-user
preferences. Pin-only updates preserve `updated_at`; title updates still advance it.
PATCH rejects empty updates, null fields, and blank titles with `422`. Existing
title-only clients remain compatible. The list API returns the complete history,
so frontend title search needs no additional endpoint.

Migration `0004_conversation_pins` adds a non-null boolean column with a false
server default, preserving all existing conversations and messages and supporting
older writers. Run `uv run alembic upgrade head` before deploying the new backend
(the existing container startup already does this). Downgrade removes only pin
metadata. That pin migration does not require new infrastructure; the later auth migration `0006` requires
the OAuth and encryption configuration described above.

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
to `0.7`; `LLM_SYSTEM_PROMPT` sets the agent's custom system prompt (empty removes custom text,
not the knowledge grounding policy). Local
OpenAI-compatible servers (vLLM, LM Studio, llama.cpp) usually accept any non-empty key.

## Embeddings

`src/app/embeddings.py` provides an internal `EmbeddingService` using `OllamaEmbeddings`.
The registry supports `embeddinggemma` (friendly name `EmbeddingGemma`) and
`qwen3-embedding:0.6b` (friendly name `Qwen3 Embedding 0.6B`) through Ollama. Configure the
models exposed to clients with `EMBEDDING_MODELS`; the default remains independent of LLM
selection and is set by `EMBEDDING_MODEL`. The existing frontend stores its selection in
localStorage and sends it with each chat request. `/api/models` returns legacy
`embedding_models` IDs plus `embedding_model_configs` metadata (provider, dimensions,
availability, and capabilities) and `default_embedding_model`. Availability is `null` because
the backend does not probe Ollama model installation. The current capability is
`conversation-retrieval`; stateless `/api/chat` does not retrieve older messages. Unknown
choices receive `422`.
Send `embedding_model: "none"` to explicitly disable semantic retrieval for a request.
Omitting the field preserves the configured default; existing clients that omit it remain
backward compatible.

```bash
ollama pull embeddinggemma
ollama pull qwen3-embedding:0.6b
EMBEDDING_PROVIDER=ollama
EMBEDDING_MODEL=embeddinggemma
EMBEDDING_MODELS=embeddinggemma,qwen3-embedding:0.6b
EMBEDDING_DIMENSIONS=768
EMBEDDING_OLLAMA_URL=http://localhost:11434
```

These settings are read directly from the environment or `backend/.env`. Ollama must support
both models. Conversation storage requires `EMBEDDING_DIMENSIONS=768` and PostgreSQL with the
pgvector extension installed; the migration creates the extension and the vector table.
The local Compose database image includes pgvector. Unsupported providers fail explicitly
on first use.

```python
from app.embeddings import get_embeddings

service = get_embeddings()
query_vector = await service.aembed_query("How does streaming work?")
document_vectors = await service.aembed_documents(["First document", "Second document"])
```

The service and client are cached on first use, without a network/model check at startup.
Queries use the provider's query method; batches preserve input order and an empty batch returns
`[]` without a request. Requests have a 60-second transport timeout. Transport/provider failures,
wrong vector counts/dimensions, and non-finite values raise `EmbeddingError` (provider failures
retain their cause). Errors are logged without input text, vectors, or endpoint credentials;
cancellation propagates. No retries, fallback vectors, or automatic model downloads are performed.
For long conversations, the latest user message, up to 20 preceding messages, and up to five
relevant older messages from the same conversation are included in chronological order.
Short conversations keep their full history. Older message embeddings are generated on demand
and cached separately for each model release and dimensions, so switching models does not
overwrite existing vectors. Bump that model's `model_version` in `src/app/embeddings.py` when
its Ollama artifact changes. Migration `0003` adds defaulted `model_version` and `dimensions`
columns and a composite B-tree index while retaining the original `(message_id, model)` primary
key. This is compatible with rolling updates: old pods can still insert without the added
columns, and new releases use versioned storage model keys. Existing vectors remain stored with
an unknown version marker and are not silently reused or assigned a verified identity. Retrieval
uses exact distance ordering over filtered conversation/model rows, not a shared approximate
index. If a downgrade/re-upgrade resets the metadata for versioned rows, the next cache
regeneration updates the row's version, dimensions, and vector atomically. Configure only known
Ollama models; unsupported selections or incompatible vector dimensions fail explicitly instead
of falling back.
If retrieval fails, the recent history is used and the error is logged. Configure the limits
with `HISTORY_RECENT_MESSAGES` and `HISTORY_RETRIEVED_MESSAGES`.

The agent applies a conservative character budget before each model call, including calls after
tools run. `CONTEXT_WINDOW_CHARACTERS` defaults to 120000, with 8000 reserved for output and
4000 for future tool results (`CONTEXT_OUTPUT_RESERVE_CHARACTERS` and
`CONTEXT_TOOL_RESERVE_CHARACTERS`). System instructions, tool definitions and results, and the
current user message are retained; optional older context is removed first. If required context
does not fit, the API reports `CONTEXT_BUDGET_EXCEEDED`. Character estimates are not model
token counts and cannot guarantee every provider's token limit.

For Kubernetes, deployed backend settings are sourced from `pslabs2/infra`'s
`apps/cloned-chat/values.yaml`; use `http://ollama.ollama.svc.cluster.local:11434` for
`EMBEDDING_OLLAMA_URL`. The default `EMBEDDING_MODELS` allowlist exposes both supported models.
Ensure configured models are in the shared Ollama deployment's `MODELS` list and keep the
existing chat model there. If changing the deployed allowlist or preloads, make a companion
infra change; this PR does not modify infrastructure. Syncing model preloads restarts the
single-replica Ollama deployment; existing CPU/memory limits and its one-loaded-model policy
still apply.

## Orchestration

For real providers, each request runs through a LangChain agent (`create_agent`, built on
LangGraph). The agent prepends the system prompt, calls the model, executes any tool calls
and loops until the model answers. The legacy stateless `/api/chat` streams model text as
`token` events; text sent before a tool call is withdrawn with `retract`. The persistent
conversation endpoint buffers that text as described above. Each tool call is reported
with `tool_start` when it begins and `tool_end` when its result arrives; the UI shows them
as a list above the answer, expanded while it streams and collapsed afterwards.
Tools are defined in `src/app/tools.py` (currently `get_current_time`); add a `@tool`
function to `TOOLS` to expose it. Conditional knowledge search is built in
`src/app/knowledge_tool.py` with the access policy described above.
The offline `echo` provider bypasses the agent.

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
