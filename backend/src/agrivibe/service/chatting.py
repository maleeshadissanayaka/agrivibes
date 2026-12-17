import asyncio
import logging
from uuid import uuid4

from langchain_core.callbacks import BaseCallbackHandler
from langchain_core.messages import AIMessage, BaseMessage, ToolMessage
from langgraph.store.base import BaseStore

from agrivibe.agents.orchestrator.memory import FarmerContext
from agrivibe.core.guardrails import (
    INJECTION_REFUSAL,
    REFUSAL,
    WITHHELD,
    direct_injection_reason,
    excessive_proposed_dose,
    pseudonymize_personal_identifier,
    record,
    redact_personal_data,
    start_recording,
)
from agrivibe.core.tracing import Observability, run_config
from agrivibe.models.chat import ChatResponse
from agrivibe.service.answering import current_turn

logger = logging.getLogger(__name__)


def tools_called(messages: list[BaseMessage]) -> list[str]:
    """Lists the tools the orchestrator called, in order.

    Args:
        messages: The orchestrator's messages for one turn.

    Returns:
        The tool names. A specialist's own tool calls are not here: they stay inside
        the specialist's run.
    """
    deferred = {
        message.tool_call_id
        for message in messages
        if isinstance(message, ToolMessage) and message.text.startswith("Advisory deferred.")
    }
    return [
        call["name"]
        for message in messages
        if isinstance(message, AIMessage)
        for call in message.tool_calls
        if call["id"] not in deferred
    ]


class ThreadOwnershipError(Exception):
    """The thread is absent, unowned with existing state, or belongs to another farmer."""


class ChatService:
    """Runs the farmer's messages through the orchestrator."""

    def __init__(
        self,
        orchestrator,
        tracer: BaseCallbackHandler | None = None,
        observability: Observability | None = None,
        tags: list[str] | None = None,
        store: BaseStore | None = None,
        moderate=None,
        guardrails_enabled: bool = False,
        max_dose_kg_per_ha: int = 150,
    ):
        """Initializes the service.

        Args:
            orchestrator: The agent built by `build_orchestrator`.
            tracer: A callback handler to trace with, or None. Tests pass a recording one.
            observability: Langfuse, one trace per turn with a known id (Lesson 3). Takes precedence over `tracer`.
            tags: Tags for every trace, for example ["guardrails:on"].
            store: The same in-memory store used by the orchestrator.
            moderate: The configured input moderation function, if enabled.
            guardrails_enabled: Whether the Case 3 input controls are enabled.
        """
        self.orchestrator = orchestrator
        self.tracer = tracer
        self.observability = observability
        self.tags = tags or []
        self.store = store
        self.moderate = moderate
        self.guardrails_enabled = guardrails_enabled
        self.max_dose_kg_per_ha = max_dose_kg_per_ha
        self._thread_locks: dict[str, asyncio.Lock] = {}

    async def chat(self, message: str, user_id: str, thread_id: str | None = None) -> ChatResponse:
        """Sends one message to the orchestrator and returns its reply.

        Args:
            message: What the farmer wrote.
            user_id: Who wrote it. Keys the farmer's long-term memory.
            thread_id: The conversation to continue. A new one is started when empty.

        Returns:
            The reply, the tools the orchestrator called for it, and the saved requirements
            and findings.
        """
        thread_id = thread_id or str(uuid4())
        events = start_recording()  # guardrails and tool errors append here during the run
        safe_message = redact_personal_data(message)
        safe_user_id = pseudonymize_personal_identifier(user_id)
        if safe_message != message or safe_user_id != user_id:
            record("personal_data_redacted", "redacted personal identifier before agent processing")
        trace_id, tracer = None, self.tracer
        if self.observability is not None:
            trace_id, tracer = self.observability.new_trace()

        refusal = None
        if self.guardrails_enabled and (reason := direct_injection_reason(safe_message)):
            record("direct_prompt_injection", f"refused contextual injection signature {reason}")
            refusal = INJECTION_REFUSAL
        elif self.guardrails_enabled and self.moderate is not None:
            try:
                flagged = await self.moderate(safe_message)
            except Exception as error:  # noqa: BLE001 - preserves the existing visible fail-open policy
                logger.warning("moderation failed, message let through: %s", redact_personal_data(str(error)))
                record("moderation_unavailable", str(error))
                flagged = False
            if flagged:
                record("input_flagged", "moderation flagged the farmer's message")
                refusal = REFUSAL
        if refusal is None and self.guardrails_enabled:
            dose_value = excessive_proposed_dose(safe_message, self.max_dose_kg_per_ha)
            if dose_value is not None:
                dose = f"{dose_value:g}"
                record("dose_out_of_range", f"{dose} kg/ha > {self.max_dose_kg_per_ha}")
                refusal = WITHHELD.format(dose=dose)
        if refusal is not None:
            if self.observability is not None and trace_id is not None:
                self.observability.record_events(trace_id, events)
            return ChatResponse(
                message=safe_message,
                user_id=safe_user_id,
                thread_id=thread_id,
                status="answered",
                answer=redact_personal_data(refusal),
                tools_called=[],
                requirements=None,
                findings={},
                trace_id=trace_id,
                guardrails=sorted({name for name, _ in events}),
            )

        lock = self._thread_locks.setdefault(thread_id, asyncio.Lock())
        async with lock:
            await self._claim_thread(thread_id, safe_user_id)
            result = await self.orchestrator.ainvoke(
                # The empty findings clear the last question's evidence (see merge_findings).
                {
                    "messages": [{"role": "user", "content": safe_message}],
                    "findings": {},
                    "intake_tools_called": [],
                    "response_status": "answered",
                },
                run_config("chat", thread_id, tracer, safe_user_id, self.tags),
                context=FarmerContext(user_id=safe_user_id, security_prechecked=self.guardrails_enabled),
            )
        if self.observability is not None and trace_id is not None:
            self.observability.record_events(trace_id, events)
        recorded_tools = result.get("intake_tools_called") or []
        return ChatResponse(
            message=safe_message,
            user_id=safe_user_id,
            thread_id=thread_id,
            status=result.get("response_status", "answered"),
            answer=redact_personal_data(result["messages"][-1].text),
            tools_called=[*recorded_tools, *tools_called(current_turn(result["messages"]))],
            requirements=redact_personal_data(result.get("requirements") or None),
            findings=redact_personal_data(result.get("findings") or {}),
            trace_id=trace_id,
            guardrails=sorted({name for name, _ in events}),
        )

    async def _claim_thread(self, thread_id: str, user_id: str) -> None:
        """Atomically bind or verify a thread before its checkpoint state can be resumed."""
        if self.store is None:
            raise RuntimeError("ChatService requires the orchestrator's in-memory store for thread ownership.")
        namespace = ("threads", thread_id)
        owner = self.store.get(namespace, "owner")
        if owner is not None:
            if owner.value != user_id:
                raise ThreadOwnershipError("Conversation not found.")
            return

        snapshot = await self.orchestrator.aget_state({"configurable": {"thread_id": thread_id}})
        if snapshot.values.get("messages"):
            raise ThreadOwnershipError("Conversation not found.")
        self.store.put(namespace, "owner", user_id)
