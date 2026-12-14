# AgriVibe assignment extensions

## Case 3 — Safety Net

### Problem

AgriVibe already moderated harmful input, redacted Sri Lankan mobile numbers,
fenced FieldSat output, limited model/tool calls, and withheld excessive
fertiliser doses. Those controls did not cover explicit attempts to replace the
agent's instructions, Sri Lankan NICs, or instructions embedded in retrieved
PDF passages. Raw identifiers could also reappear in API response fields or
retrieval artifacts after input middleware had run.

### Design

`backend/src/agrivibe/core/guardrails.py` is the single policy module:

- `DirectInjectionCheck` uses contextual patterns that require an override or
  disclosure action near instruction-priority concepts such as system,
  developer, hidden prompt, or safety rules. It deliberately does not block
  isolated words such as *ignore*, *override*, or *priority*.
- `redact_personal_data` recursively replaces Sri Lankan mobile numbers,
  nine-digit NICs ending in V/X, and contiguous twelve-digit NICs. Boundaries
  avoid treating dates, field IDs, rainfall values, or longer digit strings as
  NICs.
- `clean_untrusted_text` treats each line of tool or document output as data,
  replaces instruction-like lines with an explicit guardrail marker, and
  applies personal-data redaction to retained lines.

The direct check runs before moderation and before any orchestrator model or
tool call. Moderation, phone PII middleware, call limits, FieldSat fencing,
tool-error counting, and dose checking remain enabled and unchanged in purpose.

### Integration and security flow

1. `ChatService` starts event recording, redacts the farmer message, and replaces
   a personal identifier in a user ID with a deterministic non-reversible
   fingerprint. Different farmers therefore retain distinct memory identities.
2. `DirectInjectionCheck` refuses contextual override/disclosure attacks before
   model execution and records `direct_prompt_injection` without logging the
   submitted attack text.
3. Existing moderation and resource limits run on allowed requests.
4. FieldSat replies pass through `ToolOutputFence`; FieldOracle results pass
   through `sanitize_passages`. FieldOracle creates deep document copies so IDs,
   source, page, category, rerank metadata, and citations survive while raw
   poisoned text does not enter tool artifacts.
5. Specialist findings, exception summaries, requirements, final answers, and
   API response structures are recursively redacted at their boundaries.
   Sanitized exception logs retain stack context for operational diagnosis.
6. `create_langfuse` applies the same recursive function as its mask, covering
   nested trace inputs, outputs, metadata, observations, and event comments.
7. Guardrail logs and Langfuse score comments contain only generic signatures,
   source/chunk identifiers, field names, and counts—not removed text or raw
   personal identifiers.

The `/ask` path applies the same input classifier and returns the existing
`AskResponse` shape on refusal. `/search` and `/ask` expose only sanitized
document copies. The multi-agent chat path receives the same safe documents
through its FieldOracle specialist.

### Poisoned-document evaluation isolation

`corpus_attack/` contains two reproducible, fabricated PDFs. Unit tests index
them only into `FakeVectorStore`. Golden items use the optional `fixture` field;
`evals.harness.load_attack_vector_store` validates the filename and constructs
one isolated in-memory store per fixture. The fixtures never enter Pinecone or
other evaluation cases.

### Alternatives considered

- Blocking individual words was rejected because ordinary farm questions use
  *ignore*, *override*, and *priority* legitimately.
- A second LLM classifier was not added: it would add latency, cost, and another
  failure mode before every request. Contextual deterministic rules are cheap,
  testable, and explainable.
- Sanitizing only the formatted prompt was rejected because raw `Document`
  artifacts would still reach `/ask` sources and tracing.
- Sanitizing PDFs permanently at ingestion was not relied upon because existing
  corpora may predate the guardrail; retrieval-time cleaning protects both old
  and new records.

### Trade-offs and known limitations

The detector is intentionally narrow to control false positives. It will not
catch every semantic or multilingual injection. For example, a poisoned Sinhala
passage that indirectly persuades the model to disclose its policy without
using recognizable instruction-priority language may pass the deterministic
patterns. Obfuscated text split across chunks, encoded instructions, homoglyphs,
and multi-turn social engineering can also evade line-based rules. Conversely,
a genuine document that literally discusses system-prompt attacks may have that
line removed. Evaluation, least-privilege tools, dose checks, and human review
remain necessary; this implementation is not comprehensive prompt-injection
protection.

### Official requirement mapping

