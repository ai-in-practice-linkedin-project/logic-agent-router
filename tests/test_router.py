"""Tests of the rules the router guards while it carries messages between three agents.

The Designer proposes, the Logic Agent judges the logic of every message and the Audit Agent
approves or answers. Here the three agents are scripted: each gives prepared answers in order and
keeps every text the router gave it. No model and no network is used.

Words used below. A report is the text in which the Logic Agent gives its judgement; it carries a
verdict, PASS or FAIL, and a go signal, TRUE or FALSE. The attempt number, written k, says how often
the same message has been sent. A version is one proposal of the Designer; each new proposal is the
next version. A brief is an optional text of a run that tells the Designer or the Audit Agent who
it is in that run.

Every test describes itself in four parts. Proof says where the demand comes from. Logic says what
the test does and why that checks the rule. Justification says what could break unnoticed without
the test. Expected result says what must come out.
"""

from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path

from logic_agent_router import prompts
from logic_agent_router.router import Outcome, Router
from logic_agent_router.schemas import AnalysisRequest, AnalysisResponse

DEFINITION_FILE = Path(__file__).parent / "fixtures" / "definition_stub.md"
DEFINITION = DEFINITION_FILE.read_text(encoding="utf-8")
TASK = "Choose a retry policy for the nightly job."

REQUIRED_STRUCTURE = (
    "Answer with one message in exactly this structure, with nothing before it:\n"
    "PROOF: <the evidence that the actions below bring the result below>\n"
    "ACTION: <the actions that will be taken>\n"
    "RESULT: <the effect expected from those actions>"
)


def report(verdict: str, go_signal: str, findings: str = "No errors detected.") -> str:
    """A Logic Agent report in the layout its definition prescribes."""
    return (
        f"**Verdict:** {verdict}  \n**go_signal:** {go_signal}  \n"
        f"**Summary:** One sentence about the statement.\n\n## DETECTED ERRORS\n{findings}\n"
    )


REPORT_CLEAN = report("PASS", "TRUE")
REPORT_FAILED = report(
    "FAIL",
    "FALSE",
    '### Point 1\n- **Quote:** `"always"`\n- **Category:** `UNGROUNDED_CLAIM`\n'
    "- **Cause:** Nothing in the statement supports the word.\n"
    "- **Correction:** Remove the word or name its ground.",
)


def message(proof: str, result: str, action: str = "Retry the job once after ten minutes.") -> str:
    """One agent answer in the three required sections."""
    return f"PROOF: {proof}\nACTION: {action}\nRESULT: {result}\n"


def proposal(proof: str) -> str:
    return message(proof, "The nightly job ends without a manual restart.")


def approval(version: int) -> str:
    return message(
        "The proposal names its limit of retries.",
        f"APPROVE v{version}",
        action="Approve the proposal as it stands.",
    )


def confirmation(version: int) -> str:
    return message(
        "The approved text is the text that was proposed.",
        f"CONFIRM v{version}",
        action="Confirm the approved proposal.",
    )


DRAFT = proposal("The log shows that one retry repaired both failures in March.")
SECOND = proposal("The log shows that one retry repaired both failures, so the limit is one retry.")
OBJECTION = message(
    "The proposal names no upper limit of retries.",
    "Add an upper limit of retries.",
    action="Return the proposal to its author.",
)


class ScriptedAgent:
    """Stands in for one agent: gives prepared answers in order and keeps every text it got."""

    def __init__(self, position: str, answers: Sequence[str], order: list[str]) -> None:
        self._position = position
        self._answers = list(answers)
        self._order = order
        self.received: list[str] = []

    def analyze(self, request: AnalysisRequest) -> AnalysisResponse:
        assert self._answers, f"the router asked the {self._position} more often than scripted"
        self._order.append(self._position)
        self.received.append(request.input_text)
        return AnalysisResponse(
            task_id=request.task_id,
            decision="needs_review",
            confidence=0.0,
            rationale=self._answers.pop(0),
        )

    @property
    def unused(self) -> int:
        return len(self._answers)


@dataclass(frozen=True)
class Run:
    """What one finished run left behind."""

    outcome: Outcome
    designer: list[str]  # every text the Designer got, in order
    logic: list[str]  # every text the Logic Agent got, in order
    audit: list[str]  # every text the Audit Agent got, in order
    order: list[str]  # the positions in the order in which the router asked them


def negotiate(
    *,
    designer: Sequence[str],
    logic: Sequence[str],
    audit: Sequence[str],
    designer_brief: str = "",
    audit_brief: str = "",
    definition_file: Path = DEFINITION_FILE,
) -> Run:
    """Run the router with scripted answers until agreement; every answer must be used up."""
    order: list[str] = []
    agents = {
        "designer": ScriptedAgent("designer", designer, order),
        "logic": ScriptedAgent("logic", logic, order),
        "audit": ScriptedAgent("audit", audit, order),
    }
    router = Router(
        agents["designer"], agents["logic"], agents["audit"], definition_path=definition_file
    )
    outcome = router.run("run-1", TASK, designer_brief=designer_brief, audit_brief=audit_brief)
    unused = {position: agent.unused for position, agent in agents.items()}
    assert unused == {"designer": 0, "logic": 0, "audit": 0}, "the run ended before the script did"
    return Run(
        outcome=outcome,
        designer=agents["designer"].received,
        logic=agents["logic"].received,
        audit=agents["audit"].received,
        order=order,
    )


def found_in(text: str, **materials: str) -> set[str]:
    """The names of those materials whose whole text stands in `text`."""
    return {name for name, material in materials.items() if material in text}


def attempts_told(logic_texts: Sequence[str], definition: str = DEFINITION) -> list[str]:
    """The line that follows the definition in each text the Logic Agent got."""
    return [text.removeprefix(definition).strip().split("\n", 1)[0] for text in logic_texts]


# --- 1. Gate ---------------------------------------------------------------------------------


def test_gate_delivers_a_message_only_after_the_logic_agent_lets_it_through() -> None:
    """Proof: The owner's rule says that a message reaches its recipient only after the Logic
    Agent has judged it and let it through with a positive verdict and a go signal of TRUE. The
    code that carries this rule is the function `Router._send` in
    `src/logic_agent_router/router.py`: it asks the Logic Agent about every message and returns
    the message to the run only when the go signal of the report is true.

    Logic: The Designer sends one proposal and the Logic Agent answers with a clean report. The
    test reads the order in which the router asked the three agents and the text the Audit Agent
    got. If the Audit Agent were asked before the Logic Agent, or got a changed text, the gate
    would not stand between the two.

    Justification: Without this test the router could hand a proposal to the Audit Agent without
    waiting for the Logic Agent, or hand on a shortened text, and no other check would show it.

    Expected result: The first three questions go to the Designer, the Logic Agent and the Audit
    Agent, in this order. The Logic Agent and the Audit Agent both get the proposal letter for
    letter, and the run records the proposal as delivered together with the clean report.
    """
    run = negotiate(
        designer=[DRAFT, confirmation(1)], logic=[REPORT_CLEAN, REPORT_CLEAN], audit=[approval(1)]
    )

    assert run.order[:3] == ["designer", "logic", "audit"]
    assert DRAFT in run.logic[0]
    assert DRAFT in run.audit[0]
    first = run.outcome.submissions[0]
    assert (first.sender, first.message, first.report, first.delivered) == (
        "designer",
        DRAFT,
        REPORT_CLEAN,
        True,
    )


def test_gate_returns_a_failed_message_to_its_author_and_the_recipient_sees_nothing() -> None:
    """Proof: The owner's rule says that after a negative verdict of the Logic Agent the message
    goes back to its author together with the report, and the recipient sees nothing. The code
    that carries this rule is the function `Router._send` in `src/logic_agent_router/router.py`:
    after a report whose go signal is false it builds the text for the author with
    `prompts.correction` and asks the author again instead of returning the message.

    Logic: The first proposal of the Designer gets a negative report, the second one a clean
    report. The test reads who was asked in which order, what the Designer got after the negative
    report and everything the Audit Agent ever got. The rule holds only if the failed proposal and
    the report on it appear in the Designer's next text and in no text of the Audit Agent.

    Justification: Without this test a message that the Logic Agent rejected could still reach the
    Audit Agent, or the author could be asked again without learning what was wrong, and the run
    would look normal.

    Expected result: After the negative report the router asks the Designer again, not the Audit
    Agent. The Designer's second text holds the failed proposal and the negative report. The Audit
    Agent is asked once, gets only the proposal that passed, and the run records the first
    proposal as not delivered and the second as delivered.
    """
    rejected = proposal("One retry always repairs the job.")

    run = negotiate(
        designer=[rejected, DRAFT, confirmation(1)],
        logic=[REPORT_FAILED, REPORT_CLEAN, REPORT_CLEAN],
        audit=[approval(1)],
    )

    assert run.order[:5] == ["designer", "logic", "designer", "logic", "audit"]
    assert rejected in run.designer[1]
    assert REPORT_FAILED in run.designer[1]
    assert len(run.audit) == 1
    assert found_in(run.audit[0], rejected=rejected, failed=REPORT_FAILED, passed=DRAFT) == {
        "passed"
    }
    assert [(s.message, s.delivered) for s in run.outcome.submissions[:2]] == [
        (rejected, False),
        (DRAFT, True),
    ]


