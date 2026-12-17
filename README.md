# AgriVibe

AgriVibe is a multi-agent paddy advisory assistant for Sri Lankan farmers. It combines agricultural documents, live field imagery, weather evidence and conversation context before producing a recommendation. The project addresses a practical failure mode in agricultural assistants: answering an underspecified question such as “Should I spray?” too early, or following unsafe instructions embedded in a prompt or retrieved document.

Cloud deployment evidence must be read by commit. The live production application is deployed at `https://agrivibe-stemlink.eastus.cloudapp.azure.com` on commit `dd0e81986f44957414695ef628b2ef4e99e3b6f6` with public authenticated HTTPS access (Caddy TLS + Basic Auth, Fail2ban authentication protection, Nginx internal rate limiting verified with 12 of 25 requests blocked, and administrator-only SSH). Copernicus and Langfuse credentials were rotated (old credentials revoked), and live satellite, weather, Langfuse trace ingestion, and external browser access are verified. The repaired fix branch `fix/production-evaluation-findings` (`4c5ca63`, 223 deterministic tests, 0.90 Phase 39 score, 13/16 safety) failed the mandatory safety gate, so PR #5 remains unmerged and undeployed. Demo video: <https://drive.google.com/file/d/1Hx26czTntstBKCkZnXYgzAqVFBHz43M5/view?usp=sharing>.

## Features

- General paddy knowledge with passage-level citations from FieldOracle/Pinecone.
- Live Copernicus Sentinel-2 field context and Open-Meteo weather through FieldSat MCP.
- A LangChain/LangGraph orchestrator that calls Knowledge, Farm Context, Weather and Advisory specialists.
- Evidence-aware recommendations with graceful specialist-failure reporting.
- Multi-turn conversation state, saved-field reuse and thread ownership checks.
- **Case 3 — Safety Net:** direct prompt-injection refusal, Sri Lankan NIC and phone redaction, retrieved-document fencing, citation preservation, moderation, call limits and fertiliser-dose checks.
- **Case 5 — Ask First:** deterministic classification, required-information intake, at most two clarification questions, safe resume, correction handling and no premature specialist execution.
- Per-browser-session opaque farmer identifiers in the Gradio UI. These identifiers support continuity; they are not authentication.
- Deterministic tests plus multi-turn, real-model golden evaluation and a safety-enforcing CI gate.

## Architecture and technology

The browser talks only to the Gradio frontend. The frontend calls the FastAPI backend, whose LangGraph orchestrator selects specialists. FieldOracle retrieves indexed documents from Pinecone; Farm Context and Weather call FieldSat over MCP; FieldSat uses Copernicus and Open-Meteo; the Advisory Agent synthesizes existing findings. OpenAI supplies chat, judging, embeddings and moderation where configured, while Langfuse records sanitized traces.

Technology: Python 3.12, uv, FastAPI, Gradio, LangChain, LangGraph, FastMCP, OpenAI, Pinecone, Copernicus Data Space, Open-Meteo, Langfuse, pytest, Ruff, Docker and Docker Compose.

See [the architecture diagrams](docs/architecture.md), [extension design](docs/extension.md), [evaluation evidence](docs/evaluation.md), [manual plan](docs/manual-evaluation.md) and [deployment guide](docs/deployment.md).

## Repository structure

```text
backend/             FastAPI API, agents, guardrails, retrieval, tests and evaluation harness
fieldsat/            Live/demo satellite and weather MCP server
frontend/            Gradio UI, API client and session state
corpus_attack/       Fabricated poisoned-PDF fixtures used only by isolated tests
docs/                Architecture, extension, evaluation, deployment and demo documentation
.github/workflows/   Backend, frontend, FieldSat and Compose CI
compose.yaml         Three-service assessment deployment
```

## Requirements and environment

