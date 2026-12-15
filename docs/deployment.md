# Controlled EC2 assessment deployment

This guide describes the current Docker Compose deployment boundary. It is a readiness guide, not evidence that an AWS deployment has been created or tested.

## Deployment mode and session continuity

Compose intentionally uses `AGRIVIBE_BACKEND_MODE=lesson2`. The current backend exposes chat, feedback, document, search, and health routes, but it does not expose the conversation list/open/delete routes required by the frontend's `fullstack` mode. Lesson 2 mode therefore provides the smallest compatible assessment deployment and fully supports Case 5 clarification through `POST /chat`.

Each Gradio browser session receives a cryptographically random opaque farmer identifier. It remains stable across clarification turns and New Chat, while New Chat clears the active thread. Separate sessions do not share this frontend state. The identifier provides continuity only; it is not authentication or authorization. Backend conversation memory is process-local, so restarts lose it and the single-worker configuration must be retained.

## Production environment

Create the EC2 `.env` outside Git, restrict its permissions, and set these variables. Secret values must never be added to images, Compose files, logs, or source control.

Required secrets:

- `OPENAI_API_KEY`
- `PINECONE_API_KEY`
- `COPERNICUS_CLIENT_ID`
- `COPERNICUS_CLIENT_SECRET`

Optional tracing secrets:

- `LANGFUSE_PUBLIC_KEY`
- `LANGFUSE_SECRET_KEY`

Production configuration:

- `LANGFUSE_BASE_URL` (normally `https://cloud.langfuse.com`)
- `LANGFUSE_ENVIRONMENT=production`
- `MODERATION=true`
- `FRONTEND_PORT=7860`
- `FARMER_NAME`

Supported backend overrides include `CHAT_MODEL`, `EMBEDDING_MODEL`, `EMBEDDING_DIMENSION`, `PINECONE_INDEX`, `PINECONE_CLOUD`, `PINECONE_REGION`, `CHUNK_SIZE`, `CHUNK_OVERLAP`, `SEARCH_K`, `RERANKER`, `RERANK_MODEL`, `RERANK_CANDIDATES`, `CORS_ORIGINS`, `GUARDRAILS`, `MODERATION_MODEL`, `MAX_DOSE_KG_PER_HA`, `MAX_MODEL_CALLS`, `MAX_TOOL_CALLS`, and `JUDGE_MODEL`. Defaults remain those in the application settings. Do not change course-authorized models or providers merely to bypass quota problems.

Compose injects Copernicus credentials only into FieldSat and model, retrieval, moderation, and tracing configuration only into the backend. The frontend receives no private provider credentials. The root `.env` is used for Compose interpolation, not mounted wholesale into containers.

Empty placeholders are permitted during image-only CI so Compose can validate and build without repository secrets. Runtime startup remains fail-closed: Backend settings require OpenAI and Pinecone keys, and live FieldSat refuses to start without both Copernicus credentials.

## Services, networking, and data providers

- `frontend` is the only published service, on host port `7860` by default.
- `backend:8000` and `fieldsat:8001` are available only on the internal Compose network.
- The frontend calls `http://backend:8000`; the backend calls `http://fieldsat:8001/mcp`.
- Health-based dependencies start FieldSat before the backend and the backend before the frontend.
- FieldSat's ASGI entry point always creates the live Copernicus Sentinel-2 and Open-Meteo providers. Compose does not set `STEMLINK_MCP_DEMO`, and FieldSat refuses to start without Copernicus credentials.
- The existing Pinecone index (`PINECONE_INDEX`, default `fieldoracle`) can be reused. Do not re-ingest documents and never upload poisoned test fixtures.
- All three services use `json-file` logging capped at three 10 MiB files. Application-level log and trace sanitization remains active.

## EC2 and access controls

Recommended cost-conscious starting point (not an AWS price or Free Tier claim):

- Architecture: `amd64`
- OS: Ubuntu 24.04 LTS
- vCPU: 2
- RAM: 4 GiB recommended
- Root disk: 30 GiB gp3 recommended

Limit SSH (`22/tcp`) to the administrator's fixed IP. Limit frontend access (`7860/tcp`, or preferably `443/tcp` through a small TLS reverse proxy) to authorized evaluator and administrator IPs where practical. Do not expose ports 8000 or 8001. An SSH tunnel is suitable for administrator checks but is not an evaluator-accessible submission URL. Remote evaluator access should be TLS protected and deliberately allowlisted.

The application has no end-user authentication or rate-limiting perimeter. Do not expose its paid-model endpoint unrestricted to the public internet. Apply AWS budget alerts, provider usage limits, narrow security-group rules, and stop the instance outside the assessment window. The current OpenAI account credit exhaustion is a deployment blocker until authorized credits are restored.

## Validation and startup

Before startup, validate without printing the resolved configuration:

```bash
chmod 600 .env
docker compose config --quiet
docker compose config --services
docker compose build
docker compose up -d
docker compose ps
docker compose logs --tail=100 frontend backend fieldsat
```

Verify the frontend through the controlled HTTPS URL, complete a clarification conversation, start New Chat and confirm saved-field reuse, then check live FieldSat evidence and production-tagged Langfuse traces. These checks require the actual EC2 environment and authorized provider connectivity; they have not been performed by this configuration phase.

## Known limitations

- Farmer identifiers are continuity identifiers, not authentication.
- Conversation state is in memory and tied to one backend worker.
- A browser refresh creates a new Gradio session and identity.
- Provider availability, API quota, Pinecone region access, DNS, TLS, and outbound HTTPS must be verified on EC2.
- Four GiB is recommended because concurrent multi-stage Docker builds can exhaust smaller hosts; build serially or add temporary swap if necessary.