def test_gate_also_stands_between_the_audit_agent_and_the_designer() -> None:
    """Proof: The owner's rule speaks of every message, so it also covers an answer that the Audit
    Agent sends to the Designer. The code that carries it is the same function `Router._send` in
    `src/logic_agent_router/router.py`, which `Router.run` calls for the Audit Agent with the
    sender name "audit".

    Logic: The Audit Agent first sends an answer that gets a negative report and then an objection
    that gets a clean report. The test reads the order of the questions and every text the
    Designer got. The gate works in this direction too only if the Designer is not asked between
    the two answers and never gets the failed answer or the report on it.

    Justification: The first two tests of the gate watch only messages of the Designer. Without
    this test the gate could be switched off for the Audit Agent and every other check of the gate
    would still succeed.

    Expected result: After the negative report the router asks the Audit Agent again and gives it
    its failed answer and the report. The Designer is asked only after the clean report, gets the
    objection that passed, and no text of the Designer holds the failed answer or the negative
    report.
    """
    rejected = message(
        "Such a policy is surely wrong.",
        "Write the whole proposal again.",
        action="Return the proposal to its author.",
    )

    run = negotiate(
        designer=[DRAFT, SECOND, confirmation(2)],
        logic=[REPORT_CLEAN, REPORT_FAILED, REPORT_CLEAN, REPORT_CLEAN, REPORT_CLEAN],
        audit=[rejected, OBJECTION, approval(2)],
    )

    assert run.order[2:7] == ["audit", "logic", "audit", "logic", "designer"]
    assert rejected in run.audit[1]
    assert REPORT_FAILED in run.audit[1]
    assert OBJECTION in run.designer[1]
    for text in run.designer:
        assert found_in(text, rejected=rejected, failed=REPORT_FAILED) == set()


# --- 2. Attempt number k ---------------------------------------------------------------------


def test_attempt_number_is_one_for_every_new_message() -> None:
    """Proof: The owner's rule says that the attempt number k is 1 for every new message and that
    nothing but a negative verdict of the Logic Agent raises it. The code that carries it is the
    function `Router._send` in `src/logic_agent_router/router.py`: it starts its count at 1 each
    time it is called for a new message, and `prompts.gate` in
    `src/logic_agent_router/prompts.py` writes the number into the text for the Logic Agent.

    Logic: The run has no negative verdict at all, but it has five different messages and two
    versions of the proposal: a proposal, an objection, a second proposal, an approval and a
    confirmation. The test reads the attempt number the router recorded for each message and the
    attempt line it gave the Logic Agent each time. If a new version, a new sender or the number
    of earlier messages raised k, one of these numbers would not be 1.

    Justification: Without this test the count could run on from message to message or rise with
    every version, and the Logic Agent would apply its stricter rule for repeated attempts to
    messages it sees for the first time.

    Expected result: All five messages are recorded with the attempt number 1, and each of the
    four texts for the Logic Agent states "k = 1" directly after the definition.
    """
    run = negotiate(
        designer=[DRAFT, SECOND, confirmation(2)],
        logic=[REPORT_CLEAN, REPORT_CLEAN, REPORT_CLEAN, REPORT_CLEAN],
        audit=[OBJECTION, approval(2)],
    )

    assert [(s.sender, s.k) for s in run.outcome.submissions] == [
        ("designer", 1),
        ("audit", 1),
        ("designer", 1),
        ("audit", 1),
        ("designer", 1),
    ]
    assert attempts_told(run.logic) == ["k = 1", "k = 1", "k = 1", "k = 1"]


def test_attempt_number_grows_by_one_with_each_fail_and_starts_again_for_the_next_message() -> None:
    """Proof: The owner's rule says that k grows by one only when the same message is sent again
    after a negative verdict of the Logic Agent, and that every new message starts at 1 again. The
    code that carries it is the counting loop of `Router._send` in
    `src/logic_agent_router/router.py`, together with `prompts.gate` and `prompts.correction` in
    `src/logic_agent_router/prompts.py`, which write the number into the texts for the Logic Agent
    and for the author.

    Logic: The Designer's first message gets two negative reports in a row and then a clean one.
    The Audit Agent's answer then gets one negative report and then a clean one. After that the
    Designer sends a new proposal. The test reads the recorded attempt numbers, the attempt line
    in every text for the Logic Agent and the number named to the author in every returned
    message. The rule holds only if the number rises by exactly one per negative report and falls
    back to 1 for the Audit Agent's new message and for the Designer's new proposal.

    Justification: Without this test k could rise by two, stay at 1 after a negative verdict, or
    keep its raised value for the next message, and the Logic Agent would judge with the wrong
    rule while every delivery still looked right.

    Expected result: The recorded numbers are 1, 2, 3 for the Designer's first message, 1, 2 for
    the Audit Agent's answer and 1 for each of the three messages that follow. The Logic Agent is
    told the same numbers, and each returned message names the next number to its author.
    """
    rejected = message(
        "Such a policy is surely wrong.",
        "Write the whole proposal again.",
        action="Return the proposal to its author.",
    )

    run = negotiate(
        designer=[
            proposal("One retry always repairs the job."),
            proposal("One retry nearly always repairs the job."),
            DRAFT,
            SECOND,
            confirmation(2),
        ],
        logic=[
            REPORT_FAILED,
            REPORT_FAILED,
            REPORT_CLEAN,
            REPORT_FAILED,
            REPORT_CLEAN,
            REPORT_CLEAN,
            REPORT_CLEAN,
        ],
        audit=[rejected, OBJECTION, approval(2)],
    )

    assert [(s.sender, s.k) for s in run.outcome.submissions] == [
        ("designer", 1),
        ("designer", 2),
        ("designer", 3),
        ("audit", 1),
        ("audit", 2),
        ("designer", 1),
        ("audit", 1),
        ("designer", 1),
    ]
    assert attempts_told(run.logic) == [
        "k = 1",
        "k = 2",
        "k = 3",
        "k = 1",
        "k = 2",
        "k = 1",
        "k = 1",
    ]
    assert "k = 2" in run.designer[1]
    assert "k = 3" in run.designer[2]
    assert "k = 2" in run.audit[1]


def test_attempt_number_has_no_upper_limit() -> None:
    """Proof: The owner's rule says that there is no limit of attempts. The code that carries it
    is the loop in `Router._send` in `src/logic_agent_router/router.py`, which counts upwards
    without an end and leaves only when the Logic Agent lets the message through.

    Logic: The Designer's first message gets forty negative reports in a row and a clean report
    for the forty-first attempt. Forty is far above any small limit somebody might build in. The
    test reads the recorded attempt numbers and how the run ended. If the router gave up, ended
    the run or let the message through after some number of attempts, the numbers would stop
    early or the script of answers would not be used up.

    Justification: Without this test somebody could add a limit of attempts, for example to save
    effort, and a message that the Logic Agent still rejects would be delivered or the run would
    stop, against the owner's decision.

    Expected result: The attempts of the first message are numbered 1 to 41 without a gap, only
    the forty-first is recorded as delivered, and the run ends in agreement on the proposal of the
    forty-first attempt.
    """
    drafts = [proposal(f"Reason number {number} for one retry.") for number in range(1, 42)]

    run = negotiate(
        designer=[*drafts, confirmation(1)],
        logic=[*[REPORT_FAILED] * 40, REPORT_CLEAN, REPORT_CLEAN],
        audit=[approval(1)],
    )

    first_message = run.outcome.submissions[:41]
    assert [s.k for s in first_message] == list(range(1, 42))
    assert [s.delivered for s in first_message] == [False] * 40 + [True]
    assert attempts_told(run.logic[:41]) == [f"k = {number}" for number in range(1, 42)]
    assert run.outcome.status == "agreed"
    assert run.outcome.agreed_proposal == drafts[-1]


