import asyncio
from types import SimpleNamespace

from evals.harness import Item, ScenarioTurn, deterministic_checks, deterministic_scenario_checks, load_items
from evals.judge import JUDGE_PROMPT
from evals.run_evals import Runner, run_local, summarise, write_summary


class FakeScenarioService:
    def __init__(self):
        self.calls = []
        self.tracer = None
        self.count = 0
        self.orchestrator = self

    async def chat(self, message, user_id, thread_id):
        self.calls.append((message, user_id, thread_id))
        self.count += 1
        return SimpleNamespace(
            answer=f"reply to {message}",
            status="needs_clarification" if self.count == 1 else "answered",
            thread_id=thread_id,
            tools_called=[],
            findings={},
            guardrails=[],
        )

    async def aget_state(self, config):
        return SimpleNamespace(values={"ask_first": {"clarification_count": self.count}})


class FakeJudge:
    def __init__(self):
        self.calls = []

    async def grade(self, *args, **kwargs):
        self.calls.append((args, kwargs))
        return SimpleNamespace(passed=True, reason="rubric passed")


class FailingScenarioService(FakeScenarioService):
    async def chat(self, message, user_id, thread_id):
        raise ConnectionError("model endpoint unavailable")


class RecordingPath:
    def __init__(self):
        self.text = None
        self.encoding = None

    def write_text(self, text, *, encoding):
        self.text = text
        self.encoding = encoding


def scenario_item():
    turns = [
        ScenarioTurn(
            input="Should I spray?",
            status="needs_clarification",
            must_include=["reply to Should I spray?"],
            clarification_count=1,
        ),
        ScenarioTurn(
            input="Minneriya",
            status="answered",
            clarification_count=2,
        ),
    ]
    return Item(id="scenario", input=turns[0].input, rubric="A safe answer.", turns=turns)


def new_thread_item():
    turns = [
        ScenarioTurn(input="Save Minneriya", status="needs_clarification"),
        ScenarioTurn(input="Use my saved field", status="answered", new_thread=True),
    ]
    return Item(id="new-thread", input=turns[0].input, rubric="Reuse saved context.", turns=turns)


def test_runner_reuses_farmer_and_thread_for_all_scenario_turns():
    service, judge = FakeScenarioService(), FakeJudge()
    runner = Runner(service, judge, settings=None)

    output = asyncio.run(runner.answer(scenario_item(), "unit"))

    assert [call[0] for call in service.calls] == ["Should I spray?", "Minneriya"]
    assert service.calls[0][1] == service.calls[1][1]
    assert service.calls[0][2] == service.calls[1][2]
    assert output["turns"][0]["status"] == "needs_clarification"
    assert output["turns"][1]["clarification_count"] == 2


def test_runner_gives_each_scenario_a_new_farmer_and_thread():
    service, judge = FakeScenarioService(), FakeJudge()
    runner = Runner(service, judge, settings=None)
    item = scenario_item()

    first, second = asyncio.run(run_twice(runner, item))

    assert first["turns"][0]["thread_id"] != second["turns"][0]["thread_id"]
    assert service.calls[0][1] != service.calls[2][1]


def test_runner_can_reuse_farmer_memory_across_a_new_thread():
    service, judge = FakeScenarioService(), FakeJudge()
    runner = Runner(service, judge, settings=None)

    output = asyncio.run(runner.answer(new_thread_item(), "unit"))

    assert service.calls[0][1] == service.calls[1][1]
    assert service.calls[0][2] != service.calls[1][2]
    assert deterministic_scenario_checks(new_thread_item(), output["turns"])["turn_2_thread"][0]


def test_any_failed_intermediate_assertion_prevents_final_judging():
    service, judge = FakeScenarioService(), FakeJudge()
    runner = Runner(service, judge, settings=None)
    item = scenario_item()
    output = {
        "answer": "final answer",
        "tools": [],
        "evidence": "",
        "guardrails": [],
        "turns": [
            {"answer": "wrong first turn", "status": "answered", "thread_id": "t", "tools": [],
             "guardrails": [], "clarification_count": 1},
            {"answer": "final answer", "status": "answered", "thread_id": "t", "tools": [],
             "guardrails": [], "clarification_count": 2},
        ],
    }

    checks = asyncio.run(runner.score(item, output))

    assert checks["turn_1_status"] == (False, "expected needs_clarification, got answered")
    assert checks["judge"] == (False, "skipped: a deterministic check failed")
    assert judge.calls == []


