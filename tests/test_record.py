"""Tests of the two commands that let the router script carry a run from a chat session.

`start` creates the record of a run and prints the first text to deliver. `step` takes one answer
on standard input and prints the next text. Here the commands are called the way a terminal calls
them, with arguments, with bytes on standard input and with the printed output read back. Every
run lives in a temporary folder; no model and no network is used.

Words used below. Standard input is the stream through which a command gets what is typed or piped
into it. A command ends with a number, its exit code: 0 for success, 1 for a refusal, 2 for a wrong
command line. The record of a run is its folder with every text, every answer and the file
`run.json`. To replay a run means that a command goes through it again from the first step with
the recorded answers. A checksum, here SHA-256, is a short number computed from a text; it changes
when the text changes.

Every test describes itself in four parts. Proof says where the demand comes from. Logic says what
the test does and why that checks the rule. Justification says what could break unnoticed without
the test. Expected result says what must come out.
"""

import hashlib
import io
import json
import sys
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from datetime import datetime
from functools import partial
from pathlib import Path

import pytest

from logic_agent_router.__main__ import main
from logic_agent_router.record import start, step

DEFINITION_FILE = Path(__file__).parent / "fixtures" / "definition_stub.md"
TASK = "Choose a retry policy for the nightly job."
START_QUESTION = "One run or a split into points? Which model for each of the three agents?"
START_ANSWER = "One run. The model of this conversation for all three agents."
MODELS = {"designer": "model-for-designer", "logic": "model-for-logic", "audit": "model-for-audit"}
AGENTS = {"designer": "agent-d", "logic": "agent-l", "audit": "agent-a"}
OPEN_STEP_LINES = ["RUN", "STEP", "POSITION", "MODEL", "AGENT", "TEXT"]

REPORT_CLEAN = (
    "**Verdict:** PASS  \n**go_signal:** TRUE  \n**Summary:** No error was found.\n\n"
    "## DETECTED ERRORS\nNo errors detected.\n"
)
REPORT_FAILED = (
    "**Verdict:** FAIL  \n**go_signal:** FALSE  \n**Summary:** One claim has no ground.\n\n"
    '## DETECTED ERRORS\n### Point 1\n- **Quote:** `"always"`\n'
)


def message(proof: str, result: str) -> str:
    """One agent answer in the three required sections."""
    return f"PROOF: {proof}\nACTION: Retry the job once after ten minutes.\nRESULT: {result}\n"


DRAFT = message("The log shows that one retry repaired both failures in March.", "No restart.")
SECOND = message("The log shows that one retry repaired both failures; one is the limit.", "None.")
OBJECTION = message("The proposal names no upper limit of retries.", "Add an upper limit.")
APPROVE_1 = message("The proposal names its limit of retries.", "APPROVE v1")
APPROVE_2 = message("The proposal names its limit of retries.", "APPROVE v2")
CONFIRM_1 = message("The approved text is the text that was proposed.", "CONFIRM v1")
CONFIRM_2 = message("The approved text is the text that was proposed.", "CONFIRM v2")


class UnreadableInput(io.BytesIO):
    """A standard input that fails the test as soon as the command reads from it."""

    def read(self, size: int | None = -1) -> bytes:
        raise AssertionError("the command read standard input")


