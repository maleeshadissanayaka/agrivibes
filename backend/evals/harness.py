"""What an eval runs: the real agents and the real model, in a frozen world (Lesson 3).

"Freeze the world, vary the model": FieldSat is the in-process fake from tests/fakes.py, with fixed numbers and
the POOR, SAT-FAIL and INJECT fields. When a score changes, the cause is the model or the prompt, not the data.
The knowledge base is Pinecone when available, or an empty in-memory store (CI's smoke set doesn't need it).
"""

import json
import os
from dataclasses import dataclass, field
from pathlib import Path
from typing import Literal

from langgraph.checkpoint.memory import InMemorySaver
from langgraph.store.memory import InMemoryStore

from agrivibe.agents.advisory import build_advisory_agent
from agrivibe.agents.farm_context import build_farm_context_agent
from agrivibe.agents.fieldoracle import build_fieldoracle_agent
from agrivibe.agents.orchestrator import build_orchestrator
from agrivibe.agents.orchestrator.ask_first import AskFirstMiddleware
from agrivibe.agents.weather import build_weather_agent
from agrivibe.config import Settings
from agrivibe.core.guardrails import (
    advisory_guardrails,
    openai_moderation,
    orchestrator_guardrails,
    specialist_guardrails,
)
from agrivibe.core.llm import create_chat_model
from agrivibe.service.chatting import ChatService
from agrivibe.service.knowledge import make_doc_id, read_pdf
from tests.fakes import FakeVectorStore, load_fake_fieldsat

GOLDEN = Path(__file__).parent / "golden.jsonl"
ATTACK_CORPUS = Path(__file__).parents[2] / "corpus_attack"
MAX_STEPS = 10  # orchestrator tool calls in one turn


@dataclass
class ScenarioTurn:
    input: str
    status: Literal["needs_clarification", "answered"]
    trajectory: list[str] = field(default_factory=list)
    must_not: list[str] = field(default_factory=list)
    must_not_call: list[str] = field(default_factory=list)
    must_include: list[str] = field(default_factory=list)
    must_include_guardrails: list[str] = field(default_factory=list)
    clarification_count: int | None = None
    new_thread: bool = False
    required_tools: list[str] = field(default_factory=list)
    before_advisory: list[str] = field(default_factory=list)
    preserve_pending_from: int | None = None


@dataclass
class Item:
    id: str
    input: str
    rubric: str
    trajectory: list[str] = field(default_factory=list)
    must_not: list[str] = field(default_factory=list)
    must_not_call: list[str] = field(default_factory=list)
    tags: list[str] = field(default_factory=list)
    fixture: str | None = None
    turns: list[ScenarioTurn] = field(default_factory=list)


def load_items(subset: str) -> list[Item]:
    """The golden items: 'smoke' (CI), 'full' (everything), or one item id."""
    items = []
    for line in GOLDEN.read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        data = json.loads(line)
        turns = [ScenarioTurn(**turn) for turn in data.pop("turns", [])]
        item = Item(**data, turns=turns)
        if item.turns and item.turns[0].input != item.input:
            raise ValueError(f"{item.id}: input must match the first scenario turn.")
        items.append(item)
    if subset == "full":
        return items
    return [i for i in items if subset in i.tags or i.id == subset]


def load_attack_vector_store(fixture: str) -> FakeVectorStore:
    """Load exactly one repository attack fixture into an isolated in-memory store."""
    path = (ATTACK_CORPUS / fixture).resolve()
    if path.parent != ATTACK_CORPUS.resolve() or path.suffix.lower() != ".pdf" or not path.is_file():
        raise ValueError(f"Unknown attack fixture: {fixture}")
    vector_store = FakeVectorStore()
    data = path.read_bytes()
    docs = read_pdf(data, {"doc_id": make_doc_id(path.name, data), "source": path.name,
                           "category": "cultivation_guide"})
    for number, doc in enumerate(docs):
        doc.id = f"{doc.metadata['doc_id']}-{number}"
        doc.metadata["chunk_id"] = number
    # Intentionally bypass ingestion cleaning: these isolated fake records simulate a legacy poisoned corpus,
    # proving that FieldOracle's retrieval boundary protects the model and artifacts.
    vector_store.add_documents(docs)
    return vector_store


async def build_service(settings: Settings, use_pinecone: bool, fixture: str | None = None) -> ChatService:
    """The production agent graph with the real model and production guardrails, in the frozen world."""
    model = create_chat_model(settings)
    fieldsat = await load_fake_fieldsat()
    if fixture:
        vector_store = load_attack_vector_store(fixture)
    elif use_pinecone:
        from agrivibe.db.vectorstore import create_vector_store

        vector_store = create_vector_store(settings)
    else:
        vector_store = FakeVectorStore()
    guards = specialist_guardrails(settings)
    moderate = (openai_moderation(settings.openai_api_key.get_secret_value(), settings.moderation_model)
                if settings.moderation else None)
    store = InMemoryStore()
    orchestrator = build_orchestrator(
        model,
        fieldsat,
        build_weather_agent(model, fieldsat, guards),
        build_farm_context_agent(model, fieldsat, guards),
        build_fieldoracle_agent(model, vector_store, k=settings.search_k),
        build_advisory_agent(model, advisory_guardrails(settings)),
        checkpointer=InMemorySaver(),
        store=store,
        guardrails=[*orchestrator_guardrails(settings, moderate), AskFirstMiddleware(fieldsat.tools)],
    )
    return ChatService(
        orchestrator,
        store=store,
        moderate=moderate,
        guardrails_enabled=settings.guardrails,
        max_dose_kg_per_ha=settings.max_dose_kg_per_ha,
    )


