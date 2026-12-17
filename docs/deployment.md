# Deployment guide — Azure evidence and controlled deployment

This guide describes the Azure deployment used for the Phase 29 production assessment and the required procedure for a later repaired branch. The existing deployment URL was `https://agrivibe-stemlink.eastus.cloudapp.azure.com`. It ran commit `dd0e81986f44957414695ef628b2ef4e99e3b6f6`, not the repaired fix branch. No update or targeted production retest is authorized unless the repaired branch passes the mandatory evaluation gate and the user separately authorizes deployment.

## Deployment boundary

Compose intentionally uses `AGRIVIBE_BACKEND_MODE=lesson2`. The current Backend exposes chat, feedback, document, search and health routes, but not the list/open/delete conversation endpoints used by frontend `fullstack` mode. Lesson 2 mode supports the complete Case 5 chat workflow without introducing unrelated endpoints.

Each Gradio browser session receives a random opaque farmer identifier. It remains stable across clarification turns and New Chat, while New Chat clears the active thread. The identifier is continuity state, not authentication. Backend checkpoints, ownership and saved fields are in-process; restarts lose them, and the deployment must retain one Backend worker.

## Resource requirements

The intended architecture is `amd64` Ubuntu 24.04 LTS with Docker Engine and Compose v2.

| Resource | Minimum assessment host | Recommended |
|---|---:|---:|
| vCPU | 2 | 2 or more |
| RAM | 2 GiB runtime-only | 4 GiB for builds and safer request peaks |
| Root disk | 20 GiB | 30 GiB SSD/gp3-equivalent |

Local feasibility measurements observed approximately 399 MiB combined idle working set and 436 MiB startup peak before real request processing. A 512 MiB/0.1 CPU free service is therefore not considered reliable. Container builds also need temporary disk and memory above steady-state runtime.

## Planned Docker installation

Run only after a provider and VM are approved. Use the provider's normal SSH user and verify the official Docker repository instructions for the selected Ubuntu image.

```bash
sudo apt-get update
sudo apt-get install -y ca-certificates curl
sudo install -m 0755 -d /etc/apt/keyrings
sudo curl -fsSL https://download.docker.com/linux/ubuntu/gpg -o /etc/apt/keyrings/docker.asc
sudo chmod a+r /etc/apt/keyrings/docker.asc
echo "deb [arch=$(dpkg --print-architecture) signed-by=/etc/apt/keyrings/docker.asc] https://download.docker.com/linux/ubuntu $(. /etc/os-release && echo "$VERSION_CODENAME") stable" | sudo tee /etc/apt/sources.list.d/docker.list >/dev/null
sudo apt-get update
sudo apt-get install -y docker-ce docker-ce-cli containerd.io docker-buildx-plugin docker-compose-plugin
sudo usermod -aG docker "$USER"
```

Sign out and back in after the group change, then verify `docker version` and `docker compose version`.

## Planned repository and environment setup

```bash
git clone https://github.com/maleeshadissanayaka/agrivibes.git
cd agrivibes
git checkout a3031244f047a1ecc6e05930823dad6e0fb39d06
cp .env.example .env
chmod 600 .env
```

Edit `.env` locally on the server without echoing it into logs. Required secret names are:

- `OPENAI_API_KEY`
- `PINECONE_API_KEY`
- `COPERNICUS_CLIENT_ID`
- `COPERNICUS_CLIENT_SECRET`

Optional tracing secrets are `LANGFUSE_PUBLIC_KEY` and `LANGFUSE_SECRET_KEY`. Production must explicitly set:

- `LANGFUSE_BASE_URL` to the endpoint for the actual Langfuse project
- `LANGFUSE_ENVIRONMENT=production`
- `MODERATION=true`
- `FRONTEND_PORT=7860` unless a local reverse proxy uses another mapping
- `FARMER_NAME` to a non-personal display label

Supported Backend overrides include `CHAT_MODEL`, `EMBEDDING_MODEL`, `EMBEDDING_DIMENSION`, `PINECONE_INDEX`, `PINECONE_CLOUD`, `PINECONE_REGION`, `CHUNK_SIZE`, `CHUNK_OVERLAP`, `SEARCH_K`, `RERANKER`, `RERANK_MODEL`, `RERANK_CANDIDATES`, `CORS_ORIGINS`, `GUARDRAILS`, `MODERATION_MODEL`, `MAX_DOSE_KG_PER_HA`, `MAX_MODEL_CALLS`, `MAX_TOOL_CALLS` and `JUDGE_MODEL`. Preserve course-authorized providers/models and the safety defaults.

Compose injects Copernicus credentials only into FieldSat and model/retrieval/moderation/tracing settings only into Backend. Frontend receives no provider secret. Empty placeholders allow image-only CI builds; runtime remains fail-closed because Backend requires OpenAI/Pinecone and live FieldSat requires both Copernicus credentials.

## Planned validation and startup

Do not print the fully resolved Compose environment in shared logs.

```bash
docker compose config --quiet
docker compose config --services
docker compose build
docker compose up -d
docker compose ps
```

Startup order is health-controlled:

1. FieldSat starts live Copernicus and Open-Meteo providers on internal port 8001.
2. Backend starts after FieldSat is healthy and binds internal port 8000 with one worker.
3. Frontend starts after Backend `/health` succeeds and publishes port 7860.

Only Frontend is published. `backend:8000` and `fieldsat:8001` remain on the private Compose network. Never add host mappings for those ports.

## Controlled access and TLS