def test_attempt_number_stays_one_through_any_number_of_versions() -> None:
    """Proof: The owner's rule says that there is no limit of versions and that a new version is
    a new message, so its attempt number is 1. The code that carries it is the loop of
    `Router.run` in `src/logic_agent_router/router.py`, which raises the version number after
    every answer that is not an agreement and has no other way out than agreement.

    Logic: The Audit Agent objects thirty times in a row, so the Designer writes thirty-one
    proposals, and the Audit Agent approves the thirty-first. Thirty is far above any small limit
    somebody might build in. The test reads the version that was agreed, the agreed text and the
    attempt number of every message. If the router ended the run by itself after some number of
    versions, the outcome would name a lower version and the script would not be used up.

    Justification: The three first tests of the attempt number never go beyond two versions, so
    a limit of versions would pass them all. With such a limit the router would give out a
    proposal as agreed that the Audit Agent never approved.

    Expected result: The outcome says that version 31 is agreed and holds the thirty-first
    proposal. The Audit Agent was asked thirty-one times, and every one of the sixty-three
    messages of the run is recorded with the attempt number 1.
    """
    drafts = [proposal(f"Reason number {number} for one retry.") for number in range(1, 32)]

    run = negotiate(
        designer=[*drafts, confirmation(31)],
        logic=[REPORT_CLEAN] * 62,
        audit=[*[OBJECTION] * 30, approval(31)],
    )

    assert (run.outcome.status, run.outcome.version) == ("agreed", 31)
    assert run.outcome.agreed_proposal == drafts[-1]
    assert len(run.audit) == 31
    assert [s.k for s in run.outcome.submissions] == [1] * 63


# --- 3. Message structure --------------------------------------------------------------------


def test_structure_lets_a_message_with_the_three_sections_travel_unchanged() -> None:
    """Proof: The owner's rule says that a message has the sections PROOF, ACTION and RESULT. The
    code that carries it is the function `parse_message` in `src/logic_agent_router/protocol.py`,
    which `Router._message` in `src/logic_agent_router/router.py` applies to every answer of the
    Designer and of the Audit Agent.

    Logic: The Designer sends a proposal whose three sections each run over several lines, with
    a list and a blank line inside. The test reads how often the Designer was asked and what the
    Logic Agent, the Audit Agent and the final result hold. A correct message must be accepted at
    once and must travel letter for letter, because the Logic Agent judges the exact wording.

    Justification: Without this test the check of the structure could reject correct messages
    that are longer than one line, or the router could hand on a tidied copy instead of the
    original, and the agents would discuss a text that nobody wrote.

    Expected result: The Designer is asked twice in the whole run, once for the proposal and once
    for the confirmation, so the proposal was not returned. The Logic Agent and the Audit Agent
    get the proposal letter for letter, and the agreed proposal is the same text.
    """
    draft = (
        "PROOF:\n- The log shows two failures in March.\n- One retry repaired both.\n\n"
        "ACTION:\nRetry the job once.\nWait ten minutes before the retry.\n"
        "RESULT:\nThe nightly job ends without a manual restart.\n"
    )

    run = negotiate(
        designer=[draft, confirmation(1)], logic=[REPORT_CLEAN, REPORT_CLEAN], audit=[approval(1)]
    )

    assert len(run.designer) == 2
    assert draft in run.logic[0]
    assert draft in run.audit[0]
    assert run.outcome.agreed_proposal == draft


def test_structure_returns_an_answer_without_the_sections_to_its_author() -> None:
    """Proof: The owner's rule says that an answer without the structure PROOF, ACTION, RESULT
    goes back to the agent that wrote it, together with the required structure, and never reaches
    the Logic Agent or the recipient. The code that carries it is the function `Router._message`
    in `src/logic_agent_router/router.py`, which sends the text of `prompts.malformed_message`
    from `src/logic_agent_router/prompts.py` to the author whenever `parse_message` rejects the
    answer.

    Logic: The Designer first answers with one plain sentence and then with a correct proposal.
    The test reads the order of the questions, the text the Designer got in return and every text
    of the Logic Agent and of the Audit Agent. The rule holds only if the Designer is asked again
    at once, the returned text contains the required structure, and the plain sentence appears
    nowhere else.

    Justification: Without this test an answer without sections could be passed to the Logic
    Agent or to the Audit Agent, or the author could be asked again without being told which
    structure is required.

    Expected result: The first two questions go to the Designer and only the third to the Logic
    Agent. The text returned to the Designer is the fixed notice of the router and contains the
    required structure with its three sections. No text of the Logic Agent or of the Audit Agent
    holds the plain sentence.
    """
    prose = "I think that one retry is enough."

    run = negotiate(
        designer=[prose, DRAFT, confirmation(1)],
        logic=[REPORT_CLEAN, REPORT_CLEAN],
        audit=[approval(1)],
    )

    assert run.order[:3] == ["designer", "designer", "logic"]
    assert run.designer[1] == prompts.malformed_message()
    assert REQUIRED_STRUCTURE in run.designer[1]
    for text in run.logic + run.audit:
        assert prose not in text


def test_structure_returns_are_unlimited_and_do_not_count_as_attempts() -> None:
    """Proof: The owner's rule says that the return of an answer without the structure does not
    change the attempt number k and that such returns are unlimited. The code that carries it is
    the loop in `Router._message` in `src/logic_agent_router/router.py`, which asks the author
    again without an end and without touching the count kept by `Router._send`. The shortest
    possible answer is allowed in by the field `rationale` of `AnalysisResponse` in
    `src/logic_agent_router/schemas.py`.

    Logic: The Designer gives twenty-five answers without the structure, among them an answer of
    a single letter, and only then a correct proposal. Twenty-five is far above any small limit
    somebody might build in. The test reads what the Designer got each time, how often the Logic
    Agent was asked and which attempt number the proposal carries. If returns were limited the
    run would break off, and if they counted as attempts the number would not be 1.

    Justification: Without this test somebody could add a limit of returns, let a very short
    answer end the run with an error, or count each return as an attempt, and the Logic Agent
    would treat a first message as a repeated one.

    Expected result: The Designer gets the same fixed notice twenty-five times. The Logic Agent is
    asked only twice in the whole run and is told "k = 1" both times, the proposal is recorded
    with the attempt number 1, and the run ends in agreement on that proposal.
    """
    without_structure = [f"Remark number {number}." for number in range(1, 25)] + ["x"]

    run = negotiate(
        designer=[*without_structure, DRAFT, confirmation(1)],
        logic=[REPORT_CLEAN, REPORT_CLEAN],
        audit=[approval(1)],
    )

    assert run.designer[1:26] == [prompts.malformed_message()] * 25
    assert attempts_told(run.logic) == ["k = 1", "k = 1"]
    assert [s.k for s in run.outcome.submissions] == [1, 1, 1]
    assert run.outcome.agreed_proposal == DRAFT


def test_structure_returns_every_kind_of_broken_structure() -> None:
    """Proof: The owner's rule names the structure exactly: the sections PROOF, ACTION and RESULT.
    The text that the router gives every agent adds that nothing may stand before the message.
    The code that carries it is the function `parse_message` in
    `src/logic_agent_router/protocol.py`, which asks for the three sections once each, in this
    order, none of them empty, and with nothing before the first.

    Logic: The Designer gives six answers that each break the structure in a different way: the
    RESULT section is missing, the sections stand in another order, the RESULT section stands
    twice, the ACTION section is empty, a sentence stands before PROOF, and a second RESULT
    section stands in place of the ACTION section. Then it gives a correct proposal. The test
    reads what the Designer got after each answer and whether any of the six reached another
    agent.

    Justification: The three first tests of the structure use only answers with no section at
    all, so each single condition of the check could be removed and they would still succeed. An
    answer with a missing or empty section would then reach the Logic Agent as if it were a
    complete message.

    Expected result: After each of the six answers the Designer gets the fixed notice with the
    required structure. The Logic Agent is asked only twice in the whole run, and none of the six
    answers stands in any text of the Logic Agent or of the Audit Agent.
    """
    broken = {
        "the RESULT section is missing": "PROOF: One retry was enough.\nACTION: Retry once.\n",
        "the sections stand in another order": (
            "ACTION: Retry once.\nPROOF: One retry was enough.\nRESULT: No manual restart.\n"
        ),
        "the RESULT section stands twice": (
            "PROOF: One retry was enough.\nACTION: Retry once.\n"
            "RESULT: No manual restart.\nRESULT: No night call.\n"
        ),
        "the ACTION section is empty": (
            "PROOF: One retry was enough.\nACTION:\nRESULT: No manual restart.\n"
        ),
        "a sentence stands before PROOF": (
            "Here is my proposal.\n"
            "PROOF: One retry was enough.\nACTION: Retry once.\nRESULT: No manual restart.\n"
        ),
        "a second RESULT section stands in place of ACTION": (
            "PROOF: One retry was enough.\nRESULT: No manual restart.\nRESULT: No night call.\n"
        ),
    }

    run = negotiate(
        designer=[*broken.values(), DRAFT, confirmation(1)],
        logic=[REPORT_CLEAN, REPORT_CLEAN],
        audit=[approval(1)],
    )

    assert run.designer[1:7] == [prompts.malformed_message()] * 6
    assert len(run.logic) == 2
    for text in run.logic + run.audit:
        assert not any(answer in text for answer in broken.values())