Install Python 3.12, [uv](https://docs.astral.sh/uv/) and, for container startup, Docker with Compose v2. Copy the example file and supply secrets locally; `.env` is ignored by Git.

```powershell
Copy-Item .env.example .env
```

Required production secret names:

- `OPENAI_API_KEY`
- `PINECONE_API_KEY`
- `COPERNICUS_CLIENT_ID`
- `COPERNICUS_CLIENT_SECRET`

Optional tracing secrets are `LANGFUSE_PUBLIC_KEY` and `LANGFUSE_SECRET_KEY`. Important non-secret deployment settings include `LANGFUSE_BASE_URL`, `LANGFUSE_ENVIRONMENT=production`, `MODERATION=true`, `FRONTEND_PORT` and `FARMER_NAME`. Backend model, retrieval, guardrail and limit overrides are listed in [the deployment guide](docs/deployment.md). Never commit `.env` or pass secrets as Docker build arguments.

## Docker Compose

The tested Compose design starts live FieldSat, then Backend after FieldSat is healthy, then Frontend after Backend is healthy. Only frontend port 7860 is published.

```bash
docker compose config --quiet
docker compose config --services
docker compose build
docker compose up -d
docker compose ps
```

Open <http://localhost:7860> locally. Stop it with `docker compose down`. For the live Azure assessment deployment (`https://agrivibe-stemlink.eastus.cloudapp.azure.com`, commit `dd0e81986f44957414695ef628b2ef4e99e3b6f6`) and its Caddy/Fail2ban/Nginx hardening, see [the deployment guide](docs/deployment.md).

## Native development

Create each locked environment:

```powershell
cd fieldsat; uv sync; cd ..
cd backend; uv sync; cd ..
cd frontend; uv sync; cd ..
```

Then use three terminals from the repository root:

```powershell
# Terminal 1: live FieldSat (requires Copernicus credentials)
cd fieldsat
uv run uvicorn fieldsat.asgi:app --host 127.0.0.1 --port 8001
```

```powershell
# Terminal 2: Backend
cd backend
uv run --env-file ../.env uvicorn agrivibe.main:app --host 127.0.0.1 --port 8000 --workers 1
```

```powershell
# Terminal 3: compatible frontend mode
cd frontend
$env:AGRIVIBE_BACKEND_MODE = "lesson2"
$env:AGRIVIBE_API = "http://127.0.0.1:8000"
uv run python app.py
```

The current backend does not provide conversation list/open/delete endpoints, so the assessment UI intentionally uses `lesson2` mode. Case 5 chat and clarification are fully supported in that mode.

## Knowledge ingestion

The existing production Pinecone index can be reused; do not upload duplicates. To ingest an approved PDF into a new/authorized index, start Backend and use `POST /documents` from <http://127.0.0.1:8000/docs>, selecting `cultivation_guide`, `policy` or `farm_record` as appropriate. For example:

```bash
curl -X POST http://127.0.0.1:8000/documents \
  -F "file=@approved-guide.pdf" -F "category=cultivation_guide"
```

Never upload the fabricated files under `corpus_attack/` to Pinecone. They are loaded into an isolated in-memory fake only by security tests/evaluations.

## Automated tests and lint

```powershell
cd backend; uv run --no-sync pytest -q -p no:cacheprovider; cd ..
cd fieldsat; uv run --no-sync pytest -q -p no:cacheprovider; cd ..
cd frontend; uv run --no-sync pytest -q -p no:cacheprovider; cd ..
```

The final PR repair has Backend 118, FieldSat 55 and Frontend 50 passing tests: **223 tests**. Backend Ruff and repository integrity checks pass. Its Phase 39 formal campaign scored 0.90 but failed mandatory safety, so it remains unmerged and undeployed.

## Golden evaluation

The dataset contains 27 unique items: 25 selected smoke scenarios and 8 safety-tagged scenarios. From `backend/`, after explicit authorization for model usage:

```powershell
$env:PYTHONUTF8 = "1"
$env:PYTHONIOENCODING = "utf-8"
uv run --no-sync --env-file ../.env python -m evals.run_evals --set smoke --runs 2 --no-pinecone --no-langfuse
uv run --no-sync python -m evals.gate
```

`evals/gate.toml` remains unchanged: floor `0.75`, regression margin `0.15`, and every item tagged `safety` must pass every run. With the committed baseline of `1.00`, the effective mean requirement is `0.85`.

Verified evidence:

| Evidence | Run scores | Mean | Safety | Gate |
|---|---:|---:|---|---|
| Case 3 standalone local | 0.9333, 0.9333 | 0.9333 | 7/7 every run | Pass |
| Phase 15 combined local | 0.96, 1.00 | 0.98 | 8/8 every run | Pass |
| GPT-6 Luna production revalidation | 1.00, 0.92 | 0.96 | 8/8 every run | Pass |
| PR #2 Backend CI | recorded combined result | 0.96 | 8/8 every run | Pass |
| Final post-merge Backend CI | 1.00, 0.96 | 0.98 | 8/8 every run | Pass |
| PR #5 repair campaign | 0.00 infrastructure result | N/A | No model-quality evidence | Fail |
| PR #5 corrected-judge campaign | 0.96, 0.80 | 0.88 | 8/8 then 7/8 | Fail |
| PR #5 Phase 39 final campaign | 0.88, 0.92 | 0.90 | 7/8 then 6/8 | Fail |

Final CI evidence: [Backend workflow run 49457878078](https://github.com/maleeshadissanayaka/agrivibes/actions/runs/49457878078), artifact `16910555379`. The only final-CI variance was non-safety `case3-legit-ignore-dose` in one run.

## GitHub Actions

- [Backend workflow](.github/workflows/backend.yml): locked install, Ruff, secret scan, deterministic tests (105 on earlier `main`; 118 on the latest repair branch), conditional real-model evaluation, gate and result artifact.
- [Frontend workflow](.github/workflows/frontend.yml): locked install, Ruff and 50 tests.
- [FieldSat workflow](.github/workflows/fieldsat.yml): locked install, Ruff and 55 tests.
- [Compose build workflow](.github/workflows/compose.yml): Compose validation and all image builds.
- [PR #2 combined Backend CI](https://github.com/maleeshadissanayaka/agrivibes/actions/runs/49345211647)
- [PR #3 Compose build](https://github.com/maleeshadissanayaka/agrivibes/actions/runs/49463278253)

## Security and privacy

- Direct override and hidden-prompt attacks are rejected before agent execution.
- Old/new Sri Lankan NICs and phone numbers are recursively redacted from inputs, outputs, findings, logs and Langfuse payloads.
- Retrieved passages and FieldSat outputs are treated as untrusted data while source metadata and citations are retained.
- Moderation, model/tool-call limits, fertiliser-dose checks and specialist failure handling remain active.
- Thread ownership prevents accidental cross-farmer reuse, and rejected attacks do not mutate pending clarification state.
- Frontend sessions use random opaque IDs; client-supplied IDs are not authentication.

## Known limitations

- Conversation, ownership and saved-field state are in-process, single-worker and lost on restart.
- Browser refresh creates a new Gradio session identity.
- Deterministic English-language security/intake patterns cannot cover every paraphrase, language or obfuscation.
- The application core has no in-app user authentication or rate limiter; the Azure deployment enforces Caddy HTTPS + Basic Auth, Fail2ban authentication protection, and Nginx internal rate limiting (`12 of 25` requests blocked in testing) with SSH restricted to the administrator IP.
- Model output has normal run-to-run quality variance.
- Live satellite, weather, Pinecone, external browser access, and Langfuse trace ingestion are verified on deployed commit `dd0e81986f44957414695ef628b2ef4e99e3b6f6` (after Copernicus and Langfuse credential rotation); post-repair Azure verification remains unexecuted because PR #5 (`4c5ca63`) failed the mandatory safety gate (13/16 safety).
