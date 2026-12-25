from pathlib import Path

import pytest

from logic_agent_router import prompts
from logic_agent_router.router import Outcome, Router
from logic_agent_router.schemas import AnalysisRequest, AnalysisResponse

DEFINITION = Path(__file__).parent / "fixtures" / "definition_stub.md"
TASK = "Choose a retry policy for the nightly job."
CLEAN_REPORT = "**Verdict:** PASS\n**go_signal:** TRUE\n**Summary:** Clean.\n"
FAIL = (
    "**Verdict:** FAIL\n**go_signal:** FALSE\n**Summary:** One error.\n\n"
    '## DETECTED ERRORS\n### Point 1\n- **Quote:** `"always"`\n'
)


def message(proof: str, result: str = "Awaiting review.") -> str:
    return f"PROOF: {proof}\nACTION: Propose.\nRESULT: {result}\n"


DRAFT = message("draft one")
OBJECTION = message("audit one", "Add a retry limit.")
APPROVE_1 = message("limit is present", "APPROVE v1")
CONFIRM_1 = message("same text", "CONFIRM v1")


class ScriptedClient:
    """Offline client that replays prepared answers and records every request."""

    def __init__(self, *answers: str) -> None:
        self._answers = list(answers)
        self.inputs: list[str] = []

    def analyze(self, request: AnalysisRequest) -> AnalysisResponse:
        self.inputs.append(request.input_text)
        return AnalysisResponse(
            task_id=request.task_id,
            decision="needs_review",
            confidence=0.0,
            rationale=self._answers.pop(0),
        )

    @property
    def unused(self) -> int:
        return len(self._answers)


def negotiate(
    designer: ScriptedClient,
    logic: ScriptedClient,
    audit: ScriptedClient,
) -> Outcome:
    router = Router(designer, logic, audit, definition_path=DEFINITION)
    outcome = router.run("job-1", TASK)
    assert (designer.unused, logic.unused, audit.unused) == (0, 0, 0)
    return outcome


def test_pass_delivers_every_message_unchanged() -> None:
    designer = ScriptedClient(DRAFT, CONFIRM_1)
    logic = ScriptedClient(CLEAN_REPORT, CLEAN_REPORT)
    audit = ScriptedClient(APPROVE_1)

    outcome = negotiate(designer, logic, audit)

    assert DRAFT in audit.inputs[0]
    assert APPROVE_1 in designer.inputs[1]
    assert [(s.sender, s.message, s.delivered) for s in outcome.submissions] == [
        ("designer", DRAFT, True),
        ("audit", APPROVE_1, True),
        ("designer", CONFIRM_1, True),
    ]


def test_fail_returns_the_report_to_the_designer_only() -> None:
    rejected = message("it always works")
    designer = ScriptedClient(rejected, DRAFT, CONFIRM_1)
    logic = ScriptedClient(FAIL, CLEAN_REPORT, CLEAN_REPORT)
    audit = ScriptedClient(APPROVE_1)

    outcome = negotiate(designer, logic, audit)

    assert FAIL in designer.inputs[1]
    assert rejected in designer.inputs[1]
    assert DRAFT in audit.inputs[0]
    assert not any(rejected in text or FAIL in text for text in audit.inputs)
    assert outcome.submissions[0].delivered is False


def test_fail_returns_the_report_to_the_audit_agent() -> None:
    rejected = message("it always works", "Looks fine.")
    designer = ScriptedClient(DRAFT, CONFIRM_1)
    logic = ScriptedClient(CLEAN_REPORT, FAIL, CLEAN_REPORT)
    audit = ScriptedClient(rejected, APPROVE_1)

    negotiate(designer, logic, audit)

    assert FAIL in audit.inputs[1]
    assert rejected in audit.inputs[1]
    assert not any(rejected in text or FAIL in text for text in designer.inputs)


def test_k_grows_on_each_fail_and_restarts_for_a_new_message() -> None:
    designer = ScriptedClient(message("a"), message("b"), DRAFT, CONFIRM_1)
    logic = ScriptedClient(FAIL, FAIL, CLEAN_REPORT, FAIL, CLEAN_REPORT)
    audit = ScriptedClient(message("c", "Looks fine."), APPROVE_1)

    outcome = negotiate(designer, logic, audit)

    assert [(s.sender, s.k) for s in outcome.submissions] == [
        ("designer", 1),
        ("designer", 2),
        ("designer", 3),
        ("audit", 1),
        ("audit", 2),
        ("designer", 1),
    ]
    gated = [s for s in outcome.submissions if s.report]
    for submission, text in zip(gated, logic.inputs, strict=True):
        assert f"\n\nk = {submission.k}\n\n" in text
    assert "k = 3" in designer.inputs[2]