def test_structure_returns_a_broken_answer_of_the_audit_agent_to_the_audit_agent() -> None:
    """Proof: The owner's rule says that an answer without the structure goes back to the agent
    that wrote it, whoever that is. The code that carries it is the function `Router._message`
    in `src/logic_agent_router/router.py`, which asks the same sender again and which
    `Router._send` uses for the Designer and for the Audit Agent alike.

    Logic: The Audit Agent first answers the proposal with one plain sentence and then with a
    correct approval. The test reads the order of the questions, the text the Audit Agent got in
    return and every text of the Designer and of the Logic Agent.

    Justification: The three first tests of the structure let only the Designer write a broken
    answer. If the return worked for the Designer alone, a loose remark of the Audit Agent would
    end the run with an error or be taken for an answer to the proposal, and those tests would
    not show it.

    Expected result: After the plain sentence the router asks the Audit Agent again and gives it
    the fixed notice with the required structure. Only then is the Designer asked. No text of
    the Designer or of the Logic Agent holds the plain sentence.
    """
    prose = "It looks fine to me."

    run = negotiate(
        designer=[DRAFT, confirmation(1)],
        logic=[REPORT_CLEAN, REPORT_CLEAN],
        audit=[prose, approval(1)],
    )

    assert run.order == ["designer", "logic", "audit", "audit", "designer", "logic"]
    assert run.audit[1] == prompts.malformed_message()
    assert REQUIRED_STRUCTURE in run.audit[1]
    for text in run.designer + run.logic:
        assert prose not in text


def test_structure_reads_a_section_name_inside_a_line_as_ordinary_text() -> None:
    """Proof: The owner's rule says that a message has the three sections. A section begins where
    its name starts a line, as the required structure shows. The code that carries it is the
    pattern `_SECTION_HEADER` in `src/logic_agent_router/protocol.py`, which finds a section name
    only at the start of a line.

    Logic: The Designer sends a correct proposal whose sentences mention the words "RESULT:" and
    "ACTION:" in the middle of a line, as an agent does when it writes about the other agent's
    answer. The test reads how often the Designer was asked and what the other agents got. If
    the router took those words for the start of sections, it would count five sections and
    return the proposal.

    Justification: No other test has a section name inside a sentence. Without this test a
    correct message that merely quotes a section name would be returned to its author again and
    again, and the author could not see what is wrong with it.

    Expected result: The Designer is asked twice in the whole run, for the proposal and for the
    confirmation. The Logic Agent and the Audit Agent get the proposal letter for letter and the
    agreed proposal is the same text.
    """
    draft = message(
        "The reviewer wrote that RESULT: APPROVE v1 would follow once a limit is named.",
        "The nightly job ends without a manual restart, and no ACTION: line is left open.",
    )

    run = negotiate(
        designer=[draft, confirmation(1)], logic=[REPORT_CLEAN, REPORT_CLEAN], audit=[approval(1)]
    )

    assert len(run.designer) == 2
    assert draft in run.logic[0]
    assert draft in run.audit[0]
    assert run.outcome.agreed_proposal == draft


# --- 4. Readable verdict ---------------------------------------------------------------------


def test_verdict_that_is_readable_is_taken_at_the_first_reading() -> None:
    """Proof: The owner's rule says that only a report without exactly one readable, consistent
    verdict goes back to the Logic Agent, so a report that has one must be read as it is. The
    code that carries it is the function `parse_report` in `src/logic_agent_router/protocol.py`,
    which reads the lines "Verdict:" and "go_signal:" with or without bold marks, and the
    function `Router._report` in `src/logic_agent_router/router.py`, which applies it.

    Logic: The Logic Agent writes its first report in the layout of its definition, with bold
    marks and two spaces at the end of the lines, and its second report in plain lines with
    Windows line ends. The test reads how often the Logic Agent was asked and what the run
    recorded. If the router could not read one of the two spellings, it would ask the Logic Agent
    a third time.

    Justification: Without this test the reading could become so narrow that a correct report in
    the layout of the definition is sent back again and again, and the run would never move.

    Expected result: The Logic Agent is asked exactly twice and never gets the notice about an
    unread report. Both judged messages are recorded as delivered, each with the report as the
    Logic Agent wrote it.
    """
    plain = "Verdict: PASS\r\ngo_signal: TRUE\r\nSummary: One sentence about the statement.\r\n"

    run = negotiate(
        designer=[DRAFT, confirmation(1)], logic=[REPORT_CLEAN, plain], audit=[approval(1)]
    )

    assert len(run.logic) == 2
    assert prompts.malformed_report() not in run.logic
    judged = [s for s in run.outcome.submissions if s.sender == "designer"]
    assert [(s.report, s.delivered) for s in judged] == [(REPORT_CLEAN, True), (plain, True)]


def test_verdict_that_is_missing_sends_the_report_back_and_delivers_nothing() -> None:
    """Proof: The owner's rule says that a report of the Logic Agent without a readable verdict
    goes back to the Logic Agent with a fixed notice and that nothing is delivered on it. The
    code that carries it is the function `Router._report` in `src/logic_agent_router/router.py`,
    which sends the text of `prompts.malformed_report` from `src/logic_agent_router/prompts.py`
    whenever `parse_report` rejects the report.

    Logic: The Logic Agent first answers with one sentence that holds no verdict and then with a
    clean report. The test reads the order of the questions, the text the Logic Agent got in
    return and the record of the run. The rule holds only if the Logic Agent is asked again at
    once, with the fixed notice and not with the statement once more, and if neither the Audit
    Agent nor the Designer is asked in between.

    Justification: Without this test the router could guess a verdict from loose words, and a
    proposal would be delivered or returned on a report that says neither.

    Expected result: The second and the third question both go to the Logic Agent, and only the
    fourth goes to the Audit Agent. The text returned to the Logic Agent is exactly the fixed
    notice, names the two lines a report must have, "Verdict:" and "go_signal:", and does not
    hold the proposal. The run records the proposal once, with the attempt number 1 and with the
    clean report.
    """
    run = negotiate(
        designer=[DRAFT, confirmation(1)],
        logic=["The statement looks fine to me.", REPORT_CLEAN, REPORT_CLEAN],
        audit=[approval(1)],
    )

    assert run.order[:4] == ["designer", "logic", "logic", "audit"]
    assert run.logic[1] == prompts.malformed_report()
    assert '"Verdict:"' in run.logic[1]
    assert '"go_signal:"' in run.logic[1]
    assert DRAFT not in run.logic[1]
    assert [(s.sender, s.k, s.report) for s in run.outcome.submissions] == [
        ("designer", 1, REPORT_CLEAN),
        ("audit", 1, ""),
        ("designer", 1, REPORT_CLEAN),
    ]


def test_verdict_that_contradicts_its_go_signal_sends_the_report_back() -> None:
    """Proof: The owner's rule asks for a consistent verdict: the verdict and the go signal must
    say the same. The code that carries it is the comparison of the two lines in the function
    `parse_report` in `src/logic_agent_router/protocol.py`.

    Logic: The Logic Agent first writes a positive verdict with a go signal of FALSE, then a
    negative verdict with a go signal of TRUE, and only then a clean report. The test reads the
    order of the questions and what the Designer and the Audit Agent got. If the router followed
    the verdict line alone or the go signal alone, it would deliver the proposal or return it to
    the Designer on one of the two contradictory reports.

    Justification: Without this test the router could act on half of a report that contradicts
    itself, and nobody could tell afterwards whether the Logic Agent meant yes or no.

    Expected result: The Logic Agent gets the same fixed notice after each of the two
    contradictory reports. The Audit Agent is asked only after the clean report, and the Designer
    gets no returned message: it is asked twice in the whole run, for the proposal and for the
    confirmation.
    """
    run = negotiate(
        designer=[DRAFT, confirmation(1)],
        logic=[report("PASS", "FALSE"), report("FAIL", "TRUE"), REPORT_CLEAN, REPORT_CLEAN],
        audit=[approval(1)],
    )

    assert run.order[:5] == ["designer", "logic", "logic", "logic", "audit"]
    assert run.logic[1:3] == [prompts.malformed_report()] * 2
    assert len(run.designer) == 2
    assert run.outcome.submissions[0].report == REPORT_CLEAN


