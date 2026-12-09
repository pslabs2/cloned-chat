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

**Access control:** the application has no authentication or per-user isolation. Every caller
with API access can read, modify, and delete every conversation. Protect the entire application,
including API and WebSocket routes, with Cloudflare Zero Trust Access and prevent bypass via
direct origin access before deploying. CORS is not authentication.

The companion infra configuration provisions one internal-only PostgreSQL instance and a 10 GiB
`local-path` PVC. Before enabling it, create a `cloned-chat-db` Secret in namespace `cloned-chat`
outside Git containing `POSTGRES_PASSWORD` and `DATABASE_URL`. The URL must use
`postgresql+asyncpg://chat:<url-encoded-password>@cloned-chat-postgres.cloned-chat.svc.cluster.local:5432/chat`
and the password must match `POSTGRES_PASSWORD`. For example, use
`kubectl -n cloned-chat create secret generic cloned-chat-db --from-env-file=/secure/path/db.env`
after creating the namespace and an appropriately protected env file. Do not commit the file.
Create the secret before syncing the infra changes; the backend also requires it.
If the backend logs `Could not connect to the database at <host>:5432` or `DATABASE_URL is
malformed`, check the secret's `DATABASE_URL`: the host must resolve from the backend pod and
special characters in the password (`@ / ? #` …) must be URL-encoded. While the new backend pod
fails to start, the previous one keeps serving, so the UI may show `Not Found` for routes it
lacks (e.g. `/api/conversations`). The container
runs migrations at startup, serialized by a PostgreSQL advisory lock. Deploy the application image
after PostgreSQL is ready. The PVC survives pod restarts but is not a backup; local-path storage
does not protect against node/disk loss. Arrange independent backups before relying on the data.
