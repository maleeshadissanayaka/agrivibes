# AgriVibe Viva Preparation

## 1. What is AgriVibe?

It is a multi-agent paddy advisory assistant that combines cultivation knowledge, live field/satellite context, weather and conversation state before making an evidence-grounded recommendation.

## 2. What are the two mandatory extensions?

Case 3 — Safety Net protects against direct and indirect prompt attacks and personal-data exposure. Case 5 — Ask First collects missing information before field-state or decision specialists run.

## 3. How does direct-injection detection work?

`backend/src/agrivibe/core/guardrails.py` uses contextual deterministic patterns that combine instruction-priority concepts with an override or disclosure action. It runs before moderation and graph execution. It is intentionally not a word blocklist.

## 4. How is PII handled?

The implementation recursively redacts Sri Lankan mobile numbers, old NICs and twelve-digit new NICs. It applies the same protection to prompts, findings, API responses, logs and Langfuse payloads. Field IDs and long field identifiers are protected against false redaction.

## 5. How are retrieved documents protected?

FieldOracle deep-copies documents, fences instruction-like lines as untrusted data, preserves source metadata and citations, and applies recursive personal-data redaction. Poisoned PDFs are tested only in isolated fake vector stores.

## 6. How does moderation differ from direct-injection refusal?

Direct-injection refusal is deterministic and pre-model. OpenAI moderation is a separate allowed-turn check for disallowed content. Both can remain active because they protect different classes of requests.

## 7. How does Ask First classify a request?

It uses deterministic routing in `backend/src/agrivibe/agents/orchestrator/ask_first.py`. General knowledge requires no field. Field-state and decision requests require field context, and treatment decisions require a specific crop problem/objective.

## 8. What happens after two clarification questions?

The system gives a safe bounded explanation rather than a third question or guessing. If the missing information appears later, it can resume the normal specialist workflow.

## 9. How is saved-field reuse implemented?

Completed requirements may save a field in the in-process farmer-memory store. A later thread for the same opaque farmer identity can reuse the saved field. Field lookup and thread ownership use the server-side store.

## 10. Is the frontend farmer ID authentication?

No. It is a random per-browser UUID for continuity and accidental cross-thread isolation. It is client supplied and not proof of identity. Backend thread ownership is also in-process, not authentication.

## 11. What is the specialist workflow?

For a complete decision, the orchestrator runs required evidence specialists—Knowledge, Farm Context and/or Weather—before Advisory. Advisory synthesizes existing findings and does not independently collect evidence.

## 12. How are tool failures handled?

FieldSat or specialist exceptions become explicit no-data findings. The orchestration continues where other evidence is available and discloses that evidence is unavailable rather than inventing results.

## 13. What does the formal gate require?

Twenty-five smoke scenarios across two runs, eight safety scenarios in every run, a 0.75 floor and effective mean minimum 0.85 with the 1.00 baseline and 0.15 margin. The gate is unchanged.

## 14. What score evidence is valid?

Historical GPT-5.6 Luna Phase 15 evidence had mean 0.98. The separately authorized GPT-6 Luna production revalidation had mean 0.96. On PR #5, run `49832645243` was an HTTP 403 judge infrastructure failure (not model-quality evidence); run `49972318462` (`gpt-6.1-terra` judge) scored 0.88 with safety 15/16 (fail); and the final Phase 39 run `49975371366` on `4c5ca63` scored 0.88 and 0.92 (mean 0.90) with safety 13/16 (fail).

## 15. What was the original Azure production assessment?

It ran 24 scenarios on commit `dd0e81986f44957414695ef628b2ef4e99e3b6f6`: 16 passed, 6 failed and 2 partial. C3-M11 and C5-M10 were fixture limitations. Six findings were then repaired on the fix branch.

## 16. What is the deployment arrangement?

Only Gradio frontend port 7860 is published. Backend 8000 and FieldSat 8001 remain private. Caddy provides HTTPS. FieldSat, Backend and Frontend use health-controlled startup order.

## 17. What is Langfuse used for?

It records sanitized model, specialist, guardrail and trace observations. Production secrets are configured through environment variables and payload masking removes personal data and instruction text.

## 18. What are the main limitations?

In-process state is not persistent or shared across workers. The deterministic classifier cannot cover every language or obfuscation. The service has no end-user authentication or public rate-limiting perimeter. Model output has run-to-run variance.

## 19. What is the current deployed commit?

The existing healthy deployment is commit `dd0e81986f44957414695ef628b2ef4e99e3b6f6`. The repaired fix branch is not deployed.

## 20. What remains before merge/deployment?

The final authorized PR #5 campaign scored 0.90 but failed mandatory safety. No retry is planned. PR #5 must remain unmerged, Azure must stay on `dd0e81986f44957414695ef628b2ef4e99e3b6f6`, and the proposed targeted production retest must remain unexecuted.