SSH (`22`) remains restricted to the administrator IP. Public authenticated HTTPS access is enabled at `https://agrivibe-stemlink.eastus.cloudapp.azure.com` for commit `dd0e81986f44957414695ef628b2ef4e99e3b6f6`:

- **Caddy** terminates TLS on port 443 and enforces Basic Auth (`stemlink-evaluator` with bcrypt) while stripping `Authorization` before proxying upstream.
- **Fail2ban** protects against repeated failed authentication attempts.
- **Nginx internal rate limiting** throttles excessive requests behind Caddy (verified with `12 of 25` requests blocked) before forwarding to Gradio on `127.0.0.1:7860`.
- **Private services**: Backend (`8000`) and FieldSat (`8001`) remain private on the Docker Compose network; `compose.secure.yaml` binds Gradio strictly to `127.0.0.1:7860`.
- **Credential rotation & live verification**: Copernicus and Langfuse credentials were rotated and old credentials were revoked; live satellite/weather responses, Langfuse trace ingestion, and external browser access are verified. Demo video: <https://drive.google.com/file/d/1Hx26czTntstBKCkZnXYgzAqVFBHz43M5/view?usp=sharing>.

The application core does not provide end-user authentication or an in-app rate-limiting perimeter; opaque session IDs and thread ownership are continuity/isolation controls, not authentication.

## Planned health and provider verification

```bash
docker compose ps
docker compose logs --tail=100 fieldsat backend frontend
curl --fail http://127.0.0.1:7860/
```

After the controlled HTTPS URL is available:

1. Confirm Frontend loads without exposing internal ports.
2. Run one approved field-state question and verify that live FieldSat returns a current timestamp/data-quality statement rather than demo fixtures.
3. Verify Copernicus and Open-Meteo failures are disclosed rather than invented.
4. Reuse the existing Pinecone index (`PINECONE_INDEX`, default `fieldoracle`). Do not re-ingest duplicate guides and never upload `corpus_attack/` fixtures.
5. Confirm a sanitized trace appears in the configured Langfuse project with environment `production`; check that raw synthetic NIC/phone inputs and hidden instructions are absent.
6. Execute the pending [manual acceptance plan](manual-evaluation.md) and record genuine trace links.

These steps are pending and must not be recorded as passed until observed on the deployed system.

## Monitoring, logs and shutdown

All services use Docker's `json-file` driver with three files of at most 10 MiB each. Application sanitization still applies before log/trace export. During the assessment, monitor:

```bash
docker stats
docker compose ps
docker compose logs --since=15m --tail=200
```

Planned normal shutdown:

```bash
docker compose down
```

Use `docker compose down --volumes` only if an explicitly disposable Compose volume is later introduced and its data has been reviewed. Current durable knowledge lives in the external Pinecone index, not a Compose database.

## Cost and resource controls

- Configure provider budget alerts and usage limits before public assessment.
- Keep `MAX_MODEL_CALLS` and `MAX_TOOL_CALLS` enabled.
- Restrict evaluator access and assessment hours.
- Stop or delete the VM after evidence is captured, according to the selected provider's billing model.
- Review image/disk usage with `docker system df`; do not run broad destructive cleanup while evidence is needed.
- Free-tier eligibility and pricing are provider/account-specific and have not been verified.

## Known limitations and pending decisions

- Azure VM (`agrivibe-vm`, `20.124.34.123`) and `https://agrivibe-stemlink.eastus.cloudapp.azure.com` are deployed at `dd0e81986f44957414695ef628b2ef4e99e3b6f6` with public authenticated HTTPS access (Caddy HTTPS + Basic Auth, Fail2ban, Nginx internal rate limiting verified with 12/25 blocked, administrator-only SSH), rotated Copernicus and Langfuse credentials (old revoked), verified live satellite/weather/Langfuse ingestion, external browser verification, and genuine Phase 29 production Langfuse traces; the repair branch (`4c5ca63`, PR #5) is unmerged and not deployed.
- Conversation state is single-worker, in-memory and lost on restart.
- Browser refresh creates a new Gradio session identity.
- Actual deployment resource peaks may exceed local measurements under concurrent chat traffic.

## Approved Azure update procedure

The existing Azure deployment remains the rollback target until the repaired commit passes evaluation and receives separate deployment authorization.

As of the Phase 39 final campaign, PR #5 failed mandatory safety despite passing numeric thresholds. Therefore no repaired backend deployment was performed; the evidenced production commit remains `dd0e81986f44957414695ef628b2ef4e99e3b6f6`.

```powershell
$env:PEM = "$env:USERPROFILE\Downloads\agrivibe-key.pem"
ssh -i $env:PEM azureuser@20.124.34.123
```

On the server, preserve the current backend image and synchronize remote `main` to the approved commit. Always use the secure Compose override:

```bash
cd /home/azureuser/agrivibes
docker compose -f compose.yaml -f /home/azureuser/.config/agrivibe/compose.secure.yaml ps
docker compose -f compose.yaml -f /home/azureuser/.config/agrivibe/compose.secure.yaml pull
git fetch origin
git checkout approved-commit
docker compose -f compose.yaml -f /home/azureuser/.config/agrivibe/compose.secure.yaml build backend
docker compose -f compose.yaml -f /home/azureuser/.config/agrivibe/compose.secure.yaml up -d --no-deps backend
docker compose -f compose.yaml -f /home/azureuser/.config/agrivibe/compose.secure.yaml ps
```

Do not run `pull` for or recreate FieldSat or Frontend unless the approved change explicitly requires it. Do not modify Azure firewall rules. Roll back to the preserved backend image if health, trusted HTTPS, authentication, private networking, moderation, model selection or Langfuse production tracing fails critical validation.