def test_a_new_version_after_an_objection_starts_at_k_1() -> None:
    second = message("draft two")
    designer = ScriptedClient(DRAFT, second, message("same text", "CONFIRM v2"))
    logic = ScriptedClient(CLEAN_REPORT, CLEAN_REPORT, CLEAN_REPORT, CLEAN_REPORT)
    audit = ScriptedClient(OBJECTION, message("limit added", "APPROVE v2"))

    outcome = negotiate(designer, logic, audit)

    assert [s.k for s in outcome.submissions] == [1, 1, 1, 1, 1]
    assert "PREVIOUS STATEMENT" not in logic.inputs[2]
    assert OBJECTION in designer.inputs[1]
    assert second in audit.inputs[1]


def test_an_audit_finding_after_a_correction_is_answered_at_k_1() -> None:
    second = message("limit added")
    designer = ScriptedClient(
        message("always works"), DRAFT, second, message("same text", "CONFIRM v2")
    )
    logic = ScriptedClient(FAIL, CLEAN_REPORT, CLEAN_REPORT, CLEAN_REPORT, CLEAN_REPORT)
    audit = ScriptedClient(OBJECTION, message("fine now", "APPROVE v2"))

    outcome = negotiate(designer, logic, audit)

    assert [(s.sender, s.k) for s in outcome.submissions] == [
        ("designer", 1),
        ("designer", 2),
        ("audit", 1),
        ("designer", 1),
        ("audit", 1),
        ("designer", 1),
    ]
    assert second in logic.inputs[3]
    assert "PREVIOUS STATEMENT" not in logic.inputs[3]


def test_a_rewrite_sent_in_reply_to_a_fail_is_still_a_re_send() -> None:
    rewrite = message("a different claim")
    designer = ScriptedClient(message("always works"), rewrite, CONFIRM_1)
    logic = ScriptedClient(FAIL, CLEAN_REPORT, CLEAN_REPORT)
    audit = ScriptedClient(APPROVE_1)

    outcome = negotiate(designer, logic, audit)

    assert [s.k for s in outcome.submissions][:2] == [1, 2]
    assert message("always works") in logic.inputs[1]
    assert rewrite in logic.inputs[1]


def test_k_has_no_limit_and_ends_only_when_the_logic_agent_passes() -> None:
    drafts = [message(f"draft {n}") for n in range(1, 9)]
    designer = ScriptedClient(*drafts, CONFIRM_1)
    logic = ScriptedClient(*[FAIL] * 7, CLEAN_REPORT, CLEAN_REPORT)
    audit = ScriptedClient(APPROVE_1)

    outcome = negotiate(designer, logic, audit)

    assert [s.k for s in outcome.submissions] == [1, 2, 3, 4, 5, 6, 7, 8, 1, 1]
    assert outcome.status == "agreed"
    assert outcome.agreed_proposal == drafts[-1]


def test_logic_agent_gets_the_unchanged_definition_and_only_its_context() -> None:
    corrected = message("sometimes works")
    designer = ScriptedClient(message("always works"), corrected, CONFIRM_1)
    logic = ScriptedClient(FAIL, CLEAN_REPORT, CLEAN_REPORT)
    audit = ScriptedClient(APPROVE_1)

    negotiate(designer, logic, audit)

    definition = DEFINITION.read_text(encoding="utf-8")
    assert all(text.startswith(definition) for text in logic.inputs)
    assert not any(TASK in text for text in logic.inputs)
    assert "PREVIOUS STATEMENT" not in logic.inputs[0]
    assert message("always works") in logic.inputs[1]
    assert FAIL in logic.inputs[1]
    assert corrected in logic.inputs[1]
    assert corrected not in logic.inputs[2]


def test_correction_call_carries_only_the_message_and_the_report() -> None:
    designer = ScriptedClient(message("always works"), DRAFT, CONFIRM_1)
    logic = ScriptedClient(FAIL, CLEAN_REPORT, CLEAN_REPORT)
    audit = ScriptedClient(APPROVE_1)

    negotiate(designer, logic, audit)

    assert TASK in designer.inputs[0]
    assert TASK not in designer.inputs[1]
    assert DEFINITION.read_text(encoding="utf-8") not in designer.inputs[1]


def test_the_router_gives_the_two_agents_no_identity() -> None:
    designer = ScriptedClient(message("always works"), DRAFT, CONFIRM_1)
    logic = ScriptedClient(FAIL, CLEAN_REPORT, CLEAN_REPORT)
    audit = ScriptedClient(APPROVE_1)

    negotiate(designer, logic, audit)

    for text in designer.inputs + audit.inputs:
        assert "You are" not in text
        assert "YOUR BRIEF" not in text