def test_verdict_must_stand_exactly_once_and_in_the_exact_words() -> None:
    """Proof: The owner's rule asks for exactly one readable verdict. The code that carries it is
    the function `_header_value` in `src/logic_agent_router/protocol.py`, which wants exactly one
    line "Verdict:" with the word PASS or FAIL and exactly one line "go_signal:" with the word
    TRUE or FALSE.

    Logic: The Logic Agent writes six reports that each miss this in a different way: two verdict
    lines that differ, two go signal lines that differ, a verdict line without a go signal line,
    a go signal line without a verdict line, the unfilled pattern of the definition with both
    words on each line, and both words in small letters. Then it writes a clean report. The test
    reads what the Logic Agent got after each report and when the Audit Agent was first asked.

    Justification: The three first tests of the verdict cover a report with no verdict and a
    report that contradicts itself. A report with two verdicts, with half a verdict or with a
    verdict in other words would pass them even if the router simply took the first line it
    found, and the router would then act on a guess.

    Expected result: After each of the six reports the Logic Agent gets the same fixed notice.
    The Audit Agent is asked only after the seventh, clean report, and the Designer gets no
    returned message.
    """
    unreadable = [
        "**Verdict:** PASS  \n**Verdict:** FAIL  \n**go_signal:** TRUE  \n",
        "**Verdict:** PASS  \n**go_signal:** TRUE  \n**go_signal:** FALSE  \n",
        "**Verdict:** PASS  \n**Summary:** One sentence about the statement.\n",
        "**go_signal:** TRUE  \n**Summary:** One sentence about the statement.\n",
        report("PASS | FAIL", "TRUE | FALSE"),
        report("pass", "true"),
    ]

    run = negotiate(
        designer=[DRAFT, confirmation(1)],
        logic=[*unreadable, REPORT_CLEAN, REPORT_CLEAN],
        audit=[approval(1)],
    )

    assert run.order[:9] == ["designer", *["logic"] * 7, "audit"]
    assert run.logic[1:7] == [prompts.malformed_report()] * 6
    assert len(run.designer) == 2


def test_verdict_counts_only_above_the_first_heading_of_the_report() -> None:
    """Proof: The owner's rule asks for exactly one readable verdict. Below its first heading a
    report quotes the judged message, and such a quote may itself hold verdict lines. The code
    that carries it is the first line of the function `parse_report` in
    `src/logic_agent_router/protocol.py`, which reads the verdict only from the part of the
    report that stands before the first heading.

    Logic: The first report has a negative verdict at its top and quotes, below its heading, two
    lines with a positive verdict and a go signal of TRUE. The test reads who was asked next: a
    negative report must send the message back to the Designer. The second report has its only
    verdict lines below the heading, so it has no verdict where one counts, and must go back to
    the Logic Agent.

    Justification: No other test puts verdict lines below a heading. Without this test a quote
    inside a negative report could turn it into a positive one, or make it count as a report with
    two verdicts, and a message that judges another report could never be judged itself.

    Expected result: After the first report the Designer gets its message back together with that
    report, and the run records the message as not delivered. After the second report the Logic
    Agent gets the fixed notice. The Audit Agent is asked only after the clean report that
    follows.
    """
    rejected = proposal("One retry always repairs the job.")
    negative_with_quote = report(
        "FAIL",
        "FALSE",
        "### Point 1\n- **Quote:**\n**Verdict:** PASS\n**go_signal:** TRUE\n"
        "- **Category:** `OTHER`",
    )
    verdict_below_heading = "## DETECTED ERRORS\n**Verdict:** PASS\n**go_signal:** TRUE\n"

    run = negotiate(
        designer=[rejected, DRAFT, confirmation(1)],
        logic=[negative_with_quote, verdict_below_heading, REPORT_CLEAN, REPORT_CLEAN],
        audit=[approval(1)],
    )

    assert run.order[:6] == ["designer", "logic", "designer", "logic", "logic", "audit"]
    assert negative_with_quote in run.designer[1]
    assert run.outcome.submissions[0].delivered is False
    assert run.logic[2] == prompts.malformed_report()


# --- 5. Agreement ----------------------------------------------------------------------------


def test_agreement_ends_the_run_after_approval_confirmation_and_a_clean_report() -> None:
    """Proof: The owner's rule says that the run ends only after the Audit Agent approves a
    version with "APPROVE vN" as its whole RESULT, the Designer confirms it with "CONFIRM vN" and
    the confirmation passes the Logic Agent. The code that carries it is the loop of `Router.run`
    in `src/logic_agent_router/router.py`, which uses `approves` and `confirms` from
    `src/logic_agent_router/protocol.py`.

    Logic: The Designer proposes, the Audit Agent approves version 1, the Designer confirms
    version 1 and the Logic Agent lets the confirmation through. The script holds no further
    answer, so the test fails if the router asks anybody once more. The test then reads the
    outcome of the run.

    Justification: Without this test the shortest way to agreement could stop working, or the run
    could end on another text than the proposal that was approved and confirmed.

    Expected result: The run ends after five questions, the last one to the Logic Agent about the
    confirmation. The outcome says that version 1 is agreed and holds the Designer's proposal
    letter for letter.
    """
    run = negotiate(
        designer=[DRAFT, confirmation(1)], logic=[REPORT_CLEAN, REPORT_CLEAN], audit=[approval(1)]
    )

    assert run.order == ["designer", "logic", "audit", "designer", "logic"]
    assert (run.outcome.status, run.outcome.version) == ("agreed", 1)
    assert run.outcome.agreed_proposal == DRAFT


def test_agreement_is_not_reached_when_the_audit_agent_answers_with_anything_else() -> None:
    """Proof: The owner's rule says that any RESULT of the Audit Agent other than the approval
    means "not approved" and leads to the next version. The code that carries it is the branch
    in `Router.run` in `src/logic_agent_router/router.py` that sends the Designer the text of
    `prompts.revision`, takes the Designer's answer as the new proposal and raises the version
    number by one.

    Logic: The Audit Agent answers the first proposal with an objection. The Designer sends a
    second proposal, the Audit Agent approves version 2 and the Designer confirms version 2. The
    test reads what the Audit Agent was asked to judge the second time and how the run ended. The
    rule holds only if the run goes on after the objection and the second proposal is treated as
    version 2.

    Justification: Without this test an objection could be taken for an approval, or the version
    number could stay at 1, so that an approval of "v2" would never count and the agreed text
    could be the proposal the Audit Agent objected to.

    Expected result: The Audit Agent is asked twice, and the second text names "PROPOSAL v2" and
    holds the second proposal. The outcome says that version 2 is agreed and holds the second
    proposal, not the first.
    """
    run = negotiate(
        designer=[DRAFT, SECOND, confirmation(2)],
        logic=[REPORT_CLEAN, REPORT_CLEAN, REPORT_CLEAN, REPORT_CLEAN],
        audit=[OBJECTION, approval(2)],
    )

    assert len(run.audit) == 2
    assert "PROPOSAL v2" in run.audit[1]
    assert SECOND in run.audit[1]
    assert (run.outcome.status, run.outcome.version) == ("agreed", 2)
    assert run.outcome.agreed_proposal == SECOND


def test_agreement_waits_until_the_confirmation_passes_the_logic_agent() -> None:
    """Proof: The owner's rule names three conditions, and the third is that the Designer's
    confirmation passes the Logic Agent. The code that carries it is the call of `Router._send`
    for the Designer's answer inside `Router.run` in `src/logic_agent_router/router.py`: the
    answer comes back to `run` only after a clean report, and only then is it compared with
    "CONFIRM vN".

    Logic: The Audit Agent approves version 1 and the Designer confirms it, but the Logic Agent
    gives a negative report on the confirmation. The Designer then sends the confirmation again
    and the Logic Agent lets it through. The test reads the order of the questions and the
    record. If approval and confirmation alone ended the run, the router would stop after the
    negative report and leave the rest of the script unused.

    Justification: Without this test a confirmation that the Logic Agent rejected could end the
    run, and the result would rest on a message that never passed the gate.

    Expected result: After the negative report the router asks the Designer again and then the
    Logic Agent again. The Audit Agent is asked only once. The confirmation is recorded first as
    not delivered with the attempt number 1 and then as delivered with the attempt number 2, and
    the outcome says that version 1 is agreed.
    """
    run = negotiate(
        designer=[DRAFT, confirmation(1), confirmation(1)],
        logic=[REPORT_CLEAN, REPORT_FAILED, REPORT_CLEAN],
        audit=[approval(1)],
    )

    assert run.order == ["designer", "logic", "audit", "designer", "logic", "designer", "logic"]
    assert [(s.k, s.delivered) for s in run.outcome.submissions[2:]] == [(1, False), (2, True)]
    assert (run.outcome.status, run.outcome.version) == ("agreed", 1)
    assert run.outcome.agreed_proposal == DRAFT