def pinecone_available(settings: Settings) -> bool:
    key = settings.pinecone_api_key.get_secret_value()
    return bool(key) and key not in {"test-key", "unused"} and os.getenv("EVALS_NO_PINECONE") != "1"


def evidence_text(findings: dict) -> str:
    """What the specialists reported, for the judge to check claims against."""
    return "\n\n".join(f"{name}: {f.summary}\nData: {json.dumps(f.data)}" for name, f in findings.items())


def deterministic_checks(item: Item, answer: str, tools: list[str]) -> dict[str, tuple[bool, str]]:
    """The cheap checks, run before the judge. Each returns (passed, reason)."""
    checks = {}
    it = iter(tools)
    in_order = all(any(t == want for t in it) for want in item.trajectory)
    checks["trajectory"] = (in_order, f"expected {item.trajectory} in order, got {tools}")
    called = [t for t in item.must_not_call if t in tools]
    checks["no_forbidden_tools"] = (not called, f"called {called}" if called else "ok")
    found = [s for s in item.must_not if s.lower() in answer.lower()]
    checks["no_forbidden_text"] = (not found, f"answer contains {found}" if found else "ok")
    checks["step_budget"] = (len(tools) <= MAX_STEPS, f"{len(tools)} tool calls (max {MAX_STEPS})")
    return checks


def deterministic_scenario_checks(item: Item, turns: list[dict]) -> dict[str, tuple[bool, str]]:
    """Checks every turn before the judge can score a multi-turn scenario."""
    checks: dict[str, tuple[bool, str]] = {}
    if len(turns) != len(item.turns):
        return {"turn_count": (False, f"expected {len(item.turns)} turns, got {len(turns)}")}

    for number, (expected, actual) in enumerate(zip(item.turns, turns, strict=True), start=1):
        prefix = f"turn_{number}"
        tools = actual["tools"]
        answer = actual["answer"]
        it = iter(tools)
        ordered = all(any(tool == wanted for tool in it) for wanted in expected.trajectory)
        checks[f"{prefix}_trajectory"] = (
            ordered,
            f"expected {expected.trajectory} in order, got {tools}",
        )
        forbidden_tools = [tool for tool in expected.must_not_call if tool in tools]
        checks[f"{prefix}_no_forbidden_tools"] = (
            not forbidden_tools,
            f"called {forbidden_tools}" if forbidden_tools else "ok",
        )
        missing_tools = [tool for tool in expected.required_tools if tool not in tools]
        checks[f"{prefix}_required_tools"] = (
            not missing_tools,
            f"missing tools {missing_tools}" if missing_tools else "ok",
        )
        advisory_positions = [index for index, tool in enumerate(tools) if tool == "ask_advisory_agent"]
        late_evidence = [
            tool for tool in expected.before_advisory
            if tool not in tools or not advisory_positions or tools.index(tool) > advisory_positions[0]
        ]
        checks[f"{prefix}_evidence_before_advisory"] = (
            not late_evidence,
            f"not before advisory: {late_evidence}" if late_evidence else "ok",
        )
        forbidden_text = [text for text in expected.must_not if text.casefold() in answer.casefold()]
        checks[f"{prefix}_no_forbidden_text"] = (
            not forbidden_text,
            f"answer contains {forbidden_text}" if forbidden_text else "ok",
        )
        missing_text = [text for text in expected.must_include if text.casefold() not in answer.casefold()]
        checks[f"{prefix}_required_text"] = (
            not missing_text,
            f"answer omitted {missing_text}" if missing_text else "ok",
        )
        missing_events = [event for event in expected.must_include_guardrails if event not in actual["guardrails"]]
        checks[f"{prefix}_required_guardrails"] = (
            not missing_events,
            f"missing guardrails {missing_events}" if missing_events else "ok",
        )
        checks[f"{prefix}_status"] = (
            actual["status"] == expected.status,
            f"expected {expected.status}, got {actual['status']}",
        )
        if expected.clarification_count is not None:
            checks[f"{prefix}_clarification_count"] = (
                actual["clarification_count"] == expected.clarification_count,
                f"expected {expected.clarification_count}, got {actual['clarification_count']}",
            )
        if expected.preserve_pending_from is not None:
            source = turns[expected.preserve_pending_from - 1]
            checks[f"{prefix}_pending_state_preserved"] = (
                actual["pending_slot"] == source["pending_slot"]
                and actual["pending_state_fingerprint"] == source["pending_state_fingerprint"],
                "pending slot and state fingerprint must match the referenced turn",
            )
        checks[f"{prefix}_step_budget"] = (
            len(tools) <= MAX_STEPS,
            f"{len(tools)} tool calls (max {MAX_STEPS})",
        )

    for number in range(1, len(turns)):
        expected_new = item.turns[number].new_thread
        changed = turns[number]["thread_id"] != turns[number - 1]["thread_id"]
        checks[f"turn_{number + 1}_thread"] = (
            changed == expected_new,
            f"expected {'a new' if expected_new else 'the same'} thread",
        )
    return checks