def test_each_run_can_cast_the_two_agents_differently() -> None:
    designer = ScriptedClient(message("always works"), DRAFT, CONFIRM_1, DRAFT, CONFIRM_1)
    logic = ScriptedClient(FAIL, CLEAN_REPORT, CLEAN_REPORT, CLEAN_REPORT, CLEAN_REPORT)
    audit = ScriptedClient(APPROVE_1, APPROVE_1)
    router = Router(designer, logic, audit, definition_path=DEFINITION)

    router.run("job-1", TASK, designer_brief="A tax adviser.", audit_brief="A court clerk.")
    router.run("job-2", TASK, designer_brief="A site engineer.")

    assert all("A tax adviser." in text for text in designer.inputs[:3])
    assert all("A site engineer." in text for text in designer.inputs[3:])
    assert "A court clerk." in audit.inputs[0]
    assert "YOUR BRIEF" not in audit.inputs[1]
    assert not any("tax adviser" in text or "court clerk" in text for text in logic.inputs)
    assert not any("court clerk" in text for text in designer.inputs)
    assert not any("tax adviser" in text for text in audit.inputs)


def test_agreement_needs_approval_and_confirmation_of_the_same_version() -> None:
    designer = ScriptedClient(DRAFT, CONFIRM_1)
    logic = ScriptedClient(CLEAN_REPORT, CLEAN_REPORT)
    audit = ScriptedClient(APPROVE_1)

    outcome = negotiate(designer, logic, audit)

    assert outcome.status == "agreed"
    assert outcome.version == 1
    assert outcome.agreed_proposal == DRAFT


def test_an_approval_skips_the_gate_and_carries_nothing_else() -> None:
    designer = ScriptedClient(DRAFT, CONFIRM_1)
    logic = ScriptedClient(CLEAN_REPORT, CLEAN_REPORT)
    audit = ScriptedClient(APPROVE_1)

    outcome = negotiate(designer, logic, audit)

    assert len(logic.inputs) == 2
    assert not any(APPROVE_1 in text for text in logic.inputs)
    assert [s.report for s in outcome.submissions if s.sender == "audit"] == [""]
    assert APPROVE_1 in designer.inputs[1]
    assert TASK not in designer.inputs[1]
    assert DRAFT not in designer.inputs[1]


def test_confirmation_that_fails_the_gate_does_not_count() -> None:
    designer = ScriptedClient(DRAFT, CONFIRM_1, CONFIRM_1)
    logic = ScriptedClient(CLEAN_REPORT, FAIL, CLEAN_REPORT)
    audit = ScriptedClient(APPROVE_1)

    outcome = negotiate(designer, logic, audit)

    assert [s.delivered for s in outcome.submissions] == [True, True, False, True]
    assert [s.k for s in outcome.submissions] == [1, 1, 1, 2]
    assert outcome.status == "agreed"


@pytest.mark.parametrize("result", ["CONFIRM v2", "CONFIRM v1 with one change", "APPROVE v1"])
def test_anything_but_confirming_that_version_is_not_agreement(result: str) -> None:
    reply = message("reply", result)
    designer = ScriptedClient(DRAFT, reply, message("same text", "CONFIRM v2"))
    logic = ScriptedClient(CLEAN_REPORT, CLEAN_REPORT, CLEAN_REPORT)
    audit = ScriptedClient(APPROVE_1, message("fine", "APPROVE v2"))

    outcome = negotiate(designer, logic, audit)

    assert outcome.version == 2
    assert outcome.agreed_proposal == reply


def test_revising_instead_of_confirming_voids_the_approval() -> None:
    second = message("draft two")
    designer = ScriptedClient(DRAFT, second, message("same text", "CONFIRM v2"))
    logic = ScriptedClient(CLEAN_REPORT, CLEAN_REPORT, CLEAN_REPORT)
    audit = ScriptedClient(APPROVE_1, message("still fine", "APPROVE v2"))

    outcome = negotiate(designer, logic, audit)

    assert outcome.status == "agreed"
    assert outcome.version == 2
    assert outcome.agreed_proposal == second


def test_approval_of_another_version_is_not_approval() -> None:
    second = message("draft two")
    designer = ScriptedClient(DRAFT, second, message("same text", "CONFIRM v2"))
    logic = ScriptedClient(CLEAN_REPORT, CLEAN_REPORT, CLEAN_REPORT, CLEAN_REPORT)
    audit = ScriptedClient(message("old text", "APPROVE v7"), message("fine", "APPROVE v2"))

    outcome = negotiate(designer, logic, audit)

    assert outcome.version == 2
    assert outcome.agreed_proposal == second