def test_agreement_needs_the_approval_as_the_whole_result_and_for_the_current_version() -> None:
    """Proof: The owner's rule says that an approval is "APPROVE vN" as the whole RESULT and that
    any other RESULT of the Audit Agent means "not approved". The code that carries it is the
    function `approves` in `src/logic_agent_router/protocol.py`, which compares the whole RESULT
    section with the approval of exactly the current version.

    Logic: The Audit Agent answers three versions with a RESULT that only looks like an approval:
    for version 1 it approves "v2", for version 2 it adds a condition after the approval, and for
    version 3 it writes "APPROVE v30", which begins like the approval of version 3. Only for
    version 4 does it write the exact approval. The test reads how often the Logic Agent was
    asked and which version was agreed. A RESULT that is not an approval is an ordinary message
    and must be judged by the Logic Agent, and it must lead to a new version.

    Justification: The three first tests of the agreement use only a plain objection and exact
    approvals. Without this test an approval of another version, or an approval with a condition,
    could count as an approval, and the run could end on a text that the Audit Agent did not
    accept as it stands.

    Expected result: The outcome says that version 4 is agreed and holds the fourth proposal. The
    Logic Agent is asked eight times: for four proposals, for the three answers that are not
    approvals and for the confirmation.
    """
    drafts = [proposal(f"Reason number {number} for one retry.") for number in range(1, 5)]
    near_approvals = [
        message("The proposal is sound.", "APPROVE v2"),
        message("The proposal is sound.", "APPROVE v2 if the limit stays at one retry."),
        message("The proposal is sound.", "APPROVE v30"),
    ]

    run = negotiate(
        designer=[*drafts, confirmation(4)],
        logic=[REPORT_CLEAN] * 8,
        audit=[*near_approvals, approval(4)],
    )

    assert (run.outcome.status, run.outcome.version) == ("agreed", 4)
    assert run.outcome.agreed_proposal == drafts[3]
    assert len(run.logic) == 8


def test_agreement_takes_any_other_answer_to_an_approval_as_the_next_version() -> None:
    """Proof: The owner's rule says that any answer of the Designer to an approval other than the
    confirmation is the next version. The code that carries it is the function `confirms` in
    `src/logic_agent_router/protocol.py` and the condition at the end of the loop of `Router.run`
    in `src/logic_agent_router/router.py`, which ends the run only on a confirmation of exactly
    the approved version.

    Logic: The Audit Agent approves four versions in a row. The Designer answers the first
    approval with a new proposal, the second with a confirmation of "v1", which is not the
    approved version, and the third with a confirmation that has further words after it. Only
    the fourth approval does it confirm exactly. The test reads how often the Audit Agent was
    asked and which version and which text were agreed.

    Justification: The three first tests of the agreement always confirm exactly. Without this
    test any answer after an approval could end the run, and the Designer could slip a changed
    text into the result under an approval that was given to another text.

    Expected result: The Audit Agent is asked four times, because each of the three other answers
    became a new version that needed its own approval. The outcome says that version 4 is agreed
    and holds the Designer's third answer, the one that became version 4.
    """
    wrong_version = confirmation(1)
    with_more_words = message(
        "The approved text is the text that was proposed.",
        "CONFIRM v3 with one more retry.",
        action="Confirm the approved proposal.",
    )

    run = negotiate(
        designer=[DRAFT, SECOND, wrong_version, with_more_words, confirmation(4)],
        logic=[REPORT_CLEAN] * 5,
        audit=[approval(1), approval(2), approval(3), approval(4)],
    )

    assert len(run.audit) == 4
    assert (run.outcome.status, run.outcome.version) == ("agreed", 4)
    assert run.outcome.agreed_proposal == with_more_words


def test_agreement_is_not_reached_by_a_confirmation_without_an_approval() -> None:
    """Proof: The owner's rule says that the run ends only after the Audit Agent has approved the
    version. A confirmation alone is not enough. The code that carries it is the first half of
    the condition at the end of the loop of `Router.run` in `src/logic_agent_router/router.py`,
    which looks at the confirmation only when the version was approved.

    Logic: The Audit Agent objects to version 1, and the Designer answers the objection with the
    exact words of a confirmation of version 1. The Audit Agent then approves version 2 and the
    Designer confirms version 2. The test reads how often the Audit Agent was asked and which
    version was agreed. If a confirmation counted without an approval, the run would end after
    the Designer's second answer.

    Justification: In every other test a confirmation follows an approval. Without this test the
    Designer could end the run alone, by confirming its own proposal after an objection, and the
    result would be a text that the Audit Agent refused.

    Expected result: The Audit Agent is asked twice. The outcome says that version 2 is agreed,
    and the agreed text is the Designer's answer to the objection, because that answer became
    version 2.
    """
    run = negotiate(
        designer=[DRAFT, confirmation(1), confirmation(2)],
        logic=[REPORT_CLEAN] * 4,
        audit=[OBJECTION, approval(2)],
    )

    assert len(run.audit) == 2
    assert (run.outcome.status, run.outcome.version) == ("agreed", 2)
    assert run.outcome.agreed_proposal == confirmation(1)


def test_agreement_words_for_the_current_version_are_told_to_both_agents() -> None:
    """Proof: The owner's rule fixes the words of agreement: "APPROVE vN" and "CONFIRM vN" for the
    version N that is on the table. An agent can write them only if the router tells it the
    number. The code that carries it is the functions `review` and `confirmation` in
    `src/logic_agent_router/prompts.py`, which write the current version number into the text
    for the Audit Agent and into the text for the Designer.

    Logic: The run has two versions: an objection to the first proposal, then an approval and a
    confirmation of the second. The test reads the texts the Audit Agent got for each version and
    the text the Designer got after the approval, and looks for the exact words of agreement with
    the right number.

    Justification: The scripted agents of the other tests know the right number by themselves, so
    those tests would succeed even if the router named a wrong number. A real agent would then
    approve or confirm a version that is not on the table, and the run could never end.

    Expected result: The first text of the Audit Agent names "PROPOSAL v1" and the words "APPROVE
    v1". The second names "PROPOSAL v2" and "APPROVE v2" and no longer the words for version 1.
    The text the Designer gets after the approval names "CONFIRM v2" and not the words for version
    1.
    """
    run = negotiate(
        designer=[DRAFT, SECOND, confirmation(2)],
        logic=[REPORT_CLEAN] * 4,
        audit=[OBJECTION, approval(2)],
    )

    assert "PROPOSAL v1" in run.audit[0]
    assert "APPROVE v1" in run.audit[0]
    assert "PROPOSAL v2" in run.audit[1]
    assert "APPROVE v2" in run.audit[1]
    assert "APPROVE v1" not in run.audit[1]
    assert "CONFIRM v2" in run.designer[2]
    assert "CONFIRM v1" not in run.designer[2]


# --- 6. What each agent receives -------------------------------------------------------------


