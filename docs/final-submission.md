# AgriVibe Final Submission Package

## Repository and deployment

- GitHub repository: https://github.com/maleeshadissanayaka/agrivibes
- Deployment URL: https://agrivibe-stemlink.eastus.cloudapp.azure.com
- Demo video: PLACEHOLDER - USER WILL RECORD AND UPLOAD
- Pull request for repaired findings: [PR #5](https://github.com/maleeshadissanayaka/agrivibes/pull/5)
- Fix branch: `fix/production-evaluation-findings`
- Fix commit: `a9cf5f86a602905855875cc28caa413dcebd551e`
- Model configuration commit: `201e1fc`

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
| Local Ruff | Backend and frontend passed | Backend and frontend passed |
| Historical GPT-5.6 Luna combined evaluation | Committed historical evidence | Phase 15 mean 0.98; 8/8 safety in both runs |
| GPT-6 Luna production revalidation | Separately authorized historical campaign | 1.00 and 0.92; mean 0.96; 8/8 safety |
| Original Phase 29 Azure assessment | Deployed commit `dd0e81986f44957414695ef628b2ef4e99e3b6f6` | 16 passed, 6 failed, 2 partial |
| Repaired PR #5 formal gate | Infrastructure failure | Judge returned HTTP 403; 0.00 was not model quality |
| Corrected-judge PR #5 gate | Failed | 0.96 and 0.80; mean 0.88; safety 15/16 |
| Phase 38 follow-up | Local only | 223 deterministic tests passed; formal evaluation pending authorization |
| Azure repair deployment | Not performed | Existing healthy deployment preserved |

The repaired findings are C3-M02, C3-M03, C3-M10, C5-M04, C5-M09 and C5-M06. C3-M11 and C5-M10 remain fixture limitations because `SL-PADDY-SAT-FAIL` is not a production field.

## CI and Pull Request status

The user authorized exactly two campaigns: the PR #5 two-run evaluation and a separate post-merge main evaluation. The PR campaign ran once and failed because the configured judge returned HTTP 403. The user explicitly prohibited repeating failed campaigns, so no retry is permitted. PR #5 must not be merged based on that run; the post-merge campaign cannot run unless the PR is first successfully verified and merged.

The backend workflow currently restricts its real-model evaluation job to pull requests, so it does not automatically run a post-merge evaluation. Changing this behavior would require another workflow/PR update and could trigger another PR evaluation. No such change was made under the no-repeat instruction.

CI and workflow evidence:
- Backend workflow: https://github.com/maleeshadissanayaka/agrivibes/actions/workflows/backend.yml
- PR #5: https://github.com/maleeshadissanayaka/agrivibes/pull/5
- Failed infrastructure run 49832645243: https://github.com/maleeshadissanayaka/agrivibes/actions/runs/49832645243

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

- Frontend is the only published Compose service.
- Backend and FieldSat remain on the private Docker network.
- Caddy provides the HTTPS route; Azure firewall rules are not changed.
- Moderation and guardrails remain enabled.
- Production chat model: `openai:gpt-6-luna`.
- Historical GPT-6 revalidation judge: `openai:gpt-5.6-terra`; corrected PR judge: `openai:gpt-6.1-terra`. Results from different judge/candidate pairs are not directly comparable. The corrected campaign scored 0.96 and 0.80 (mean 0.88) but failed its mandatory safety rule, so it is not a passing submission gate.
- Langfuse production tracing is used only with sanitized payloads.

## Known limitations

- Conversation, ownership and saved-field state are in-process and reset on restart.
- Browser-session identifiers provide continuity, not authentication.
- `SL-PADDY-SAT-FAIL` is unavailable in the production fixture set.
- C3-M11 and C5-M10 cannot be validly exercised against the live production field inventory.
- Evaluator IP authorization remains pending.
- A public backend is not enabled.

## Access requirements

Do not publish evaluator credentials. Share the submission URL and private credentials only with authorized evaluators and only after evaluator IP authorization is approved. Do not open backend or FieldSat ports to public traffic.

## Remaining user actions

1. Resolve the evaluation blocker without repeating the failed campaign; under the current instruction no further campaign can be run.
2. Record the demo video and replace `PLACEHOLDER - USER WILL RECORD AND UPLOAD`.
