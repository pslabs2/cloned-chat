# template-chat

A modern chatbot: FastAPI backend (`backend/`) + Vite/React frontend (`frontend/`)
with token streaming over Server-Sent Events.

## Quick start

```bash
# terminal 1
cd backend && uv sync && uv run uvicorn app.main:app --reload

# terminal 2
cd frontend && npm install && npm run dev
```

Open http://localhost:5173. The backend uses a placeholder echo provider — see
`backend/README.md` to wire up a real LLM.

## Container images

`.github/workflows/cd.yaml` builds multi-arch images on pull requests (without pushing) and
publishes them to GHCR on pushes to `main` and `v*` tags:

- `ghcr.io/<owner>/<repo>-backend` – FastAPI on port 8000
- `ghcr.io/<owner>/<repo>-frontend` – unprivileged nginx on port 8080 serving the static build
  and proxying `/api` to `BACKEND_URL` (default `http://backend:8000`)

```bash
docker network create chat
docker run -d --name backend --network chat ghcr.io/<owner>/<repo>-backend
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
