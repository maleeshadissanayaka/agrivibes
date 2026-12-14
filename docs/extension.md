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

Case 5 is intentionally not implemented in this phase.