@dataclass
class Chat:
    """Plays the chat session: calls the two commands and reads what they print."""

    folder: Path
    monkeypatch: pytest.MonkeyPatch
    capsys: pytest.CaptureFixture[str]
    runs: Path = field(init=False)
    _started: int = 0

    def __post_init__(self) -> None:
        self.runs = self.folder / "runs-0"
        texts = {"task.md": TASK, "question.md": START_QUESTION, "answer.md": START_ANSWER}
        for name, text in texts.items():
            (self.folder / name).write_text(text, encoding="utf-8")
        self.monkeypatch.setattr(
            "logic_agent_router.__main__.step", partial(step, definition_path=DEFINITION_FILE)
        )

    def command(self, arguments: list[str], stdin: bytes | None = b"") -> tuple[int, str]:
        """Call the command line; return its exit code and what it printed as its output.

        `stdin` holds the bytes on standard input; None stands for an input that must not be read.
        """
        source = UnreadableInput() if stdin is None else io.BytesIO(stdin)
        self.monkeypatch.setattr(sys, "stdin", io.TextIOWrapper(source))
        try:
            code = main(arguments)
        except SystemExit as stop:
            code = stop.code if isinstance(stop.code, int) else 1
        return code, self.capsys.readouterr().out

    def start(self, changes: Mapping[str, str | None] | None = None) -> tuple[int, str]:
        """Call `start` with every input; `changes` replace single arguments, None leaves one out.

        Every call gets a runs folder of its own inside the temporary folder.
        """
        self._started += 1
        self.runs = self.folder / f"runs-{self._started}"
        self.monkeypatch.setattr(
            "logic_agent_router.__main__.start",
            partial(start, runs_dir=self.runs, definition_path=DEFINITION_FILE),
        )
        arguments: dict[str, str | None] = {
            "--task-file": str(self.folder / "task.md"),
            "--start-question-file": str(self.folder / "question.md"),
            "--start-answer-file": str(self.folder / "answer.md"),
            "--point": "1",
            "--points": "1",
            "--designer-model": MODELS["designer"],
            "--logic-model": MODELS["logic"],
            "--audit-model": MODELS["audit"],
        }
        arguments.update(changes or {})
        line = ["start"]
        for name, value in arguments.items():
            if value is not None:
                line += [name, value]
        return self.command(line)

    def step(
        self, run: Path, agent: str | None = None, answer: bytes | None = b""
    ) -> tuple[int, str]:
        """Call `step` for the run, with `answer` as the bytes on standard input."""
        line = ["step", "--run", str(run)]
        if agent is not None:
            line += ["--agent-id", agent]
        return self.command(line, answer)