def test_the_message_structure_says_what_each_section_carries() -> None:
    assert prompts.MESSAGE_FORMAT == (
        "Answer with one message in exactly this structure, with nothing before it:\n"
        "PROOF: <the evidence that the actions below bring the result below>\n"
        "ACTION: <the actions that will be taken>\n"
        "RESULT: <the effect expected from those actions>"
    )
    assert prompts.malformed_message() == (
        "Your answer was not passed on, because it does not have the required structure. "
        "Send it again.\n\n" + prompts.MESSAGE_FORMAT
    )


def test_a_malformed_message_never_reaches_the_gate() -> None:
    designer = ScriptedClient("Just prose.", DRAFT, CONFIRM_1)
    logic = ScriptedClient(CLEAN_REPORT, CLEAN_REPORT)
    audit = ScriptedClient(APPROVE_1)

    outcome = negotiate(designer, logic, audit)

    assert designer.inputs[1] == prompts.malformed_message()
    assert len(logic.inputs) == 2
    assert "\n\nk = 1\n\n" in logic.inputs[0]
    assert not any("Just prose." in text for text in logic.inputs + audit.inputs)
    assert [(s.sender, s.k) for s in outcome.submissions] == [
        ("designer", 1),
        ("audit", 1),
        ("designer", 1),
    ]


def test_a_malformed_reply_to_a_fail_does_not_raise_k() -> None:
    rejected = message("it always works")
    designer = ScriptedClient(rejected, "Again prose.", DRAFT, CONFIRM_1)
    logic = ScriptedClient(FAIL, CLEAN_REPORT, CLEAN_REPORT)
    audit = ScriptedClient(APPROVE_1)

    outcome = negotiate(designer, logic, audit)

    assert "k = 2" in designer.inputs[1]
    assert designer.inputs[2] == prompts.malformed_message()
    assert "\n\nk = 2\n\n" in logic.inputs[1]
    assert rejected in logic.inputs[1]
    assert DRAFT in logic.inputs[1]
    assert [s.k for s in outcome.submissions] == [1, 2, 1, 1]


def test_a_malformed_audit_answer_returns_to_the_audit_agent_only() -> None:
    designer = ScriptedClient(DRAFT, CONFIRM_1)
    logic = ScriptedClient(CLEAN_REPORT, CLEAN_REPORT)
    audit = ScriptedClient("Looks fine to me.", APPROVE_1)

    negotiate(designer, logic, audit)

    assert audit.inputs[1] == prompts.malformed_message()
    assert not any("Looks fine to me." in text for text in designer.inputs + logic.inputs)


def test_returns_of_malformed_answers_have_no_limit_and_are_not_attempts() -> None:
    designer = ScriptedClient(*["Just prose."] * 6, "No", DRAFT, CONFIRM_1)
    logic = ScriptedClient(CLEAN_REPORT, CLEAN_REPORT)
    audit = ScriptedClient(APPROVE_1)

    outcome = negotiate(designer, logic, audit)

    assert designer.inputs[1:8] == [prompts.malformed_message()] * 7
    assert [s.k for s in outcome.submissions] == [1, 1, 1]
    assert outcome.agreed_proposal == DRAFT


def test_a_return_carries_the_brief_of_that_agent() -> None:
    designer = ScriptedClient("Just prose.", DRAFT, CONFIRM_1)
    router = Router(
        designer,
        ScriptedClient(CLEAN_REPORT, CLEAN_REPORT),
        ScriptedClient(APPROVE_1),
        definition_path=DEFINITION,
    )

    router.run("job-1", TASK, designer_brief="A tax adviser.")

    assert designer.inputs[1] == prompts.briefed("A tax adviser.", prompts.malformed_message())


@pytest.mark.parametrize(
    "unreadable",
    ["Looks good.", "**Verdict:** PASS\n**go_signal:** FALSE\n", "**Verdict:** PASS\n"],
)
def test_an_unreadable_verdict_delivers_nothing(unreadable: str) -> None:
    designer = ScriptedClient(DRAFT, CONFIRM_1)
    logic = ScriptedClient(unreadable, CLEAN_REPORT, CLEAN_REPORT)
    audit = ScriptedClient(APPROVE_1)

    outcome = negotiate(designer, logic, audit)

    assert logic.inputs[1] == prompts.malformed_report()
    assert len(audit.inputs) == 1
    assert [(s.sender, s.k, s.report) for s in outcome.submissions] == [
        ("designer", 1, CLEAN_REPORT),
        ("audit", 1, ""),
        ("designer", 1, CLEAN_REPORT),
    ]