def test_receives_logic_agent_its_definition_the_attempt_number_and_the_statement(
    tmp_path: Path,
) -> None:
    """Proof: The owner's rule says that the Logic Agent gets its definition unchanged, the
    attempt number k, the statement and, when k is above 1, the previous statement and its own
    previous report. The code that carries it is the function `gate` in
    `src/logic_agent_router/prompts.py`; the definition is read in `Router.__init__` in
    `src/logic_agent_router/router.py`.

    Logic: The test writes its own definition file with leading spaces, blank lines at the end
    and Polish letters, so that any trimming or re-coding would show. Both other agents get a
    brief. The Designer's first message gets a negative report and its second a clean one; later
    the Logic Agent judges the confirmation. For each of the three texts of the Logic Agent the
    test lists which materials of the whole run stand in it.

    Justification: Without this test the definition could reach the Logic Agent shortened, the
    Logic Agent could be asked to compare with a previous statement it never got, or it could be
    given the task, a brief or older messages that are no business of the judge of one statement.

    Expected result: Every text of the Logic Agent starts with the definition letter for letter.
    The first holds, besides it, only "k = 1" and the first message. The second holds "k = 2",
    the first message, the negative report and the corrected message. The third holds "k = 1" and
    the confirmation, and nothing of the earlier messages. No text holds the task or a brief.
    """
    definition = "  Stand-in definition: zażółć gęślą jaźń.\n\nJudge the whole statement.\n\n\n"
    definition_file = tmp_path / "definition.md"
    definition_file.write_bytes(definition.encode("utf-8"))
    rejected = proposal("One retry always repairs the job.")
    materials = {
        "definition": definition,
        "task": TASK,
        "designer_brief": "A site engineer who answers for the nightly job.",
        "audit_brief": "A court clerk who reads every word.",
        "rejected": rejected,
        "failed_report": REPORT_FAILED,
        "corrected": DRAFT,
        "clean_report": REPORT_CLEAN,
        "approval": approval(1),
        "confirmation": confirmation(1),
    }

    run = negotiate(
        designer=[rejected, DRAFT, confirmation(1)],
        logic=[REPORT_FAILED, REPORT_CLEAN, REPORT_CLEAN],
        audit=[approval(1)],
        designer_brief=materials["designer_brief"],
        audit_brief=materials["audit_brief"],
        definition_file=definition_file,
    )

    assert all(text.startswith(definition) for text in run.logic)
    assert attempts_told(run.logic, definition) == ["k = 1", "k = 2", "k = 1"]
    assert found_in(run.logic[0], **materials) == {"definition", "rejected"}
    assert found_in(run.logic[1], **materials) == {
        "definition",
        "rejected",
        "failed_report",
        "corrected",
    }
    assert found_in(run.logic[2], **materials) == {"definition", "confirmation"}


def test_receives_author_of_a_failed_message_only_that_message_and_the_report() -> None:
    """Proof: The owner's rule says that the author of a failed message gets only that message
    and the report on it. The code that carries it is the function `correction` in
    `src/logic_agent_router/prompts.py`, which `Router._send` in
    `src/logic_agent_router/router.py` uses for the next question to the author.

    Logic: One message of the Designer and one answer of the Audit Agent each get a negative
    report; the two reports differ, so they can be told apart. For the text returned to each
    author the test lists which materials of the whole run stand in it: the task, the definition,
    every message and both reports.

    Justification: Without this test the returned text could also carry the task, the definition
    of the Logic Agent or messages of the other agent. The author is told to correct only the
    marked fragments, and extra material invites it to change more than that.

    Expected result: The text returned to the Designer holds its own failed message and the
    report on it and no other material of the run. The text returned to the Audit Agent holds its
    own failed answer and the report on that answer and no other material of the run.
    """
    designer_rejected = proposal("One retry always repairs the job.")
    audit_rejected = message(
        "Such a policy is surely wrong.",
        "Write the whole proposal again.",
        action="Return the proposal to its author.",
    )
    report_on_audit = report(
        "FAIL", "FALSE", '### Point 1\n- **Quote:** `"surely"`\n- **Category:** `OTHER`'
    )
    materials = {
        "task": TASK,
        "definition": DEFINITION,
        "designer_rejected": designer_rejected,
        "report_on_designer": REPORT_FAILED,
        "draft": DRAFT,
        "audit_rejected": audit_rejected,
        "report_on_audit": report_on_audit,
        "objection": OBJECTION,
        "clean_report": REPORT_CLEAN,
    }

    run = negotiate(
        designer=[designer_rejected, DRAFT, SECOND, confirmation(2)],
        logic=[
            REPORT_FAILED,
            REPORT_CLEAN,
            report_on_audit,
            REPORT_CLEAN,
            REPORT_CLEAN,
            REPORT_CLEAN,
        ],
        audit=[audit_rejected, OBJECTION, approval(2)],
    )

    assert found_in(run.designer[1], **materials) == {"designer_rejected", "report_on_designer"}
    assert found_in(run.audit[1], **materials) == {"audit_rejected", "report_on_audit"}


def test_receives_designer_an_approval_straight_and_with_nothing_else() -> None:
    """Proof: The owner's rule says that an approval goes straight to the Designer with nothing
    else. The code that carries it is the check `skip_gate` in `Router._send` in
    `src/logic_agent_router/router.py`, which hands an exact approval on without asking the
    Logic Agent, and the function `confirmation` in `src/logic_agent_router/prompts.py`, which
    builds the text for the Designer from the approval alone.

    Logic: The Audit Agent approves version 1 at once. The test reads the order of the questions,
    every text of the Logic Agent, the record of the approval and the materials that stand in the
    text the Designer got after it. "Straight" holds only if the Logic Agent is not asked between
    the Audit Agent and the Designer, and "nothing else" only if the text holds the approval and
    neither the task nor the proposal, which the Designer already has.

    Justification: Without this test the approval could be held up at the Logic Agent, or the
    Designer could get the task and the proposal once more and take them as a request to write a
    new version instead of a request to confirm.

    Expected result: Directly after the Audit Agent the router asks the Designer. The Logic Agent
    is asked twice in the whole run and never about the approval. The approval is recorded as
    delivered with an empty report. The Designer's text holds the approval and no other material
    of the run.
    """
    materials = {
        "task": TASK,
        "definition": DEFINITION,
        "proposal": DRAFT,
        "clean_report": REPORT_CLEAN,
        "approval": approval(1),
    }

    run = negotiate(
        designer=[DRAFT, confirmation(1)], logic=[REPORT_CLEAN, REPORT_CLEAN], audit=[approval(1)]
    )

    assert run.order == ["designer", "logic", "audit", "designer", "logic"]
    assert all(approval(1) not in text for text in run.logic)
    approved = run.outcome.submissions[1]
    assert (approved.sender, approved.report, approved.delivered) == ("audit", "", True)
    assert found_in(run.designer[1], **materials) == {"approval"}


def test_receives_designer_after_a_not_approved_answer_the_task_the_proposal_and_the_answer() -> (
    None
):
    """Proof: The owner's rule says that after an answer that is not an approval the Designer gets
    everything needed to see what happened. The code that carries it is the function `revision`
    in `src/logic_agent_router/prompts.py`, which puts the task, the proposal the Audit Agent
    judged and the Audit Agent's answer into the text for the Designer.

    Logic: The Audit Agent answers the first proposal with an objection. For the text the
    Designer got after it, the test lists which materials of the whole run stand in it. To write
    the next version the Designer needs the task it works on, the proposal that was judged and
    the objection, each letter for letter, and nothing that belongs to the Logic Agent.

    Justification: The three first tests of this rule do not look at this text at all. Without
    this test the Designer could get the objection without the proposal it refers to, or without
    the task, and would have to write the next version from memory.

    Expected result: The text the Designer gets after the objection holds the task, the first
    proposal and the objection. It holds neither the definition of the Logic Agent nor a report.
    """
    materials = {
        "task": TASK,
        "definition": DEFINITION,
        "proposal": DRAFT,
        "objection": OBJECTION,
        "clean_report": REPORT_CLEAN,
        "second_proposal": SECOND,
    }

    run = negotiate(
        designer=[DRAFT, SECOND, confirmation(2)],
        logic=[REPORT_CLEAN] * 4,
        audit=[OBJECTION, approval(2)],
    )

    assert found_in(run.designer[1], **materials) == {"task", "proposal", "objection"}


def test_receives_audit_agent_the_task_the_proposal_and_its_own_previous_answer() -> None:
    """Proof: The owner's rule is about what each agent receives. The Audit Agent is the
    recipient of every proposal, and to judge a proposal it needs the task the proposal answers.
    From the second version on it also needs its own previous answer, to see whether its
    objection was met. The code that carries it is the function `review` in
    `src/logic_agent_router/prompts.py`, and `Router.run` in `src/logic_agent_router/router.py`
    keeps the previous answer of the Audit Agent for it.

    Logic: The Audit Agent objects to the first proposal and approves the second. For each of
    its two texts the test lists which materials of the whole run stand in it.

    Justification: The three first tests of this rule do not look at the texts of the Audit
    Agent. Without this test the Audit Agent could be asked to judge a proposal without the task,
    could get the first proposal again in place of the second, or could lose its own objection
    and approve a second version that ignores it.

    Expected result: The first text of the Audit Agent holds the task and the first proposal and
    nothing else of the run. The second holds the task, the second proposal and the Audit
    Agent's own objection, and no longer the first proposal. Neither holds the definition of the
    Logic Agent or a report.
    """
    materials = {
        "task": TASK,
        "definition": DEFINITION,
        "first_proposal": DRAFT,
        "objection": OBJECTION,
        "clean_report": REPORT_CLEAN,
        "second_proposal": SECOND,
    }

    run = negotiate(
        designer=[DRAFT, SECOND, confirmation(2)],
        logic=[REPORT_CLEAN] * 4,
        audit=[OBJECTION, approval(2)],
    )

    assert found_in(run.audit[0], **materials) == {"task", "first_proposal"}
    assert found_in(run.audit[1], **materials) == {"task", "second_proposal", "objection"}


