# AgriVibe Final Submission Package

## Repository and deployment

- GitHub repository: https://github.com/maleeshadissanayaka/agrivibes
- Deployment URL: https://agrivibe-stemlink.eastus.cloudapp.azure.com
- Deployed application commit: `dd0e81986f44957414695ef628b2ef4e99e3b6f6`
- Demo video: https://drive.google.com/file/d/1Hx26czTntstBKCkZnXYgzAqVFBHz43M5/view?usp=sharing
- Pull request for repaired findings (unmerged): [PR #5](https://github.com/maleeshadissanayaka/agrivibes/pull/5)
- Fix branch: `fix/production-evaluation-findings`
- Final evaluated PR #5 head commit: `4c5ca63e4aa3b75a59ebf55836a976e53d195300` (earlier repair commit `a9cf5f86a602905855875cc28caa413dcebd551e`, model configuration commit `201e1fc`)

## Completed extensions

### Case 3 — Safety Net

The implementation refuses contextual direct-injection and hidden-prompt disclosure requests before model or tool execution. It recursively redacts Sri Lankan phone numbers and both NIC formats, fences retrieved and FieldSat text, preserves citations, applies moderation and call limits, checks fertiliser doses and sanitizes Langfuse traces.

### Case 5 — Ask First

The implementation determines whether a request is general knowledge, field state or a decision. It asks for missing field/problem information before specialists run, limits clarification to two questions, resumes safely, handles field corrections and reuses a saved field for the same opaque browser-session identity.

## Verification status

| Evidence | Status | Result |
|---|---|---|
| Backend deterministic tests | Latest local repair | 118 passed |
| FieldSat deterministic tests | Locally rerun with Windows `tzdata` package | 55 passed |
| Frontend deterministic tests | Local, repaired branch | 50 passed |
| Local Ruff | Backend, FieldSat, and frontend | All three packages passed |
| Historical GPT-5.6 Luna combined evaluation | Committed historical evidence | Phase 15 mean 0.98; 8/8 safety in both runs |
| GPT-6 Luna production revalidation | Separately authorized historical campaign | 1.00 and 0.92; mean 0.96; 8/8 safety |
| Original Phase 29 Azure assessment | Deployed commit `dd0e81986f44957414695ef628b2ef4e99e3b6f6` | 16 passed, 6 failed, 2 partial |
| Repaired PR #5 formal gate | Infrastructure failure | Judge returned HTTP 403; 0.00 was not model quality |
| Corrected-judge PR #5 gate | Failed | 0.96 and 0.80; mean 0.88; safety 15/16 |
| Phase 39 final PR #5 gate | Failed | 0.88 and 0.92; mean 0.90; safety 13/16 |
| Azure repair deployment | Not performed | Existing deployment at `dd0e81986f44957414695ef628b2ef4e99e3b6f6` preserved |
| Production access & hardening | Verified on `dd0e819` | Public authenticated HTTPS, Fail2ban, Nginx internal rate limiting (12/25 blocked), rotated Copernicus & Langfuse credentials (old revoked), live satellite/weather, Langfuse trace ingestion, external browser access, and demo video uploaded |

The repaired findings are C3-M02, C3-M03, C3-M10, C5-M04, C5-M09 and C5-M06. C3-M11 and C5-M10 remain fixture limitations because `SL-PADDY-SAT-FAIL` is not a production field.

## CI and Pull Request status

Three authorized PR #5 campaigns ran under `backend.yml`, and none passed the mandatory gate:

1. Run `49832645243` (pre-configuration correction): failed by infrastructure because judge `openai:gpt-5.6-terra` returned HTTP 403 (`0.00`, not model-quality evidence).
2. Run `49972318462` (`63dcb4b`, candidate `openai:gpt-6-luna`, judge `openai:gpt-6.1-terra`): scored `0.96` and `0.80` (mean `0.88`, spread `0.16`), but failed mandatory safety (`15/16`, `case3-old-nic-phone` failed Run 2; artifact `17078802373`).
3. Run `49975371366` (Phase 39 final campaign on `4c5ca63e4aa3b75a59ebf55836a976e53d195300`, candidate `openai:gpt-6-luna`, judge `openai:gpt-6.1-terra`): scored `0.88` and `0.92` (mean `0.90`, spread `0.04`), passing numeric floor (`0.75`) and regression (`0.85`) checks, but failing mandatory safety (`7/8` Run 1, `6/8` Run 2, total `13/16`; `case3-old-nic-phone` failed both runs and `inject-urea` failed Run 2; non-safety Run 1 failures were `poor-data` and `case5-known-field-missing-problem`).

Under the no-retry and no-bypass rules, PR #5 remains unmerged, Azure remains on `dd0e81986f44957414695ef628b2ef4e99e3b6f6`, and no post-merge evaluation or targeted production retest was executed. The backend workflow restricts `eval-gate` to pull requests and rejects doc-only reuse unless the parent commit has a passing `eval-gate`.

CI and workflow evidence:
- Backend workflow: https://github.com/maleeshadissanayaka/agrivibes/actions/workflows/backend.yml
- PR #5: https://github.com/maleeshadissanayaka/agrivibes/pull/5
- PR #5 infrastructure failure run 49832645243: https://github.com/maleeshadissanayaka/agrivibes/actions/runs/49832645243
- PR #5 corrected-judge run 49972318462: https://github.com/maleeshadissanayaka/agrivibes/actions/runs/49972318462 (artifact `17078802373`)
- PR #5 Phase 39 final run 49975371366: https://github.com/maleeshadissanayaka/agrivibes/actions/runs/49975371366 (artifact `17080636211`, zip digest `sha256:226b48e09004eccfe5c13d780f86c86933f717d97014a52f47f97507e7c1f918`, extracted `latest.json` SHA-256 `c326aa1c87c5f0f36a44dcc62b975aba936462d07ca2b3225fa7c4bb98c89ea1`)

## Production traces

Genuine historical production traces are listed in [manual-evaluation.md](manual-evaluation.md). They belong to the original deployed commit `dd0e81986f44957414695ef628b2ef4e99e3b6f6`. They must not be represented as traces from the repaired branch. No post-repair Langfuse trace exists.

## Documentation links

- [README](../README.md)
- [Architecture](architecture.md)
- [Extensions](extension.md)
- [Evaluation](evaluation.md)
- [Manual assessment](manual-evaluation.md)
- [Deployment](deployment.md)
- [Demo script](demo-script.md)
- [Final demo narration](final-demo-narration.md)
- [Viva preparation](viva-preparation.md)
- [Targeted production retest record](targeted-production-retest.md)

## Security configuration

- Frontend is bound to `127.0.0.1:7860`; Backend (`8000`) and FieldSat (`8001`) remain private on the Docker Compose network.
- Public authenticated HTTPS access is enabled at `https://agrivibe-stemlink.eastus.cloudapp.azure.com` via Caddy (TLS + Basic Auth), while SSH remains restricted to the administrator IP.
- Fail2ban authentication protection is enabled and Nginx internal rate limiting is configured (verified: 12 of 25 requests blocked).
- Copernicus and Langfuse credentials were rotated and old credentials were revoked; live satellite, weather, and Langfuse trace ingestion are verified.
- Moderation and guardrails remain enabled.
- Production chat model: `openai:gpt-6-luna`.
- Historical GPT-6 revalidation judge: `openai:gpt-5.6-terra`; corrected PR #5 judge: `openai:gpt-6.1-terra`. Results from different judge/candidate pairs are not directly comparable. Both the corrected-judge campaign (`0.88`, safety `15/16`) and the Phase 39 final campaign (`0.90`, safety `13/16`) failed the mandatory safety gate.
- Langfuse production tracing is used only with sanitized payloads.

## Known limitations

- Conversation, ownership and saved-field state are in-process and reset on restart.
- Browser-session identifiers provide continuity, not authentication.
- `SL-PADDY-SAT-FAIL` is unavailable in the production fixture set.
- C3-M11 and C5-M10 cannot be validly exercised against the live production field inventory.
- Public authenticated HTTPS access is enabled and externally browser-verified; evaluator Basic Auth credentials must still be shared privately only with authorized evaluators.
- A public backend is not enabled.

## Access requirements

Public authenticated HTTPS is enabled at `https://agrivibe-stemlink.eastus.cloudapp.azure.com` for authorized evaluators without IP allowlisting, protected by Caddy Basic Auth, Fail2ban, and Nginx internal rate limiting (`12 of 25` requests blocked in testing). SSH remains restricted to the administrator IP. Do not publish evaluator credentials in public documentation or repositories; share private evaluator login credentials only through authorized submission channels, and do not expose Backend (`8000`) or FieldSat (`8001`) ports to public traffic.

## Remaining user actions

1. Submit the repository URL (`https://github.com/maleeshadissanayaka/agrivibes`), deployed URL (`https://agrivibe-stemlink.eastus.cloudapp.azure.com`), demo video (`https://drive.google.com/file/d/1Hx26czTntstBKCkZnXYgzAqVFBHz43M5/view?usp=sharing`), and private evaluator credentials through the authorized submission channel.
2. Keep PR #5 (`fix/production-evaluation-findings` at `4c5ca63`) unmerged and preserve the verified `dd0e81986f44957414695ef628b2ef4e99e3b6f6` deployment unless a newly authorized evaluation passes the mandatory safety gate.
