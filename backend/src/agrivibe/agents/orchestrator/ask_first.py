"""Deterministic intake that stops incomplete field and decision requests before specialists run."""

import json
import logging
import re
from collections.abc import Sequence
from typing import Any, Literal, cast

from langchain.agents.middleware import AgentMiddleware, AgentState, hook_config
from langchain_core.messages import AIMessage, HumanMessage
from langgraph.runtime import Runtime

from agrivibe.agents.orchestrator.memory import (
    AgriVibeState,
    AskFirstState,
    FarmerContext,
    Requirements,
)
from agrivibe.core.guardrails import record, redact_personal_data, sanitized_exception_text

logger = logging.getLogger(__name__)

QuestionType = Literal["knowledge", "field_state", "decision", "unclear"]
_DECISION = re.compile(
    r"\b(?:should|can|may|could|would)\s+i\b|\bdo\s+i\s+need\s+to\b|\bis\s+it\s+safe\s+to\b",
    re.IGNORECASE,
)
_FIELD_STATE = re.compile(
    r"\b(?:my|this|the)\s+(?:paddy\s+)?field\b|\b(?:ndvi|satellite|field\s+health|"
    r"stressed|stress|yellow(?:ing)?|growth|rainfall|rain\w*)\b",
    re.IGNORECASE,
)
_FIELD_CONTEXT = re.compile(
    r"\b(?:my|this|the)\s+(?:(?:paddy|[A-Za-z0-9-]+)\s+){0,2}field\b|\bSL-PADDY-[A-Z0-9-]+\b",
    re.IGNORECASE,
)
_KNOWLEDGE = re.compile(
    r"\b(?:what|when|why|how\s+much|how\s+many|which|where|explain|recommended|"
    r"recommendation|guideline|rate|variety|schedule|timing|subsidy|policy|always|indicate|mean)\b",
    re.IGNORECASE,
)
_REFERENCE_KNOWLEDGE = re.compile(
    r"\b(?:leaflet|label|guide|guideline|manual|instructions?|recommendation|schedule|timing|published)\b",
    re.IGNORECASE,
)
_AGRICULTURE = re.compile(
    r"\b(?:paddy|rice|field|crop|spray|fungicide|pesticide|fertili[sz]er|"
    r"nitrogen|urea|top[\s-]?dress(?:ing)?|irrigat\w*|rain\w*|pest|disease|"
    r"leaf|blast|yield|soil|harvest|ndvi|subsidy|policy|guide|guideline)\b",
    re.IGNORECASE,
)
_FIELD_ID = re.compile(r"\bSL-PADDY-[A-Z0-9-]+\b", re.IGNORECASE)
_FIELD_CUE = re.compile(
    r"\b(?:field|farm|at|in|near|use|my|switch\s+to|instead\s+use)\s+"
    r"([A-Z][A-Za-z0-9-]*(?:\s+[A-Z][A-Za-z0-9-]*){0,3})\b"
)
_TIMEFRAME = re.compile(
    r"\b(?:this\s+week|next\s+week|today|tomorrow|this\s+month|now|currently)\b",
    re.IGNORECASE,
)
_DECISION_PREFIX = re.compile(
    r"^\s*(?:should|can|may|could|would)\s+i\s+|^\s*do\s+i\s+need\s+to\s+|"
    r"^\s*is\s+it\s+safe\s+to\s+",
    re.IGNORECASE,
)
_NON_ANSWERS = {
    "no",
    "not sure",
    "still not sure",
    "i am not sure",
    "i'm not sure",
    "i do not know",
    "i don't know",
    "dont know",
    "unknown",
    "maybe",
    "help",
}
_FIELD_STOP_WORDS = {
    "should", "can", "may", "could", "would", "what", "when", "how", "which",
    "where", "is", "are", "has", "have", "do", "does", "did", "will", "my",
    "this", "the", "i", "it", "field", "farm", "paddy",
    "actually",
    "spray", "apply", "treat", "for", "against", "leaf", "blast", "rice",
    "yellowing", "stress", "stressed", "fungicide", "disease", "pest",
}
_GENERIC_FIELD_WORDS = {"sl", "paddy", "field", "fields", "farm", "farms"}
_PROBLEM_DETAIL = re.compile(
    r"\b(?:blast|spot|blight|rot|wilt|hopper|borer|worm|mite|pest|disease|fung\w*|"
    r"insect\w*|weed\w*|yellow\w*|stress\w*|deficien\w*|lodg\w*|top[\s-]?dress\w*|"
    r"fertili[sz]\w*|urea|nitrogen|phosph\w*|potass\w*|irrigat\w*|drain\w*|harvest\w*)\b",
    re.IGNORECASE,
)