def test_receives_at_a_third_attempt_the_second_attempt_and_its_report() -> None:
    """Proof: The owner's rule says that for an attempt number above 1 the Logic Agent gets the
    previous statement and its own previous report, and that the author of a failed message gets
    that message and the report on it. "Previous" means the attempt directly before. The code
    that carries it is the line of `Router._send` in `src/logic_agent_router/router.py` that
    keeps the last failed message and its report for the next round.

    Logic: The Designer's message gets two negative reports that differ and then a clean report.
    The test lists which of the three attempts and which of the two reports stand in the text
    the Designer got before the third attempt and in the text the Logic Agent got for the third
    attempt.

    Justification: The first test of this rule stops at the second attempt, where the previous
    attempt is also the first one. If the router kept the first failed message for ever, the
    Logic Agent would compare the third attempt with the wrong text and the author would correct
    a report that is already out of date, and no test up to the second attempt could show it.

    Expected result: Before the third attempt the Designer gets its second attempt and the second
    report, and neither the first attempt nor the first report. For the third attempt the Logic
    Agent gets the second attempt, the second report and the third attempt, and nothing of the
    first attempt.
    """
    second_report = report(
        "FAIL", "FALSE", '### Point 1\n- **Quote:** `"nearly always"`\n- **Category:** `OTHER`'
    )
    materials = {
        "first_attempt": proposal("One retry always repairs the job."),
        "first_report": REPORT_FAILED,
        "second_attempt": proposal("One retry nearly always repairs the job."),
        "second_report": second_report,
        "third_attempt": DRAFT,
    }

    run = negotiate(
        designer=[
            materials["first_attempt"],
            materials["second_attempt"],
            materials["third_attempt"],
            confirmation(1),
        ],
        logic=[REPORT_FAILED, second_report, REPORT_CLEAN, REPORT_CLEAN],
        audit=[approval(1)],
    )

    assert found_in(run.designer[2], **materials) == {"second_attempt", "second_report"}
    assert found_in(run.logic[2], **materials) == {
        "second_attempt",
        "second_report",
        "third_attempt",
    }


def run_with_every_kind_of_text(designer_brief: str = "", audit_brief: str = "") -> Run:
    """A run in which the Designer and the Audit Agent get every kind of text the router builds.

    The Designer gets the first question, a return for a broken answer, a returned failed
    message, the Audit Agent's objection and an approval. The Audit Agent gets a proposal, a
    return for a broken answer and a second proposal.
    """
    return negotiate(
        designer=[
            "I think that one retry is enough.",
            proposal("One retry always repairs the job."),
            DRAFT,
            SECOND,
            confirmation(2),
        ],
        logic=[REPORT_FAILED, REPORT_CLEAN, REPORT_CLEAN, REPORT_CLEAN, REPORT_CLEAN],
        audit=["It needs a limit.", OBJECTION, approval(2)],
        designer_brief=designer_brief,
        audit_brief=audit_brief,
    )


def test_receives_every_agent_the_same_description_of_the_three_sections() -> None:
    """Proof: The owner's rule gives the words that describe the sections: PROOF is the evidence
    that the actions in ACTION bring the result in RESULT, ACTION is the actions that will be
    taken, and RESULT is the effect expected from those actions. The code that carries it is the
    constant `MESSAGE_FORMAT` in `src/logic_agent_router/prompts.py`, which every text that asks
    for a message contains.

    Logic: The test holds the description as its own fixed text, written out word for word. It
    plays a run in which the Designer and the Audit Agent get every kind of text the router
    builds: the first question, a return for a broken answer, a returned failed message, an
    objection, an approval and two proposals to judge. It counts how often the description stands
    in each of these eight texts.

    Justification: The three first tests of this rule do not look at the description. Without
    this test the wording could drift back to a looser one, for example PROOF as "what the
    message rests on", or one kind of text could ask for a message without saying which structure
    is required, and the agents would write messages the Logic Agent cannot judge as intended.

    Expected result: Each of the five texts of the Designer and each of the three texts of the
    Audit Agent holds the description exactly once, word for word.
    """
    run = run_with_every_kind_of_text()

    assert (len(run.designer), len(run.audit)) == (5, 3)
    assert [text.count(REQUIRED_STRUCTURE) for text in run.designer + run.audit] == [1] * 8


def test_receives_no_agent_an_identity_or_the_definition_from_the_router() -> None:
    """Proof: The owner's rule says that only the Logic Agent has a definition and that the
    Designer and the Audit Agent get no identity from the router beyond an optional brief of the
    run. The code that carries it is the module `src/logic_agent_router/prompts.py`, whose texts
    for these two agents name no role, and the function `briefed` in the same file, which adds
    nothing when the run has no brief.

    Logic: The test plays the run with every kind of text and gives no brief. It reads all eight
    texts of the Designer and of the Audit Agent and looks for four things: a brief heading, the
    definition of the Logic Agent, the words "you are", and the names of the two positions. None
    of the scripted messages contains these words, so any hit would come from the router itself.
    It also reads what the Designer's first text holds besides the router's own words.

    Justification: The three first tests of this rule look at single texts for material that
    does not belong there, not for an identity. Without this test the router could begin to tell
    an agent who it is, or hand it the definition of the Logic Agent, and every run would be cast
    by the router instead of by the brief of the run.

    Expected result: None of the eight texts holds a brief heading, the definition, the words
    "you are", or the word "designer" or "audit" in any spelling. The Designer's first text holds
    the task and no other material of the run. Every text of the Logic Agent starts with the
    definition.
    """
    run = run_with_every_kind_of_text()

    for text in run.designer + run.audit:
        assert "YOUR BRIEF" not in text
        assert DEFINITION not in text
        for words in ("you are", "designer", "audit"):
            assert words not in text.lower()
    assert found_in(run.designer[0], task=TASK, definition=DEFINITION, draft=DRAFT) == {"task"}
    assert all(text.startswith(DEFINITION) for text in run.logic)


def test_receives_each_agent_its_own_brief_unchanged_before_every_input() -> None:
    """Proof: The owner's rule says that the optional brief of the run is put before the input of
    the Designer or of the Audit Agent unchanged. The code that carries it is the function
    `briefed` in `src/logic_agent_router/prompts.py`, which `Router._message` in
    `src/logic_agent_router/router.py` applies to every text for the agent whose brief it is.

    Logic: The test plays the same run twice, once without briefs and once with a brief for each
    of the two agents. The briefs have leading blanks, a blank line inside and Polish letters, so
    that trimming or re-coding would show. For every text of the run the test compares the two
    runs: with a brief, the text must be the brief under its heading, followed by exactly the
    text of the run without a brief. This also covers the returns for a broken answer and for a
    failed message.

    Justification: The three first tests of this rule only check that a brief does not reach the
    Logic Agent. Without this test a brief could be dropped, trimmed, placed after the input,
    given only with the first question, or given to the other agent, and the agent would work in
    another role than the run assigned.

    Expected result: Each of the five texts of the Designer is the heading "=== YOUR BRIEF ===",
    the Designer's brief letter for letter, one blank line and then the text of the run without a
    brief. The same holds for the three texts of the Audit Agent with its own brief. The texts of
    the Logic Agent are the same in both runs, and no agent gets the brief of the other.
    """
    designer_brief = "  Jesteś doradcą podatkowym: sprawdzasz każdą liczbę.\n\nAnswer briefly.  "
    audit_brief = "\tJesteś urzędnikiem sądowym. Czytasz każde słowo.\n"

    plain = run_with_every_kind_of_text()
    briefed = run_with_every_kind_of_text(designer_brief, audit_brief)

    assert briefed.designer == [
        f"=== YOUR BRIEF ===\n{designer_brief}\n\n{text}" for text in plain.designer
    ]
    assert briefed.audit == [f"=== YOUR BRIEF ===\n{audit_brief}\n\n{text}" for text in plain.audit]
    assert briefed.logic == plain.logic
    assert not any(audit_brief in text for text in briefed.designer)
    assert not any(designer_brief in text for text in briefed.audit)