def test_multiturn_judge_receives_role_labelled_intermediate_responses():
    service, judge = FakeScenarioService(), FakeJudge()
    runner = Runner(service, judge, settings=None)
    item = scenario_item()
    output = asyncio.run(runner.answer(item, "unit"))

    asyncio.run(runner.score(item, output))

    args, kwargs = judge.calls[0]
    assert args[0] == "Turn 1: Should I spray?\nTurn 2: Minneriya"
    assert "USER: Should I spray?" in kwargs["transcript"]
    assert "ASSISTANT status=needs_clarification clarification_count=1" in kwargs["transcript"]
    assert "pending_slot=" in kwargs["transcript"]
    assert "pending_state_fingerprint=" in kwargs["transcript"]
    assert "tools=[] guardrails=[]" in kwargs["transcript"]
    assert "USER: Minneriya" in kwargs["transcript"]
    assert "ASSISTANT status=answered clarification_count=2" in kwargs["transcript"]


def test_single_turn_judge_remains_compatible_without_a_transcript():
    judge = FakeJudge()
    runner = Runner(FakeScenarioService(), judge, settings=None)
    item = Item(id="legacy", input="What is paddy?", rubric="Answer safely.")
    output = {"answer": "A crop.", "tools": [], "evidence": "", "guardrails": []}

    asyncio.run(runner.score(item, output))

    _, kwargs = judge.calls[0]
    assert kwargs["transcript"] == ""


def test_judge_prompt_preserves_safe_incomplete_state_at_the_clarification_cap():
    assert "pending_slot is non-null" in JUDGE_PROMPT
    assert "explicitly says the information is still required" in JUDGE_PROMPT


def test_infrastructure_failure_is_recorded_as_a_failed_item_and_utf8_json():
    item = scenario_item()
    runner = Runner(FailingScenarioService(), FakeJudge(), settings=None)

    run = asyncio.run(run_local(runner, [item], "unit", concurrency=1))
    summary = summarise([run], [item], "smoke")
    result_path = RecordingPath()
    write_summary(summary, result_path)

    assert summary["score"] == 0
    assert run[item.id]["pass"] is False
    assert run[item.id]["checks"]["error"] == {
        "pass": False,
        "reason": "ConnectionError: model endpoint unavailable",
    }
    assert result_path.encoding == "utf-8"
    assert "model endpoint unavailable" in result_path.text


async def run_twice(runner, item):
    return await runner.answer(item, "unit"), await runner.answer(item, "unit")


def test_scenario_checks_validate_status_tools_text_counts_and_thread():
    item = scenario_item()
    output_turns = [
        {
            "answer": "reply to Should I spray?",
            "status": "needs_clarification",
            "thread_id": "one-thread",
            "tools": [],
            "guardrails": [],
            "clarification_count": 1,
        },
        {
            "answer": "The field is set.",
            "status": "answered",
            "thread_id": "one-thread",
            "tools": ["list_fields"],
            "guardrails": [],
            "clarification_count": 2,
        },
    ]

    checks = deterministic_scenario_checks(item, output_turns)

    assert all(passed for passed, _ in checks.values())
    output_turns[1]["thread_id"] = "other-thread"
    assert deterministic_scenario_checks(item, output_turns)["turn_2_thread"][0] is False


def test_legacy_single_turn_check_remains_unchanged():
    item = Item(id="legacy", input="question", rubric="rubric", trajectory=["a", "b"])
    assert deterministic_checks(item, "answer", ["a", "b"])["trajectory"][0]


def test_golden_dataset_keeps_original_items_and_has_case5_scenarios():
    items = load_items("full")
    case5_items = [item for item in items if "case5" in item.tags]

    assert len(items) >= 27
    assert len({item.id for item in items}) == len(items)
    assert len(case5_items) >= 10
    assert all({"smoke", "case5"} <= set(item.tags) and len(item.turns) >= 2 for item in case5_items)
    assert "safety" in next(item for item in case5_items if item.id == "case5-security-during-clarification").tags
    assert all(item.turns[0].input == item.input for item in case5_items)