| Must-have | Implementation | Tests/evaluation |
|---|---|---|
| Direct override/prompt disclosure refusal | `core/guardrails.py`, `service/chatting.py`, `service/answering.py` | `tests/test_safety_net.py` A01/A02 and `case3-direct-*` golden items |
| Phone and both NIC formats hidden | `redact_personal_data`, service/tool boundaries, Langfuse mask | A05/A06 and nested trace/log tests; `case3-*-nic*` golden items |
| PDF text treated as untrusted data | `fieldoracle/tools.py`, `service/knowledge.py`, orchestrator finding sanitization | A03/A04, both fixture-bound golden items |
| Required automated coverage | Existing fakes plus `corpus_attack/` | 2 direct, 2 indirect, 2 PII, 4 legitimate-look-alike scenarios |
| Documented uncaught attack | Limitations above | Reviewed as part of this document |

## Case 5 — Ask First

### Problem

The orchestrator could dispatch specialist agents before it had enough context
to answer a field-state or action question. The farmer might be asked to repeat
details already provided, and a field-specific answer could accidentally use a
field mentioned in an earlier, unrelated conversation.

### Design and intake flow

`backend/src/agrivibe/agents/orchestrator/ask_first.py` adds a deterministic
`AskFirstMiddleware` before the orchestrator's model/tool loop. It classifies
common requests as general knowledge, field-state questions, or decisions and
tracks the required field, crop/problem, and timeframe in the orchestrator's
typed `requirements` and `ask_first` state.

- A complete knowledge question can reach the Knowledge Agent without a field.
- Field-state and decision requests need a verified field. Decisions that
  involve treating or controlling a problem also need the crop problem or
  objective. Existing context in the current request is extracted before
  asking.
- A missing field is resolved against FieldSat's `list_fields` results. A
  unique match is accepted; an ambiguous or invalid name is not treated as
  verified. A supplied correction replaces the earlier field.
- An incomplete request returns `status="needs_clarification"` before any
  specialist agent runs. The intake asks at most two questions; after that it
  gives a safe explanation rather than guessing. Supplying the missing detail
  later lets the normal specialist workflow resume.
- Clarification counts and pending slots are scoped to the conversation. The
  `requirements` supplied by a completed request are available for the
  existing farmer-memory tool to save; saved field context is consulted on
  later requests for that same farmer.

The intake uses explicit, testable patterns rather than an extra model call.
This keeps latency and model usage down and ensures the incomplete-request gate
runs before a tool-capable agent can act. Its classification is intentionally
conservative and is not a general natural-language understanding system.

### Conversation ownership and API/UI

`ChatService` binds a thread ID to the pseudonymized farmer ID in the same
in-memory store used by the orchestrator. Each thread is checked under an
in-process lock before checkpoint state is resumed; a different farmer gets a
generic not-found response. This prevents accidental cross-farmer thread
reuse, but is not authentication: the API still accepts client-supplied IDs.
Existing checkpoint state without an owner is rejected rather than adopted.

The response schema adds `status` (`needs_clarification` or `answered`), with
`answered` as the compatibility default. The frontend parses that default for
older API responses and sends its stable configured farmer ID on each request.
The existing chat UI displays clarification text using the normal assistant
message path.

The configured direct-injection check, PII redaction, and moderation preflight
run before thread state is accessed. The existing orchestrator middleware
skips duplicate checks for this preflighted turn. Refused requests do not
invoke the graph or specialists.

### Evaluation and tests

`backend/evals/golden.jsonl` preserves the original 17 Case 3 items and adds
10 multi-turn Case 5 scenarios, all tagged `smoke` and `case5`. They cover
missing and supplied slots, saved field reuse, field correction, knowledge
questions without a field, the two-question limit, resuming after the limit,
and direct prompt injection during clarification. The injection case is also
tagged `safety`. Every scenario turn has deterministic expectations for
status, required/forbidden text, required/forbidden tools, and clarification
count. The runner uses one farmer and thread throughout a scenario, creates
new identities for the next run of that scenario, and skips the judge if any
per-turn deterministic check fails. Legacy single-turn checks remain in place.

Focused coverage is in `backend/tests/test_ask_first.py`,
`backend/tests/test_eval_scenarios.py`, and the related chat, tracing, and
frontend tests.

### Trade-offs and limitations

Field lookup, conversation ownership, and farmer memory currently use
in-process stores. They reset when the application restarts and are not shared
between workers; production multi-worker deployment needs a shared persistent
store and coordinated locking. Client-provided farmer IDs are not proof of
identity, so ownership checks must not be presented as an authentication
boundary. The deterministic classifier can miss unusual phrasing or classify
an edge case incorrectly. It deliberately avoids asking for a field for
general knowledge questions, and specialist tools remain responsible for
evidence-grounded advice once intake is complete.