def _normalise(text: str) -> str:
    return " ".join(re.findall(r"[a-z0-9]+", text.casefold()))


def classify_question(text: str) -> QuestionType | None:
    """Classify common agricultural asks without an extra model call."""
    is_knowledge = bool(
        _AGRICULTURE.search(text)
        and (_KNOWLEDGE.search(text) or (_REFERENCE_KNOWLEDGE.search(text) and "?" in text))
    )
    general_reference = bool(
        _AGRICULTURE.search(text)
        and _REFERENCE_KNOWLEDGE.search(text)
        and "?" in text
        and not _FIELD_CONTEXT.search(text)
        and not _TIMEFRAME.search(text)
    )
    if general_reference:
        return "knowledge"
    if _DECISION.search(text):
        return "decision"
    if is_knowledge and not _FIELD_CONTEXT.search(text):
        return "knowledge"
    if _FIELD_STATE.search(text) and re.search(
        r"\b(?:is|are|has|have|how|what|will|did)\b", text, re.IGNORECASE
    ) and ("?" in text or re.search(
        r"\b(?:ndvi|satellite|field\s+health|stressed?|stress|yellow(?:ing)?|growth|rainfall|rain\w*)\b",
        text,
        re.IGNORECASE,
    )) and (_FIELD_CONTEXT.search(text) or not is_knowledge):
        return "field_state"
    if is_knowledge:
        return "knowledge"
    if _AGRICULTURE.search(text) and ("?" in text or re.search(r"\b(?:need|help|advice)\b", text, re.IGNORECASE)):
        return "unclear"
    return None


def _is_explicit_field_reference(text: str) -> bool:
    if _FIELD_ID.search(text):
        return True
    for match in _FIELD_CUE.finditer(text):
        candidate = match.group(1).split()[0].casefold()
        if candidate not in _FIELD_STOP_WORDS:
            return True
    return False


def _should_resolve_field(text: str, pending_slot: str | None) -> bool:
    if _FIELD_ID.search(text):
        return True
    if pending_slot == "field" and text.strip().casefold() not in _NON_ANSWERS:
        return True
    cue = _FIELD_CUE.search(text)
    if cue and cue.group(1).split()[0].casefold() not in _FIELD_STOP_WORDS:
        return True
    words = re.findall(r"\b[A-Z][A-Za-z0-9-]*\b", text)
    if len(words) == 1 and words[0].casefold() not in _FIELD_STOP_WORDS:
        return True
    if pending_slot == "problem":
        return False
    return any(word.casefold() not in _FIELD_STOP_WORDS for word in words[1:])


def _parse_field_list(result: Any) -> list[dict[str, str]]:
    """Validate FieldSat's list_fields result without passing its text to a model."""
    payload: Any = result
    if isinstance(payload, Sequence) and not isinstance(payload, str | bytes | dict):
        texts = [part["text"] for part in payload if isinstance(part, dict) and isinstance(part.get("text"), str)]
        if len(texts) != 1:
            raise ValueError("FieldSat returned an unexpected field listing.")
        payload = json.loads(texts[0])
    elif isinstance(payload, str):
        payload = json.loads(payload)
    if not isinstance(payload, dict) or not isinstance(payload.get("fields"), list):
        raise TypeError("FieldSat returned an unexpected field listing.")
    fields = payload["fields"]
    if not all(
        isinstance(item, dict)
        and all(isinstance(item.get(key), str) and item[key].strip() for key in ("id", "name", "crop"))
        for item in fields
    ):
        raise ValueError("FieldSat returned an invalid field record.")
    return cast(list[dict[str, str]], fields)