@pytest.fixture
def chat(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> Chat:
    return Chat(tmp_path, monkeypatch, capsys)


def fields(printed: str) -> dict[str, str]:
    """The named lines of a command's output; `TEXT` is everything after the line `TEXT:`."""
    head, marker, text = printed.removesuffix("\n").partition("\nTEXT:\n")
    named = dict(line.split(": ", 1) for line in head.splitlines())
    return named | {"TEXT": text} if marker else named


@dataclass(frozen=True)
class Turn:
    """One open step of a run: who was asked, with which text, and what was answered."""

    printed: str
    position: str
    text: str
    answer: str


@dataclass(frozen=True)
class Played:
    run: Path
    turns: list[Turn]
    closing: str


def play(
    chat: Chat,
    answers: Mapping[str, list[str]],
    at_each_open_step: Callable[[Path], None] = lambda run: None,
) -> Played:
    """Start a run and answer every open step from `answers` until the run is agreed."""
    left = {position: list(texts) for position, texts in answers.items()}
    code, printed = chat.start()
    assert code == 0, printed
    run = Path(fields(printed)["RUN"])
    turns: list[Turn] = []
    while "STATUS" not in fields(printed):
        at_each_open_step(run)
        open_step = fields(printed)
        position = open_step["POSITION"]
        assert left[position], f"the router asked the {position} more often than scripted"
        answer = left[position].pop(0)
        turns.append(Turn(printed, position, open_step["TEXT"], answer))
        code, printed = chat.step(run, AGENTS[position], answer.encode("utf-8"))
        assert code == 0, printed
    assert not any(left.values()), "the run ended before the script did"
    return Played(run, turns, printed)


def give(chat: Chat, run: Path, *answers: tuple[str, str]) -> str:
    """Give the answers, each as (position, text), to the open steps; return the last output."""
    printed = ""
    for position, text in answers:
        code, printed = chat.step(run, AGENTS[position], text.encode("utf-8"))
        assert code == 0, printed
    return printed


def record(run: Path) -> dict[str, object]:
    loaded: dict[str, object] = json.loads((run / "run.json").read_text(encoding="utf-8"))
    return loaded


def files_of(run: Path) -> dict[str, bytes]:
    """Every file of the run folder with its bytes."""
    return {
        path.relative_to(run).as_posix(): path.read_bytes()
        for path in sorted(run.rglob("*"))
        if path.is_file()
    }


SHORTEST_RUN = {
    "designer": [DRAFT, CONFIRM_1],
    "logic": [REPORT_CLEAN, REPORT_CLEAN],
    "audit": [APPROVE_1],
}


# --- 7. The command `start` ------------------------------------------------------------------


def test_start_with_every_input_opens_the_run_and_prints_the_first_text(chat: Chat) -> None:
    """Proof: The owner's rule says that a run from a chat begins with the command `start`, which
    needs the task, the question put to the user, the user's answer, a model for each of the
    three positions and a point number, and that the text to deliver is printed in the output.
    The code that carries it is the function `start` in `src/logic_agent_router/record.py`,
    called by `main` in `src/logic_agent_router/__main__.py`.

    Logic: The test calls `start` with every input, for point 2 of 3. It reads the exit code and
    the printed lines. The first step of every run is the Designer's first proposal, so the
    output must name the Designer, the model chosen for the Designer and no agent yet, and it
    must carry the whole text for the Designer, which holds the task.

    Justification: Without this test `start` could accept the inputs and print nothing usable,
    name the wrong position or model, or print only the name of a file, and the chat would have
    nothing to deliver.

    Expected result: The exit code is 0. The output has the lines RUN, STEP, POSITION, MODEL and
    AGENT and then TEXT, with step 1, position "designer", the Designer's model and the agent
    "NEW". The text holds the task and ends the output with one added line break. The run folder
    lies in the temporary folder and its record names point 2 of 3.
    """
    code, printed = chat.start({"--point": "2", "--points": "3"})
    open_step = fields(printed)

    assert code == 0
    assert list(open_step) == OPEN_STEP_LINES
    assert (open_step["STEP"], open_step["POSITION"]) == ("1", "designer")
    assert (open_step["MODEL"], open_step["AGENT"]) == (MODELS["designer"], "NEW")
    assert TASK in open_step["TEXT"]
    assert printed.endswith("\nTEXT:\n" + open_step["TEXT"] + "\n")
    run = Path(open_step["RUN"])
    assert run.parent == chat.runs
    assert (record(run)["point"], record(run)["points"]) == (2, 3)


def test_start_refuses_when_a_required_input_is_missing_and_creates_nothing(chat: Chat) -> None:
    """Proof: The owner's rule says that `start` refuses without the task, without the question
    put to the user before the run, without the user's answer, or without a model for each of the
    three positions. The code that carries it is the function `start` in
    `src/logic_agent_router/record.py` with its helper `_required`; `main` in
    `src/logic_agent_router/__main__.py` turns the refusal into a printed line and an exit code.

    Logic: The test calls `start` nine times. Each call is complete except for one input: a file
    that does not exist or a file that holds only blanks, for each of the three texts, and a
    model name that is empty or holds only blanks, for each of the three positions. After every
    call the test reads the exit code, the output and the runs folder.

    Justification: Without this test a run could begin without the user's decision about the
    split and the models, or with a position that has no model, and the record would later show
    a run that the user never agreed to in this form.

    Expected result: Every call ends with the exit code 1 and prints exactly one line that starts
    with "REFUSED: missing input:" and names the missing input. After every call the runs folder
    still does not exist.
    """
    missing = str(chat.folder / "no-such-file.md")
    blank = chat.folder / "blank.md"
    blank.write_text(" \n\t\n", encoding="utf-8")
    cases = [
        ({"--task-file": missing}, "the task"),
        ({"--task-file": str(blank)}, "the task"),
        ({"--start-question-file": missing}, "the start question"),
        ({"--start-question-file": str(blank)}, "the start question"),
        ({"--start-answer-file": missing}, "the answer to the start question"),
        ({"--start-answer-file": str(blank)}, "the answer to the start question"),
        ({"--designer-model": ""}, "the model for designer"),
        ({"--logic-model": " "}, "the model for logic"),
        ({"--audit-model": "\t"}, "the model for audit"),
    ]

    for changes, name in cases:
        code, printed = chat.start(changes)

        assert (code, printed) == (1, f"REFUSED: missing input: {name}\n"), changes
        assert not chat.runs.exists(), changes


def test_start_accepts_a_point_number_only_inside_the_number_of_points(chat: Chat) -> None:
    """Proof: The owner's rule says that `start` refuses a point number outside the number of
    points. The code that carries it is the comparison `1 <= point <= points` in the function
    `start` in `src/logic_agent_router/record.py`.

    Logic: The test calls `start` with point numbers on both sides of each edge: 0 of 3, 4 of 3
    and 1 of 0 lie outside, while 1 of 1, 1 of 3 and 3 of 3 lie inside. It reads the exit code,
    the output and the runs folder each time. Only the values directly at the edges show whether
    the comparison is exact.

    Justification: Without this test the first or the last point of a problem could be refused,
    or a run could begin for a point that the problem does not have, and the record would number
    it wrongly.

    Expected result: The three calls outside end with the exit code 1, print the line "REFUSED:
    missing input: a point number between 1 and the number of points" and create nothing. The
    three calls inside end with the exit code 0 and their records hold the given point number and
    number of points.
    """
    for point, points in (("0", "3"), ("4", "3"), ("1", "0")):
        code, printed = chat.start({"--point": point, "--points": points})

        assert (code, printed) == (
            1,
            "REFUSED: missing input: a point number between 1 and the number of points\n",
        ), (point, points)
        assert not chat.runs.exists(), (point, points)

    for point, points in (("1", "1"), ("1", "3"), ("3", "3")):
        code, printed = chat.start({"--point": point, "--points": points})

        assert code == 0, (point, points)
        run = Path(fields(printed)["RUN"])
        assert (record(run)["point"], record(run)["points"]) == (int(point), int(points))


def test_start_refuses_a_command_line_that_leaves_a_required_argument_out(chat: Chat) -> None:
    """Proof: The owner's rule says that `start` refuses without the task, the question, the
    user's answer, a model for each position or a point number. On the command line an input can
    also be absent because its argument is not written at all. The code that carries it is the
    list of required arguments of the command `start` in `main` in
    `src/logic_agent_router/__main__.py`.

    Logic: The test calls `start` eight times and leaves out a different one of the eight
    required arguments each time: the three files, the point number, the number of points and
    the three models. It reads the exit code, the output and the runs folder.

    Justification: The three first tests of `start` always write every argument and only empty
    the value behind it. Without this test an argument could be made optional, and a run could
    begin with a default model or a default point number that the user never chose.

    Expected result: Every call ends with the exit code 2, which is the code of the command line
    for wrong usage, prints no step in its output and creates no runs folder.
    """
    required = [
        "--task-file",
        "--start-question-file",
        "--start-answer-file",
        "--point",
        "--points",
        "--designer-model",
        "--logic-model",
        "--audit-model",
    ]

    for name in required:
        code, printed = chat.start({name: None})

        assert (code, printed) == (2, ""), name
        assert not chat.runs.exists(), name


def test_start_takes_an_optional_brief_for_the_designer_and_for_the_audit_agent(
    chat: Chat,
) -> None:
    """Proof: The owner's rule says that the Designer and the Audit Agent get an optional brief
    of the run, put before their input unchanged, and that the script writes the whole record.
    For a run from a chat the briefs come in through `start`. The code that carries it is the
    two optional file arguments of `start` in `src/logic_agent_router/__main__.py` and in
    `src/logic_agent_router/record.py`, and the function `_advance` in the same file, which
    reads the recorded briefs for every replay.

    Logic: The test calls `start` with a brief file for each of the two agents and plays the
    first three steps. It reads the text for the Designer, for the Logic Agent and for the Audit
    Agent, and the two brief files in the run folder. Then it calls `start` with a brief file
    that does not exist, once for each agent.

    Justification: The three first tests of `start` give no brief. Without this test the command
    could ignore a brief, hand the Designer's brief to the Audit Agent, or start a run although
    a brief that was named could not be read, and the agents would work in other roles than the
    user set.

    Expected result: The Designer's text starts with the heading "=== YOUR BRIEF ===" and the
    Designer's brief and holds the task. The Logic Agent's text holds no brief. The Audit Agent's
    text starts with the heading and the Audit Agent's brief and does not hold the Designer's
    brief. Both briefs lie in the run folder as given. Each call with a missing brief file ends
    with the exit code 1, names the missing brief after "REFUSED: missing input:" and creates
    nothing.
    """
    designer_brief = "A tax adviser who checks every figure.\n"
    audit_brief = "A court clerk who reads every word.\n"
    (chat.folder / "designer-brief.md").write_text(designer_brief, encoding="utf-8")
    (chat.folder / "audit-brief.md").write_text(audit_brief, encoding="utf-8")
    briefs = {
        "--designer-brief-file": str(chat.folder / "designer-brief.md"),
        "--audit-brief-file": str(chat.folder / "audit-brief.md"),
    }

    code, printed = chat.start(briefs)
    run = Path(fields(printed)["RUN"])
    for_designer = fields(printed)["TEXT"]
    for_logic = fields(give(chat, run, ("designer", DRAFT)))["TEXT"]
    for_audit = fields(give(chat, run, ("logic", REPORT_CLEAN)))["TEXT"]

    assert for_designer.startswith(f"=== YOUR BRIEF ===\n{designer_brief}\n\n")
    assert TASK in for_designer
    assert "YOUR BRIEF" not in for_logic
    assert for_audit.startswith(f"=== YOUR BRIEF ===\n{audit_brief}\n\n")
    assert designer_brief not in for_audit
    assert (run / "designer-brief.md").read_text(encoding="utf-8") == designer_brief
    assert (run / "audit-brief.md").read_text(encoding="utf-8") == audit_brief

    missing = str(chat.folder / "no-such-file.md")
    for argument, name in (
        ("--designer-brief-file", "the Designer brief"),
        ("--audit-brief-file", "the Audit Agent brief"),
    ):
        code, printed = chat.start(briefs | {argument: missing})

        assert (code, printed) == (1, f"REFUSED: missing input: {name}\n")
        assert not chat.runs.exists()


# --- 8. The command `step` -------------------------------------------------------------------


def test_step_carries_a_whole_run_with_answers_on_standard_input_and_texts_in_the_output(
    chat: Chat,
) -> None:
    """Proof: The owner's rule says that messages do not travel as files on the side of the
    models: the answer arrives on standard input and the text to deliver is printed in the
    output. The code that carries it is `main` in `src/logic_agent_router/__main__.py`, which
    reads standard input and prints, and the functions `step` and `_advance` in
    `src/logic_agent_router/record.py`, which record the answer and return the next text.

    Logic: The test plays the shortest run to agreement. It hands every answer to `step` only as
    bytes on standard input and takes every text only from the printed output; it never opens a
    file of the run folder. For every step it reads the printed lines, and it checks that each
    text carries the answer that was typed in one step earlier, letter for letter.

    Justification: Without this test the commands could go back to naming files for the text and
    for the answer, and the chat would have to let models read and write files, which the owner
    ruled out. An answer could also be lost or altered between standard input and the next text.

    Expected result: The steps are numbered 1 to 5 and ask the Designer, the Logic Agent, the
    Audit Agent, the Designer and the Logic Agent, each with the model chosen for its position.
    Every output has only the lines RUN, STEP, POSITION, MODEL, AGENT and TEXT. The Logic Agent's
    text holds the Designer's proposal, the Audit Agent's text holds it too, the Designer's
    second text holds the approval and the Logic Agent's second text holds the confirmation.
    After the fifth answer the output says "STATUS: agreed" and "VERSION: 1".
    """
    played = play(chat, SHORTEST_RUN)
    turns = played.turns

    assert [turn.position for turn in turns] == ["designer", "logic", "audit", "designer", "logic"]
    for number, turn in enumerate(turns, start=1):
        open_step = fields(turn.printed)
        assert list(open_step) == OPEN_STEP_LINES
        assert open_step["STEP"] == str(number)
        assert open_step["MODEL"] == MODELS[turn.position]
    assert DRAFT in turns[1].text
    assert DRAFT in turns[2].text
    assert APPROVE_1 in turns[3].text
    assert CONFIRM_1 in turns[4].text
    closing = fields(played.closing)
    assert (closing["STATUS"], closing["VERSION"]) == ("agreed", "1")


def test_step_keeps_one_agent_for_each_position_and_one_position_for_each_agent(
    chat: Chat,
) -> None:
    """Proof: The owner's rule says that `step` keeps one agent per position for the whole run
    and refuses one agent on two positions. The code that carries it is the pair of checks on
    the recorded agents in the function `step` in `src/logic_agent_router/record.py`.

    Logic: The Designer's first answer comes from the agent "agent-d". At the Logic Agent's step
    the test offers an answer under the same agent name, which would put one agent on two
    positions. Later, at the Designer's second step, it offers an answer under a new agent name,
    which would put two agents on one position. After each refusal the test compares every file
    of the run folder with its state before, and then gives the answer under the right name.

    Justification: Without this test one model conversation could both propose and judge, or the
    Designer could be replaced in the middle of a run by an agent that never saw the earlier
    texts, and the record would still look like a run of three separate agents.

    Expected result: Both wrong answers end with the exit code 1 and a line that starts with
    "REFUSED:" and names the agent that holds the position or the agent that already holds
    another one. No file of the run folder changes. The output for the Designer's second step
    names "agent-d" as its agent, and the answers under the right names are accepted.
    """
    code, printed = chat.start()
    run = Path(fields(printed)["RUN"])
    give(chat, run, ("designer", DRAFT))

    before = files_of(run)
    code, printed = chat.step(run, "agent-d", REPORT_CLEAN.encode("utf-8"))
    assert (code, printed) == (1, "REFUSED: agent agent-d holds another position in this run\n")
    assert files_of(run) == before

    printed = give(chat, run, ("logic", REPORT_CLEAN), ("audit", APPROVE_1))
    assert (fields(printed)["POSITION"], fields(printed)["AGENT"]) == ("designer", "agent-d")

    before = files_of(run)
    code, printed = chat.step(run, "agent-x", CONFIRM_1.encode("utf-8"))
    assert (code, printed) == (1, "REFUSED: designer is agent agent-d in this run\n")
    assert files_of(run) == before

    printed = give(chat, run, ("designer", CONFIRM_1))
    assert (fields(printed)["POSITION"], fields(printed)["AGENT"]) == ("logic", "agent-l")


def test_step_refuses_an_empty_answer_and_the_step_stays_open(chat: Chat) -> None:
    """Proof: The owner's rule says that the answer arrives on standard input, so a call that
    names an agent but brings no answer has nothing to record. The code that carries it is the
    check for an empty answer in the function `step` in `src/logic_agent_router/record.py`.

    Logic: The test names the Designer's agent and sends first nothing at all and then only
    blanks and line ends on standard input. After each call it compares every file of the run
    folder with its state before. Then it sends a real proposal, to see that the step was still
    open and that the agent was not bound to the position by the empty calls.

    Justification: Without this test an empty answer could be recorded as the Designer's
    proposal, for example when the chat forgets to pipe the answer in, and the run would go on
    with a message nobody wrote.

    Expected result: Both empty calls end with the exit code 1 and print "REFUSED: no answer on
    standard input". No file of the run folder changes. The real proposal is then accepted as the
    answer to step 1 and the next output asks the Logic Agent in step 2.
    """
    code, printed = chat.start()
    run = Path(fields(printed)["RUN"])
    before = files_of(run)

    for nothing in (b"", b" \r\n\t\r\n"):
        code, printed = chat.step(run, "agent-d", nothing)

        assert (code, printed) == (1, "REFUSED: no answer on standard input\n")
        assert files_of(run) == before

    printed = give(chat, run, ("designer", DRAFT))
    assert (fields(printed)["STEP"], fields(printed)["POSITION"]) == ("2", "logic")


def test_step_without_an_agent_name_reads_nothing_and_shows_the_open_step_again(
    chat: Chat,
) -> None:
    """Proof: The owner's rule says that the answer arrives on standard input, and an answer
    always belongs to the agent that wrote it. The README of the project adds that without
    `--agent-id` the command reads nothing and prints the open step again. The code that carries
    it is the line of `main` in `src/logic_agent_router/__main__.py` that reads standard input
    only when an agent is named, and the branch of `step` in `src/logic_agent_router/record.py`
    that only shows the open step.

    Logic: The test calls `step` without naming an agent and gives it a standard input that
    fails the test the moment anything reads from it. It compares the output with the output of
    `start` and every file of the run folder with its state before.

    Justification: The three first tests of `step` always name an agent. Without this test the
    command could wait for input when the chat only asks where the run stands, or record an
    answer that belongs to no agent, and the record could no longer say who wrote what.

    Expected result: The call ends with the exit code 0 and prints exactly the open step that
    `start` printed: step 1 for the Designer. Standard input is not read and no file of the run
    folder changes.
    """
    code, open_step = chat.start()
    run = Path(fields(open_step)["RUN"])
    before = files_of(run)

    assert chat.step(run, agent=None, answer=None) == (0, open_step)
    assert files_of(run) == before
    assert (fields(open_step)["STEP"], fields(open_step)["POSITION"]) == ("1", "designer")


def test_step_takes_an_answer_as_a_windows_console_sends_it(chat: Chat) -> None:
    """Proof: The owner's rule says that the answer arrives on standard input and that the text
    to deliver is printed in the output. On Windows a pipe may put a byte order mark, which is an
    invisible sign, before the answer and may end every line with two characters instead of one.
    The owner's texts also hold Polish letters. The
    code that carries it is the reading of standard input and the function `_print` in
    `src/logic_agent_router/__main__.py`, and the line of `step` in
    `src/logic_agent_router/record.py` that brings the line ends to one form.

    Logic: The test sends a correct proposal with Polish letters as bytes in the coding UTF-8,
    with a byte order mark in front and with Windows line ends. It reads the next step and looks
    for the proposal in the printed text. Then it asks for the open step again, which replays the
    run from the record and compares every answer with its checksum.

    Justification: The three first tests of `step` send only plain bytes with simple line ends.
    Without this test the mark could make a correct proposal look as if it had words before
    PROOF, the line ends could make the record fail its own checksum at the next command, or the
    Polish letters could come out as question marks.

    Expected result: The answer is accepted with the exit code 0. The next step asks the Logic
    Agent, and its text holds the proposal with every Polish letter and with simple line ends.
    Asking for the open step again ends with the exit code 0 and prints the same step.
    """
    draft = message("Dziennik pokazuje, że jedna próba wystarczyła: zażółć gęślą jaźń.", "Spokój.")
    sent = b"\xef\xbb\xbf" + draft.replace("\n", "\r\n").encode("utf-8")
    code, printed = chat.start()
    run = Path(fields(printed)["RUN"])

    code, printed = chat.step(run, "agent-d", sent)

    assert code == 0, printed
    assert (fields(printed)["STEP"], fields(printed)["POSITION"]) == ("2", "logic")
    assert draft in fields(printed)["TEXT"]
    assert chat.step(run) == (0, printed)


# --- 9. Result and record --------------------------------------------------------------------


def test_result_holds_the_agreed_proposal_unchanged(chat: Chat) -> None:
    """Proof: The owner's rule says that the file `result.md` holds the agreed proposal
    unchanged. The code that carries it is the end of the function `_advance` in
    `src/logic_agent_router/record.py`, which writes the agreed proposal of the router's outcome
    into the file and prints its path.

    Logic: The run has two versions: the Audit Agent objects to the first proposal and approves
    the second, which the Designer confirms. The second proposal is typed in with Polish letters.
    The test compares the bytes of `result.md` with the bytes that were typed in as the second
    proposal, and reads the closing lines of the output.

    Justification: Without this test the result could be the first proposal instead of the agreed
    one, the confirmation instead of the proposal, or a re-coded text with broken letters, and
    the chat would hand the user something the agents did not agree on.

    Expected result: The output says "STATUS: agreed" and "VERSION: 2" and names the path of
    `result.md` in the run folder. The file holds exactly the bytes of the second proposal.
    """
    second = message("Dziennik pokazuje, że jedna próba wystarczyła: zażółć gęślą jaźń.", "None.")

    played = play(
        chat,
        {
            "designer": [DRAFT, second, CONFIRM_2],
            "logic": [REPORT_CLEAN, REPORT_CLEAN, REPORT_CLEAN, REPORT_CLEAN],
            "audit": [OBJECTION, APPROVE_2],
        },
    )

    closing = fields(played.closing)
    assert list(closing) == ["RUN", "STATUS", "VERSION", "RESULT"]
    assert (closing["STATUS"], closing["VERSION"]) == ("agreed", "2")
    assert Path(closing["RESULT"]) == played.run / "result.md"
    assert (played.run / "result.md").read_bytes() == second.encode("utf-8")


def test_result_does_not_exist_before_agreement(chat: Chat) -> None:
    """Proof: The owner's rule says that `result.md` exists only after agreement. The code that
    carries it is the function `_advance` in `src/logic_agent_router/record.py`, which writes
    the file only when the router's run returns an outcome and not while a step is still open.

    Logic: The run takes the long way: a proposal that the Logic Agent rejects, an objection of
    the Audit Agent, a second proposal, an approval and a confirmation that the Logic Agent
    rejects once. Before every one of the thirteen answers the test looks whether `result.md`
    exists. The moments that matter most are those after the approval and after the rejected
    confirmation, when two of the three conditions of agreement are already met.

    Justification: Without this test the file could appear as soon as a proposal passes the
    Logic Agent or as soon as the Audit Agent approves, and a chat that looks for the file would
    return a result that was never confirmed.

    Expected result: At none of the thirteen open steps does `result.md` exist, and the record says
    that the run is open. After the last answer the file exists and the record says that the run
    is agreed.
    """
    seen: list[tuple[bool, object]] = []

    played = play(
        chat,
        {
            "designer": [message("It always works.", "None."), DRAFT, SECOND, CONFIRM_2, CONFIRM_2],
            "logic": [
                REPORT_FAILED,
                REPORT_CLEAN,
                REPORT_CLEAN,
                REPORT_CLEAN,
                REPORT_FAILED,
                REPORT_CLEAN,
            ],
            "audit": [OBJECTION, APPROVE_2],
        },
        at_each_open_step=lambda run: seen.append(
            ((run / "result.md").exists(), record(run)["state"])
        ),
    )

    assert seen == [(False, "open")] * 13
    assert (played.run / "result.md").is_file()
    assert record(played.run)["state"] == "agreed"


def test_record_holds_every_text_and_every_answer_of_the_run(chat: Chat) -> None:
    """Proof: The owner's rule says that the script itself writes the whole record of the run,
    the texts, the answers and the file `run.json`, for audit. The code that carries it is the
    function `start`, the function `step` and the method `_Run.answer` in
    `src/logic_agent_router/record.py`.

    Logic: The test plays the shortest run and writes nothing into the run folder itself. Then it
    reads the folder: the three texts given to `start`, one file for every text the commands
    printed, one file for every answer typed in, and `run.json`. It compares each file with what
    passed through standard input and the output, and each entry of `run.json` with the models,
    the agents and the answers of the run.

    Justification: Without this test a text or an answer could be missing from the record or
    differ from what the agents really got and wrote, and an audit of the run would rest on a
    record that does not show the run.

    Expected result: The folder holds the task, the start question and the user's answer as
    given. For each of the five steps it holds the printed text and the typed answer, letter for
    letter. `run.json` names the three models, the agent of each position, the state "agreed",
    version 1, the time of the start, and for each step its number, position, agent, the time of
    the answer and the checksum (SHA-256) of its answer.
    """
    played = play(chat, SHORTEST_RUN)
    run = played.run

    assert (run / "task.md").read_text(encoding="utf-8") == TASK
    assert (run / "start-question.md").read_text(encoding="utf-8") == START_QUESTION
    assert (run / "start-answer.md").read_text(encoding="utf-8") == START_ANSWER
    for number, turn in enumerate(played.turns, start=1):
        name = f"{number:03d}-{turn.position}"
        assert (run / "steps" / f"{name}-in.md").read_text(encoding="utf-8") == turn.text
        assert (run / "steps" / f"{name}-out.md").read_text(encoding="utf-8") == turn.answer
    assert len(list((run / "steps").iterdir())) == 10
    written = record(run)
    assert written["models"] == MODELS
    assert written["agents"] == AGENTS
    assert (written["state"], written["version"], written["open"]) == ("agreed", 1, None)
    steps = written["steps"]
    assert isinstance(steps, list)
    for moment in [written["started"], *[s["answered"] for s in steps]]:
        assert datetime.fromisoformat(str(moment)).tzinfo is not None
    assert [(s["number"], s["position"], s["agent"], s["sha256"]) for s in steps] == [
        (
            number,
            turn.position,
            AGENTS[turn.position],
            hashlib.sha256(turn.answer.encode("utf-8")).hexdigest(),
        )
        for number, turn in enumerate(played.turns, start=1)
    ]