def _match_field(text: str, fields: list[dict[str, str]]) -> dict[str, str] | None:
    normalized_text = f" {_normalise(text)} "
    matches = []
    for field in fields:
        field_id = field["id"]
        id_alias = field_id.casefold().replace("sl-paddy-", "").replace("-", " ")
        name_alias = _normalise(field["name"])
        aliases = {
            _normalise(field_id),
            _normalise(id_alias),
            " ".join(word for word in name_alias.split() if word not in _GENERIC_FIELD_WORDS),
        }
        aliases.discard("")
        if any(f" {alias} " in normalized_text for alias in aliases):
            matches.append(field)
    return matches[0] if len(matches) == 1 else None


def _problem_from_text(text: str, question_type: QuestionType, pending_slot: str | None) -> str | None:
    value = text.strip().strip(" .?!,")
    if value.casefold() in _NON_ANSWERS:
        return None
    if pending_slot == "problem":
        marked = re.search(r"\b(?:crop\s+)?(?:problem|issue)\s*(?:is|:)\s*(.+)", value, re.IGNORECASE)
        if marked:
            value = marked.group(1).strip()
        else:
            value = re.sub(r"^actually[,\s]+", "", value, flags=re.IGNORECASE)
            value = re.sub(r"^(?:the problem is|the issue is|it is|it's|for)\s+", "", value, flags=re.IGNORECASE)
        value = re.split(r"\b(?:and|but)\s+(?:the\s+)?field\b", value, maxsplit=1, flags=re.IGNORECASE)[0]
        return value if value and len(value) <= 120 and _PROBLEM_DETAIL.search(value) else None
    if question_type == "field_state":
        return value[:120] if value else None
    if question_type != "decision":
        return None

    target = re.search(r"\b(?:for|against|to treat|to control)\s+(.+)", text, re.IGNORECASE)
    if target:
        value = target.group(1).strip(" .?!,")
        value = _TIMEFRAME.split(value)[0].strip(" .?!,")
        value = re.split(r"\b(?:on|in|at)\s+(?:my\s+)?(?:SL-PADDY-|field\b)", value, maxsplit=1, flags=re.IGNORECASE)[0]
        return value if value and value.casefold() not in _NON_ANSWERS else None

    objective = _DECISION_PREFIX.sub("", text).strip(" .?!,")
    objective = _TIMEFRAME.sub("", objective).strip(" .?!,")
    objective = re.sub(r"\b(?:my|this|the)\s+(?:paddy\s+)?field\b", "", objective, flags=re.IGNORECASE)
    objective = _FIELD_ID.sub("", objective)
    objective = " ".join(objective.split())
    # Spraying or treatment needs a target problem; a specific input or field task is itself an objective.
    if re.search(r"\b(?:spray|spraying|treat|treatment|control)\b", objective, re.IGNORECASE):
        treatment = re.search(
            r"\b(?:fungicide|pesticide|herbicide|insecticide|fertili[sz]er|urea)\b",
            objective,
            re.IGNORECASE,
        )
        return objective[:120] if treatment else None
    if re.fullmatch(r"fertili[sz]e", objective, re.IGNORECASE):
        return objective[:120]
    return objective[:120] if objective and len(objective.split()) >= 2 else None


def _field_question(resolution_failed: bool) -> str:
    if resolution_failed:
        return "I couldn't verify that field. Which registered field should I use?"
    return "Which field should I use?"


def _clarification(slot: str, question_type: QuestionType, resolution_failed: bool = False) -> str:
    if slot == "field":
        return _field_question(resolution_failed)
    if slot == "problem" and question_type == "decision":
        return "What crop problem are you trying to treat or address?"
    return "What would you like to know or decide about your paddy field?"


def _safe_limit_message(
    slot: str,
    verified_field: str | None = None,
    resolution_failed: bool = False,
) -> str:
    missing = "the field" if slot == "field" else "the crop problem or decision objective"
    if verified_field:
        acknowledgement = f"I'll use the verified field {verified_field}. "
    elif resolution_failed:
        acknowledgement = "I couldn't verify that field correction. "
    else:
        acknowledgement = ""
    return f"{acknowledgement}I still need {missing} before I can help. I won't guess or recommend an action without it."


class AskFirstMiddleware(AgentMiddleware[AgriVibeState, FarmerContext]):
    """Stops incomplete requests before the orchestrator can call any specialist."""

    def __init__(self, field_tools):
        self.list_fields = next(tool for tool in field_tools if tool.name == "list_fields")

    @hook_config(can_jump_to=["end"])
    async def abefore_agent(self, state: AgentState, runtime: Runtime[FarmerContext]) -> dict[str, Any] | None:
        human = next((message for message in reversed(state["messages"]) if isinstance(message, HumanMessage)), None)
        if human is None or not isinstance(human.text, str):
            return None

        message = redact_personal_data(human.text)
        typed_state = cast(AgriVibeState, state)
        previous = typed_state.get("ask_first")
        pending = previous is not None and previous.get("requested_slot") is not None
        classified = classify_question(message)
        new_request = bool(pending and classified is not None)
        active = previous if pending and not new_request else None
        if active is None and classified is None:
            return None
        question_type: QuestionType = (
            cast(QuestionType, active["question_type"]) if active else classified or "unclear"
        )
        objective = active["objective"] if active else message
        previous_count = active["clarification_count"] if active else 0
        requested_slot = active["requested_slot"] if active else None
        requirements: Requirements = dict(typed_state.get("requirements") or {})
        intake_tools_called: list[str] = []
        explicit_field = _is_explicit_field_reference(message)
        field_candidate = question_type != "knowledge" and _should_resolve_field(message, requested_slot)
        if requested_slot == "field" and field_candidate:
            explicit_field = True
        resolution_failed = False
        resolved_field: dict[str, str] | None = None

        if field_candidate:
            try:
                listing = await self.list_fields.ainvoke({})
                intake_tools_called.append("list_fields")
                fields = _parse_field_list(listing)
                resolved_field = _match_field(message, fields)
                if resolved_field is not None:
                    requirements["field_id"] = resolved_field["id"]
                    requirements["crop"] = resolved_field["crop"]
                    explicit_field = True
                elif explicit_field:
                    resolution_failed = True
                    requirements.pop("field_id", None)
                    requirements.pop("crop", None)
            except Exception as error:  # noqa: BLE001 - field resolution failure is reported safely to the farmer
                logger.warning("FieldSat field resolution failed:\n%s", sanitized_exception_text(error))
                record("field_resolution_unavailable", "FieldSat could not verify the supplied field")
                resolution_failed = True
                requirements.pop("field_id", None)
                requirements.pop("crop", None)
                explicit_field = True

        store = runtime.store
        saved = store.get(("farmers", runtime.context.user_id), "farm") if store else None
        saved_farm = saved.value if saved is not None and isinstance(saved.value, dict) else {}
        if resolved_field is None and not explicit_field:
            pending_field = requirements.get("field_id") if active else None
            saved_field = saved_farm.get("field_id")
            saved_crop = saved_farm.get("crop")
            if pending_field:
                requirements["field_id"] = pending_field
            elif isinstance(saved_field, str) and saved_field:
                requirements["field_id"] = saved_field
                if isinstance(saved_crop, str) and saved_crop:
                    requirements["crop"] = saved_crop

        if active and requested_slot == "problem" and not resolved_field:
            problem = _problem_from_text(message, question_type, requested_slot)
            if problem is not None:
                requirements["problem"] = redact_personal_data(problem)
        elif active and requested_slot == "field":
            # A reply can fill both slots at once (for example, "Minneriya field for leaf blast").
            # Use the normal decision parser after field resolution so it keeps only the treatment target.
            problem = _problem_from_text(message, question_type, None)
            if problem is not None:
                requirements["problem"] = redact_personal_data(problem)

        if question_type == "field_state":
            requirements["problem"] = redact_personal_data(objective)
            requirements.setdefault("timeframe", "now")
        elif question_type == "decision":
            problem = requirements.get("problem") if active else _problem_from_text(message, question_type, None)
            if active and problem is None:
                problem = _problem_from_text(objective, question_type, None)
            if problem is None:
                requirements.pop("problem", None)
            else:
                requirements["problem"] = redact_personal_data(problem)
            timeframe = _TIMEFRAME.search(objective)
            requirements["timeframe"] = timeframe.group(0) if timeframe else "now"

        if question_type == "unclear":
            missing = "objective"
        elif question_type in {"field_state", "decision"} and not requirements.get("field_id"):
            missing = "field"
        elif question_type == "decision" and not requirements.get("problem"):
            missing = "problem"
        else:
            missing = None

        response: dict[str, Any] = {
            "requirements": requirements,
            "intake_tools_called": intake_tools_called,
            "response_status": "answered",
        }
        if missing is not None:
            if previous_count >= 2:
                response.update(
                    ask_first=AskFirstState(
                        question_type=question_type,
                        objective=objective,
                        clarification_count=previous_count,
                        requested_slot=missing,
                        status="answered",
                    ),
                    messages=[AIMessage(content=_safe_limit_message(
                        missing,
                        resolved_field["id"] if resolved_field is not None else None,
                        resolution_failed,
                    ))],
                )
            else:
                count = previous_count + 1
                question = _clarification(missing, question_type, resolution_failed)
                response.update(
                    ask_first=AskFirstState(
                        question_type=question_type,
                        objective=objective,
                        clarification_count=count,
                        requested_slot=missing,
                        status="needs_clarification",
                    ),
                    response_status="needs_clarification",
                    messages=[AIMessage(content=question)],
                )
            return response | {"jump_to": "end"}

        response["ask_first"] = AskFirstState(
            question_type=question_type,
            objective=objective,
            clarification_count=0,
            requested_slot=None,
            status="processing",
        )
        return response

    def after_model(self, state: AgentState, runtime: Runtime[FarmerContext]) -> dict[str, Any] | None:
        """Replace a premature Advisory call with the missing decision-evidence specialists."""
        typed_state = cast(AgriVibeState, state)
        ask_first = typed_state.get("ask_first")
        if not ask_first or ask_first["question_type"] != "decision" or ask_first["status"] != "processing":
            return None
        last = state["messages"][-1]
        if not isinstance(last, AIMessage) or not any(
            call["name"] == "ask_advisory_agent" for call in last.tool_calls
        ):
            return None

        findings = typed_state.get("findings") or {}
        required = {
            "ask_weather_agent": {"task": "Recent and forecast rain relevant to the decision"},
            "ask_farm_context_agent": {"task": "Current field condition and satellite data quality"},
            "ask_knowledge_agent": {
                "question": ask_first.get("objective") or typed_state.get("requirements", {}).get("problem", "")
            },
        }
        finding_for = {
            "ask_weather_agent": "weather",
            "ask_farm_context_agent": "farm_context",
            "ask_knowledge_agent": "knowledge",
        }
        missing = [name for name, finding in finding_for.items() if finding not in findings]
        if not missing:
            return None

        retained = [call for call in last.tool_calls if call["name"] != "ask_advisory_agent"]
        present = {call["name"] for call in retained}
        # Run calls the model already selected first. In particular, save_requirements must finish before
        # field-bound specialists read it; the next model step will be intercepted again if it retries Advisory.
        generated = [] if retained else [
            {"name": name, "args": required[name], "id": f"required-evidence-{name}"}
            for name in missing
            if name not in present
        ]
        return {"messages": [AIMessage(id=last.id, content=last.content, tool_calls=[*retained, *generated])]}

    def after_agent(self, state: AgentState, runtime: Runtime[FarmerContext]) -> dict[str, Any] | None:
        ask_first = cast(AgriVibeState, state).get("ask_first")
        if ask_first is None or ask_first["status"] != "processing":
            return None
        return {
            "ask_first": AskFirstState(
                question_type="unclear",
                objective="",
                clarification_count=0,
                requested_slot=None,
                status="answered",
            )
        }
