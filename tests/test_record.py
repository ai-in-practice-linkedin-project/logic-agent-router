"""Tests of the commands that let the router script carry a run from a chat session.

`start` opens a run and prints the first text to deliver. `step` takes one answer on standard
input and prints the next text. `next` adds the following point of the task to the run. Here the
commands are called the way a terminal calls them, with arguments, with bytes on standard input
and with the printed output read back. Every run lives in a temporary folder; no model and no
network is used.

Words used below. Standard input is the stream through which a command gets what is typed or piped
into it. A command ends with a number, its exit code: 0 for success, 1 for a refusal, 2 for a wrong
command line. A JSON object is a text in braces that names values, here the texts of `start`. The
data folder holds everything the script writes, in two files for all runs. The file of
conversations has one line for every text and every answer; the record of a run is its lines
there, each of which names the run. The register has one line for each start and each agreement.
Both files only grow: a line is added at the end and nothing is rewritten. To replay a run means
that a command goes through it again from the first step with the recorded answers. A checksum,
here SHA-256, is a short number computed from a text; it changes when the text changes.

Every test describes itself in four parts. Proof says where the demand comes from. Logic says what
the test does and why that checks the rule. Justification says what could break unnoticed without
the test. Expected result says what must come out.
"""

import hashlib
import io
import json
import subprocess
import sys
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from datetime import datetime
from functools import partial
from pathlib import Path
from typing import Any

import pytest

from logic_agent_router.__main__ import main
from logic_agent_router.protect import restrict
from logic_agent_router.record import RecordError, _append, next_point, start, step

DEFINITION_FILE = Path(__file__).parent / "fixtures" / "definition_stub.md"
TASK = "Choose a retry policy for the nightly job."
SECOND_TASK = "Choose who is told when the nightly job fails twice."
START_QUESTION = "A split into points? Which model for each agent? Sources from the web?"
START_ANSWER = "Two points. The model of this conversation for all three agents. No sources."
MODELS = {"designer": "model-for-designer", "logic": "model-for-logic", "audit": "model-for-audit"}
AGENTS = {"designer": "agent-d", "logic": "agent-l", "audit": "agent-a", "research": "agent-r"}
SOURCES = (
    "1. https://example.org/retries - Retry guidance, Example Standards Body, 2025. It says "
    "that a retry needs an upper limit. It covers the limit of retries.\n"
)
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
JUSTIFICATION = "JUSTIFICATION: The limit of retries was compared with the failures in the log.\n"
APPROVE_1 = message("The proposal names its limit of retries.", "APPROVE v1") + JUSTIFICATION
APPROVE_2 = message("The proposal names its limit of retries.", "APPROVE v2") + JUSTIFICATION
CONFIRM_1 = message("The approved text is the text that was proposed.", "CONFIRM v1")
CONFIRM_2 = message("The approved text is the text that was proposed.", "CONFIRM v2")


class UnreadableInput(io.BytesIO):
    """A standard input that fails the test as soon as the command reads from it."""

    def read(self, size: int | None = -1) -> bytes:
        raise AssertionError("the command read standard input")


@dataclass
class Chat:
    """Plays the chat session: calls the commands and reads what they print."""

    folder: Path
    monkeypatch: pytest.MonkeyPatch
    capsys: pytest.CaptureFixture[str]
    data: Path = field(init=False)
    _started: int = 0

    def __post_init__(self) -> None:
        self.data = self.folder / "data-0"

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

    def start(
        self,
        changes: Mapping[str, str | None] | None = None,
        texts: Mapping[str, object] | None = None,
        *,
        stdin: bytes | None = None,
        same_data: bool = False,
    ) -> tuple[int, str]:
        """Call `start` with every input.

        `changes` replace single arguments, and `texts` replace single texts of the JSON object on
        standard input; None leaves one out. `stdin` replaces the whole standard input. Every call
        gets a data folder of its own inside the temporary folder, unless `same_data` keeps the
        folder of the call before.
        """
        if not same_data:
            self._started += 1
            self.data = self.folder / f"data-{self._started}"
        self.monkeypatch.setattr(
            "logic_agent_router.__main__.start",
            partial(start, data=self.data, definition_path=DEFINITION_FILE),
        )
        arguments: dict[str, str | None] = {
            "--sources": "no",
            "--designer-model": MODELS["designer"],
            "--logic-model": MODELS["logic"],
            "--audit-model": MODELS["audit"],
        }
        arguments.update(changes or {})
        given: dict[str, object] = {
            "task": TASK,
            "start_question": START_QUESTION,
            "start_answer": START_ANSWER,
        }
        given.update(texts or {})
        given = {name: text for name, text in given.items() if text is not None}
        line = ["start"]
        for name, value in arguments.items():
            if value is not None:
                line += [name, value]
        return self.command(line, json.dumps(given).encode("utf-8") if stdin is None else stdin)

    def next_point(self, run: str, texts: Mapping[str, object] | None = None) -> tuple[int, str]:
        """Call `next` for the run, with the texts as the JSON object on standard input."""
        self.monkeypatch.setattr(
            "logic_agent_router.__main__.next_point",
            partial(next_point, data=self.data, definition_path=DEFINITION_FILE),
        )
        given = {"task": SECOND_TASK} if texts is None else dict(texts)
        return self.command(["next", "--run", run], json.dumps(given).encode("utf-8"))

    def step(
        self, run: str, agent: str | None = None, answer: bytes | None = b""
    ) -> tuple[int, str]:
        """Call `step` for the run, with `answer` as the bytes on standard input."""
        self.monkeypatch.setattr(
            "logic_agent_router.__main__.step",
            partial(step, data=self.data, definition_path=DEFINITION_FILE),
        )
        line = ["step", "--run", run]
        if agent is not None:
            line += ["--agent-id", agent]
        return self.command(line, answer)


@pytest.fixture
def chat(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> Chat:
    return Chat(tmp_path, monkeypatch, capsys)


def fields(printed: str) -> dict[str, str]:
    """The named lines of a command's output.

    `TEXT`, or `RESULT` after agreement, is everything after the line of that name.
    """
    body = printed.removesuffix("\n")
    for marker in ("TEXT", "RESULT"):
        head, found, text = body.partition(f"\n{marker}:\n")
        if found:
            return dict(line.split(": ", 1) for line in head.splitlines()) | {marker: text}
    return dict(line.split(": ", 1) for line in body.splitlines())


@dataclass(frozen=True)
class Turn:
    """One open step of a run: who was asked, with which text, and what was answered."""

    printed: str
    position: str
    text: str
    answer: str


@dataclass(frozen=True)
class Played:
    run: str
    turns: list[Turn]
    closing: str


def play(
    chat: Chat,
    answers: Mapping[str, list[str]],
    at_each_open_step: Callable[[str], None] = lambda run: None,
    *,
    sources: str = "no",
) -> Played:
    """Start a run and answer every open step from `answers` until the run is agreed."""
    left = {position: list(texts) for position, texts in answers.items()}
    code, printed = chat.start({"--sources": sources})
    assert code == 0, printed
    run = fields(printed)["RUN"]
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


def give(chat: Chat, run: str, *answers: tuple[str, str]) -> str:
    """Give the answers, each as (position, text), to the open steps; return the last output."""
    printed = ""
    for position, text in answers:
        code, printed = chat.step(run, AGENTS[position], text.encode("utf-8"))
        assert code == 0, printed
    return printed


def record(chat: Chat, run: str) -> list[dict[str, Any]]:
    """The lines of one run in the shared file of conversations, in order."""
    return [line for line in lines(chat.data / "conversations.jsonl") if line["run"] == run]


def lines(path: Path) -> list[dict[str, Any]]:
    """Every line of the file of conversations or of the register, in order."""
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]


def events(entries: list[dict[str, Any]]) -> list[str]:
    return [entry["event"] for entry in entries]


def files_of(folder: Path) -> dict[str, bytes]:
    """Every file of the folder with its bytes."""
    return {
        path.relative_to(folder).as_posix(): path.read_bytes()
        for path in sorted(folder.rglob("*"))
        if path.is_file()
    }


def checksum(content: bytes) -> str:
    return hashlib.sha256(content).hexdigest()


SHORTEST_RUN = {
    "designer": [DRAFT, CONFIRM_1],
    "logic": [REPORT_CLEAN, REPORT_CLEAN, REPORT_CLEAN],
    "audit": [APPROVE_1],
}


# --- 7. The command `start` ------------------------------------------------------------------


def test_start_with_every_input_opens_the_run_and_prints_the_first_text(chat: Chat) -> None:
    """Proof: The owner's rule says that a run from a chat begins with the command `start`, which
    needs the task, the question put to the user, the user's answer, a model for each of the
    three positions and the answer whether sources are looked for on the web, and that the text
    to deliver is printed in the output.
    The code that carries it is the function `start` in `src/logic_agent_router/record.py`,
    called by `main` in `src/logic_agent_router/__main__.py`.

    Logic: The test calls `start` with every input and the answer "no" for sources. It reads the
    exit code and the printed lines. Without a search the first step is the Designer's first
    proposal, so the
    output must name the Designer, the model chosen for the Designer and no agent yet, and it
    must carry the whole text for the Designer, which holds the task.

    Justification: Without this test `start` could accept the inputs and print nothing usable,
    name the wrong position or model, or print only the name of a file, and the chat would have
    nothing to deliver.

    Expected result: The exit code is 0. The output has the lines RUN, STEP, POSITION, MODEL and
    AGENT and then TEXT, with step 1, position "designer", the Designer's model and the agent
    "NEW". The text holds the task and ends the output with one added line break. The record of
    the run lies in the temporary data folder and its first line says that no sources are
    looked for.
    """
    code, printed = chat.start()
    open_step = fields(printed)

    assert code == 0
    assert list(open_step) == OPEN_STEP_LINES
    assert (open_step["STEP"], open_step["POSITION"]) == ("1", "designer")
    assert (open_step["MODEL"], open_step["AGENT"]) == (MODELS["designer"], "NEW")
    assert TASK in open_step["TEXT"]
    assert printed.endswith("\nTEXT:\n" + open_step["TEXT"] + "\n")
    head = record(chat, open_step["RUN"])[0]
    assert (head["sources"], head["searcher"]) == (False, None)


def test_start_refuses_when_a_required_input_is_missing_and_creates_nothing(chat: Chat) -> None:
    """Proof: The owner's rule says that `start` refuses without the task, without the question
    put to the user before the run, without the user's answer, or without a model for each of the
    three positions. The code that carries it is the function `start` in
    `src/logic_agent_router/record.py` with its helper `_filled`; `main` in
    `src/logic_agent_router/__main__.py` turns the refusal into a printed line and an exit code.

    Logic: The test calls `start` nine times. Each call is complete except for one input: a text
    that is left out of the JSON object or holds only blanks, for each of the three texts, and a
    model name that is empty or holds only blanks, for each of the three positions. After every
    call the test reads the exit code, the output and the data folder.

    Justification: Without this test a run could begin without the user's decision about the
    split and the models, or with a position that has no model, and the record would later show
    a run that the user never agreed to in this form.

    Expected result: Every call ends with the exit code 1 and prints exactly one line that starts
    with "REFUSED: missing input:" and names the missing input. After every call the data folder
    still does not exist, so neither a line of a record nor a line of the register was written.
    """
    blank = " \n\t\n"
    cases: list[tuple[dict[str, str | None], dict[str, object], str]] = [
        ({}, {"task": None}, "the task"),
        ({}, {"task": blank}, "the task"),
        ({}, {"start_question": None}, "the start question"),
        ({}, {"start_question": blank}, "the start question"),
        ({}, {"start_answer": None}, "the answer to the start question"),
        ({}, {"start_answer": blank}, "the answer to the start question"),
        ({"--designer-model": ""}, {}, "the model for designer"),
        ({"--logic-model": " "}, {}, "the model for logic"),
        ({"--audit-model": "\t"}, {}, "the model for audit"),
    ]

    for changes, texts, name in cases:
        code, printed = chat.start(changes, texts)

        assert (code, printed) == (1, f"REFUSED: missing input: {name}\n"), (changes, texts)
        assert not chat.data.exists(), (changes, texts)


def test_start_refuses_a_command_line_that_leaves_a_required_argument_out(chat: Chat) -> None:
    """Proof: The owner's rule says that `start` refuses without a model for each position or
    without the answer whether sources are looked for on the web. On the command line an input
    can also be absent because its argument is not written at all. The code that carries it is
    the list of required arguments of the command `start` in `main` in
    `src/logic_agent_router/__main__.py`.

    Logic: The test calls `start` four times and leaves out a different one of the four required
    arguments each time: the answer about sources and the three models. A fifth call gives an
    answer about sources that is neither "yes" nor "no". It reads the exit code, the output and
    the data folder.

    Justification: The three first tests of `start` always write every argument and only empty
    the value behind it. Without this test an argument could be made optional, and a run could
    begin with a default model or with a search that the user never chose.

    Expected result: Every call ends with the exit code 2, which is the code of the command line
    for wrong usage, prints no step in its output and creates no data folder.
    """
    required = ["--sources", "--designer-model", "--logic-model", "--audit-model"]

    for changes in [{name: None} for name in required] + [{"--sources": "maybe"}]:
        code, printed = chat.start(changes)

        assert (code, printed) == (2, ""), changes
        assert not chat.data.exists(), changes


def test_start_takes_its_texts_only_as_one_json_object_on_standard_input(chat: Chat) -> None:
    """Proof: The owner's rule says that communication by files is removed from the router
    script, so `start` gets the task, the question and the user's answer on standard input and
    not as files. The code that carries it is the helper `_texts` in
    `src/logic_agent_router/__main__.py`, which reads one JSON object, and the first checks of
    the function `start` in `src/logic_agent_router/record.py`.

    Logic: The test first shows that the command line no longer knows an argument that names a
    file. Then it calls `start` with a standard input that is not the expected object: nothing at
    all, a plain sentence, a JSON list, an object with a name that the command does not know, and
    an object whose task is a number instead of a text.

    Justification: Without this test the command could go back to reading files, could read a
    half-understood input as an empty task, or could silently drop a text whose name was mistyped,
    for example a brief, and the run would start with other texts than the chat gave.

    Expected result: The call with `--task-file` ends with the exit code 2. The three inputs that
    are no JSON object end with the exit code 1 and the line "REFUSED: standard input is not a
    JSON object". The unknown name ends with "REFUSED: unknown input: designer-brief" and the
    number with "REFUSED: missing input: the task". No call creates the data folder.
    """
    code, printed = chat.start({"--task-file": "task.md"})
    assert (code, printed) == (2, "")
    assert not chat.data.exists()

    complete = {"task": TASK, "start_question": START_QUESTION, "start_answer": START_ANSWER}
    cases = [
        (b"", "standard input is not a JSON object"),
        (b"Choose a retry policy.", "standard input is not a JSON object"),
        (b'["task", "start_question", "start_answer"]', "standard input is not a JSON object"),
        (json.dumps(complete | {"designer-brief": "x"}).encode(), "unknown input: designer-brief"),
        (json.dumps(complete | {"task": 7}).encode(), "missing input: the task"),
    ]

    for stdin, refusal in cases:
        code, printed = chat.start(stdin=stdin)

        assert (code, printed) == (1, f"REFUSED: {refusal}\n"), stdin
        assert not chat.data.exists(), stdin


def test_start_takes_an_optional_brief_for_the_designer_and_for_the_audit_agent(
    chat: Chat,
) -> None:
    """Proof: The owner's rule says that the Designer and the Audit Agent get an optional brief
    of the run, put before their input unchanged, and that the script writes the whole record.
    For a run from a chat the briefs come in through `start`. The code that carries it is the two
    optional texts of `start` in `src/logic_agent_router/record.py` and the function `_replay` in
    the same file, which reads the recorded briefs for every replay.

    Logic: The test calls `start` with a brief for each of the two agents and plays the first
    three steps. It reads the text for the Designer, for the Logic Agent and for the Audit Agent,
    and the first line of the run's record. Then it calls `start` with a brief that holds only
    blanks, once for each agent.

    Justification: The three first tests of `start` give no brief. Without this test the command
    could ignore a brief, hand the Designer's brief to the Audit Agent, or start a run although
    a brief that was named is empty, and the agents would work in other roles than the user set.

    Expected result: The Designer's text starts with the heading "=== YOUR BRIEF ===" and the
    Designer's brief and holds the task. The Logic Agent's text holds no brief. The Audit Agent's
    text starts with the heading and the Audit Agent's brief and does not hold the Designer's
    brief. Both briefs stand in the first line of the run's record as given. Each call with an
    empty brief ends with the exit code 1, names the missing brief after "REFUSED: missing
    input:" and creates nothing.
    """
    designer_brief = "A tax adviser who checks every figure.\n"
    audit_brief = "A court clerk who reads every word.\n"
    briefs: dict[str, object] = {"designer_brief": designer_brief, "audit_brief": audit_brief}

    code, printed = chat.start(texts=briefs)
    run = fields(printed)["RUN"]
    for_designer = fields(printed)["TEXT"]
    for_logic = fields(give(chat, run, ("designer", DRAFT)))["TEXT"]
    for_audit = fields(give(chat, run, ("logic", REPORT_CLEAN)))["TEXT"]

    assert for_designer.startswith(f"=== YOUR BRIEF ===\n{designer_brief}\n\n")
    assert TASK in for_designer
    assert "YOUR BRIEF" not in for_logic
    assert for_audit.startswith(f"=== YOUR BRIEF ===\n{audit_brief}\n\n")
    assert designer_brief not in for_audit
    head = record(chat, run)[0]
    assert (head["designer_brief"], head["audit_brief"]) == (designer_brief, audit_brief)

    for key, name in (
        ("designer_brief", "the Designer brief"),
        ("audit_brief", "the Audit Agent brief"),
    ):
        code, printed = chat.start(texts=briefs | {key: " \n"})

        assert (code, printed) == (1, f"REFUSED: missing input: {name}\n")
        assert not chat.data.exists()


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
    file of the data folder. For every step it reads the printed lines, and it checks that each
    text carries the answer that was typed in one step earlier, letter for letter.

    Justification: Without this test the commands could go back to naming files for the text and
    for the answer, and the chat would have to let models read and write files, which the owner
    ruled out. An answer could also be lost or altered between standard input and the next text.

    Expected result: The steps are numbered 1 to 6 and ask the Designer, the Logic Agent, the
    Audit Agent, the Logic Agent, the Designer and the Logic Agent, each with the model chosen
    for its position. Every output has only the lines RUN, STEP, POSITION, MODEL, AGENT and
    TEXT. The Logic Agent's first text holds the Designer's proposal, the Audit Agent's text
    holds it too, the Logic Agent's second text and the Designer's second text hold the
    approval, and the Logic Agent's third text holds the confirmation. After the sixth answer
    the output says "STATUS: agreed" and "VERSION: 1".
    """
    played = play(chat, SHORTEST_RUN)
    turns = played.turns

    assert [turn.position for turn in turns] == [
        *["designer", "logic", "audit"],
        *["logic", "designer", "logic"],
    ]
    for number, turn in enumerate(turns, start=1):
        open_step = fields(turn.printed)
        assert list(open_step) == OPEN_STEP_LINES
        assert open_step["STEP"] == str(number)
        assert open_step["MODEL"] == MODELS[turn.position]
    assert DRAFT in turns[1].text
    assert DRAFT in turns[2].text
    assert APPROVE_1 in turns[3].text
    assert APPROVE_1 in turns[4].text
    assert CONFIRM_1 in turns[5].text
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
    of the data folder with its state before, and then gives the answer under the right name.

    Justification: Without this test one model conversation could both propose and judge, or the
    Designer could be replaced in the middle of a run by an agent that never saw the earlier
    texts, and the record would still look like a run of three separate agents.

    Expected result: Both wrong answers end with the exit code 1 and a line that starts with
    "REFUSED:" and names the agent that holds the position or the agent that already holds
    another one. No file of the data folder changes. The output for the Designer's second step
    names "agent-d" as its agent, and the answers under the right names are accepted.
    """
    code, printed = chat.start()
    run = fields(printed)["RUN"]
    give(chat, run, ("designer", DRAFT))

    before = files_of(chat.data)
    code, printed = chat.step(run, "agent-d", REPORT_CLEAN.encode("utf-8"))
    assert (code, printed) == (1, "REFUSED: agent agent-d holds another position in this run\n")
    assert files_of(chat.data) == before

    printed = give(
        chat, run, ("logic", REPORT_CLEAN), ("audit", APPROVE_1), ("logic", REPORT_CLEAN)
    )
    assert (fields(printed)["POSITION"], fields(printed)["AGENT"]) == ("designer", "agent-d")

    before = files_of(chat.data)
    code, printed = chat.step(run, "agent-x", CONFIRM_1.encode("utf-8"))
    assert (code, printed) == (1, "REFUSED: designer is agent agent-d in this run\n")
    assert files_of(chat.data) == before

    printed = give(chat, run, ("designer", CONFIRM_1))
    assert (fields(printed)["POSITION"], fields(printed)["AGENT"]) == ("logic", "agent-l")


def test_step_refuses_an_empty_answer_and_the_step_stays_open(chat: Chat) -> None:
    """Proof: The owner's rule says that the answer arrives on standard input, so a call that
    names an agent but brings no answer has nothing to record. The code that carries it is the
    check for an empty answer in the function `step` in `src/logic_agent_router/record.py`.

    Logic: The test names the Designer's agent and sends first nothing at all and then only
    blanks and line ends on standard input. After each call it compares every file of the data
    folder with its state before. Then it sends a real proposal, to see that the step was still
    open and that the agent was not bound to the position by the empty calls.

    Justification: Without this test an empty answer could be recorded as the Designer's
    proposal, for example when the chat forgets to pipe the answer in, and the run would go on
    with a message nobody wrote.

    Expected result: Both empty calls end with the exit code 1 and print "REFUSED: no answer on
    standard input". No file of the data folder changes. The real proposal is then accepted as
    the answer to step 1 and the next output asks the Logic Agent in step 2.
    """
    code, printed = chat.start()
    run = fields(printed)["RUN"]
    before = files_of(chat.data)

    for nothing in (b"", b" \r\n\t\r\n"):
        code, printed = chat.step(run, "agent-d", nothing)

        assert (code, printed) == (1, "REFUSED: no answer on standard input\n")
        assert files_of(chat.data) == before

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
    `start` and every file of the data folder with its state before.

    Justification: The three first tests of `step` always name an agent. Without this test the
    command could wait for input when the chat only asks where the run stands, or record an
    answer that belongs to no agent, and the record could no longer say who wrote what.

    Expected result: The call ends with the exit code 0 and prints exactly the open step that
    `start` printed: step 1 for the Designer. Standard input is not read and no file of the data
    folder changes.
    """
    code, open_step = chat.start()
    run = fields(open_step)["RUN"]
    before = files_of(chat.data)

    assert chat.step(run, agent=None, answer=None) == (0, open_step)
    assert files_of(chat.data) == before
    assert (fields(open_step)["STEP"], fields(open_step)["POSITION"]) == ("1", "designer")


def test_step_takes_an_answer_as_a_windows_console_sends_it(chat: Chat) -> None:
    """Proof: The owner's rule says that the answer arrives on standard input and that the text
    to deliver is printed in the output. On Windows a pipe may put a byte order mark, which is an
    invisible sign, before the answer and may end every line with two characters instead of one.
    The owner's texts also hold Polish letters. The code that carries it is the reading of
    standard input and the function `_print` in `src/logic_agent_router/__main__.py`, and the
    line of `step` in `src/logic_agent_router/record.py` that brings the line ends to one form.

    Logic: The test sends a correct proposal with Polish letters as bytes in the coding UTF-8,
    with a byte order mark in front and with Windows line ends. It reads the next step and looks
    for the proposal in the printed text. Then it asks for the open step again, which replays the
    run from the record.

    Justification: The three first tests of `step` send only plain bytes with simple line ends.
    Without this test the mark could make a correct proposal look as if it had words before
    PROOF, the doubled line ends could come back in the next text, or the Polish letters could
    come out as question marks.

    Expected result: The answer is accepted with the exit code 0. The next step asks the Logic
    Agent, and its text holds the proposal with every Polish letter and with simple line ends.
    Asking for the open step again ends with the exit code 0 and prints the same step.
    """
    draft = message("Dziennik pokazuje, że jedna próba wystarczyła: zażółć gęślą jaźń.", "Spokój.")
    sent = b"\xef\xbb\xbf" + draft.replace("\n", "\r\n").encode("utf-8")
    code, printed = chat.start()
    run = fields(printed)["RUN"]

    code, printed = chat.step(run, "agent-d", sent)

    assert code == 0, printed
    assert (fields(printed)["STEP"], fields(printed)["POSITION"]) == ("2", "logic")
    assert draft in fields(printed)["TEXT"]
    assert chat.step(run) == (0, printed)


# --- 9. Result and record --------------------------------------------------------------------


def test_result_is_the_agreed_proposal_unchanged_and_is_printed_not_filed(chat: Chat) -> None:
    """Proof: The owner's rule says that the result is the agreed proposal, unchanged, and that
    the run writes no pile of files: the result reaches the chat in the output of the command.
    The code that carries it is the end of the function `_advance` in
    `src/logic_agent_router/record.py`, which adds the agreed proposal as the last line of the
    run's record, and the function `_closing`, which prints it.

    Logic: The run has two versions: the Audit Agent objects to the first proposal and approves
    the second, which the Designer confirms. The second proposal is typed in with Polish letters.
    The test compares the printed result and the last line of the run's record with the text that
    was typed in as the second proposal, asks for the state of the finished run once more, and
    lists the files of the data folder.

    Justification: Without this test the result could be the first proposal instead of the agreed
    one, the confirmation instead of the proposal, or a re-coded text with broken letters, and
    the chat would hand the user something the agents did not agree on. The command could also
    go back to writing the result into a file of its own and printing only a path.

    Expected result: The output has the lines RUN, STATUS and VERSION and then RESULT, says
    "STATUS: agreed" and "VERSION: 2", and after the line "RESULT:" it holds exactly the second
    proposal, followed by one added line break. The last line of the run's record holds the same
    text. Asking again prints the same output. The data folder holds two files: the register and
    the file of conversations.
    """
    second = message("Dziennik pokazuje, że jedna próba wystarczyła: zażółć gęślą jaźń.", "None.")

    played = play(
        chat,
        {
            "designer": [DRAFT, second, CONFIRM_2],
            "logic": [REPORT_CLEAN] * 5,
            "audit": [OBJECTION, APPROVE_2],
        },
    )

    closing = fields(played.closing)
    assert list(closing) == ["RUN", "STATUS", "VERSION", "RESULT"]
    assert (closing["STATUS"], closing["VERSION"]) == ("agreed", "2")
    assert played.closing.endswith("\nRESULT:\n" + second + "\n")
    last = record(chat, played.run)[-1]
    assert (last["event"], last["version"], last["result"]) == ("agreed", 2, second)
    assert chat.step(played.run) == (0, played.closing)
    assert sorted(files_of(chat.data)) == ["conversations.jsonl", "register.jsonl"]


def test_agreement_is_not_recorded_before_all_its_conditions_are_met(chat: Chat) -> None:
    """Proof: The owner's rule says that the result exists only after agreement: the Audit Agent
    approves, the approval passes the Logic Agent, the Designer confirms and the confirmation
    passes the Logic Agent. The code that
    carries it is the function `_advance` in `src/logic_agent_router/record.py`, which adds the
    line of agreement to the run's record and to the register only when the router's run returns
    an outcome and not while a step is still open.

    Logic: The run takes the long way: a proposal that the Logic Agent rejects, an objection of
    the Audit Agent, a second proposal, an approval and a confirmation that the Logic Agent
    rejects once. Before every one of the fourteen answers the test reads the run's record and
    the register. The moments that matter most are those after the approval and after the
    rejected confirmation, when all conditions of agreement but the last are already met.

    Justification: Without this test the agreement could be written as soon as a proposal passes
    the Logic Agent or as soon as the Audit Agent approves, and a chat or a reader of the
    register would take for agreed a result that was never confirmed.

    Expected result: At none of the fourteen open steps does the run's record hold a line of
    agreement, and the register holds only the line of the start. After the last answer the last
    line of the run's record is the agreement, and the register holds the start and the agreement.
    """
    seen: list[tuple[bool, list[str]]] = []

    played = play(
        chat,
        {
            "designer": [message("It always works.", "None."), DRAFT, SECOND, CONFIRM_2, CONFIRM_2],
            "logic": [
                REPORT_FAILED,
                REPORT_CLEAN,
                REPORT_CLEAN,
                REPORT_CLEAN,
                REPORT_CLEAN,
                REPORT_FAILED,
                REPORT_CLEAN,
            ],
            "audit": [OBJECTION, APPROVE_2],
        },
        at_each_open_step=lambda run: seen.append(
            ("agreed" in events(record(chat, run)), events(lines(chat.data / "register.jsonl")))
        ),
    )

    assert seen == [(False, ["start"])] * 14
    assert events(record(chat, played.run))[-1] == "agreed"
    assert events(lines(chat.data / "register.jsonl")) == ["start", "agreed"]


def test_record_holds_every_text_and_every_answer_of_the_run(chat: Chat) -> None:
    """Proof: The owner's rule says that the script itself writes the whole record of the run,
    for audit, that the record is added to and never rewritten, and that a run does not get files
    of its own: all runs share one file of conversations. The code that carries it is the
    function `start`, the function `step` and the method `_Run.answer` in
    `src/logic_agent_router/record.py`, which add one line each to that file.

    Logic: The test plays the shortest run and writes nothing into the data folder itself. Then
    it reads the run's record line by line: the first line with what was given to `start`, one line
    for every text the commands printed, one line for every answer typed in, and the line of
    agreement. It compares each line with what passed through standard input and the output.

    Justification: Without this test a text or an answer could be missing from the record or
    differ from what the agents really got and wrote, and an audit of the run would rest on a
    record that does not show the run.

    Expected result: The record has fourteen lines: the start, then for each of the six steps the
    printed text and the typed answer, letter for letter, and the agreement. The first line
    holds the task, the start question and the user's answer as given, the three models and the
    choice about sources. Every answer names its step and the position and agent it comes from. The
    agreement names version 1 and holds the agreed proposal. Every time carries its time zone.
    """
    played = play(chat, SHORTEST_RUN)
    entries = record(chat, played.run)
    head, last = entries[0], entries[-1]
    texts = [entry for entry in entries if entry["event"] == "text"]
    answers = [entry for entry in entries if entry["event"] == "answer"]

    assert [entry["event"] for entry in entries] == ["start", *["text", "answer"] * 6, "agreed"]
    assert (head["run"], head["sources"]) == (played.run, False)
    assert (head["task"], head["start_question"], head["start_answer"]) == (
        TASK,
        START_QUESTION,
        START_ANSWER,
    )
    assert head["models"] == MODELS
    numbered = list(enumerate(played.turns, start=1))
    assert [(entry["step"], entry["to"]["position"], entry["text"]) for entry in texts] == [
        (number, turn.position, turn.text) for number, turn in numbered
    ]
    assert [(entry["step"], entry["from"], entry["answer"]) for entry in answers] == [
        (number, {"position": turn.position, "agent": AGENTS[turn.position]}, turn.answer)
        for number, turn in numbered
    ]
    assert (last["version"], last["result"]) == (1, DRAFT)
    for moment in [head["time"], last["time"], *[entry["time"] for entry in answers]]:
        assert datetime.fromisoformat(moment).tzinfo is not None


def test_every_line_of_a_conversation_names_its_sender_its_addressee_and_k(chat: Chat) -> None:
    """Proof: The owner's rule on the file of conversations says that every line names the sender
    and the addressee, always and nothing else of that kind, each as an agent with its id and not
    as a script, so that the way of every statement can be followed line by line and a later
    auditor can examine the decisions of the Logic Agent and of the Audit Agent. The owner also
    decided that the line holds k, the attempt number, and that the script counts it and no
    agent reports it. The code that carries it is the function `_addressee` in
    `src/logic_agent_router/record.py`, which reads the addressee of an answer from the step
    that the router opens after it, the method `_Run.party`, and the loop of the function
    `Router._send` in `src/logic_agent_router/router.py`, which counts k and hands it on with
    every request.

    Logic: The run takes every way a statement can take. The Designer first answers without the
    required sections, then sends a proposal. The Logic Agent first sends a report without a
    verdict, then rejects the proposal, then passes the corrected one. The Audit Agent objects,
    the Designer sends a second proposal, the Audit Agent approves it, the Designer confirms and
    the Logic Agent passes the approval and the confirmation. The test reads the fourteen answer
    lines of the run and the fourteen lines of the texts and compares sender, addressee and k
    with the way the statement really took. No answer in this run names a k of its own.

    Justification: Without this test a line could name the wrong addressee, could say that an
    approval went directly to the Designer although it goes to the Logic Agent first, or could
    say that
    a rejected statement reached the other agent, and an audit of the conversations would judge
    the agents on ways their statements never took.

    Expected result: A statement of the Designer or of the Audit Agent goes to the Logic Agent.
    The approval does so as well. After a rejection the Logic Agent's report sends
    the statement back to its author, after a pass on to the other agent. An answer without the
    sections, a report without a verdict and the last report, after which comes the agreement,
    go to nobody. An agent that has not answered yet has no id in the line; from its first answer
    on its id is named. Every text names the position and the agent it is for. No line has
    another field of this kind. k is 1 in every line but two: the corrected proposal that
    follows the rejection, and the report on it, have k 2. The answer without the sections and
    the report without a verdict do not raise k, and the Audit Agent's statement starts at 1
    again.
    """

    def who(position: str, started: bool = True) -> dict[str, str | None]:
        return {"position": position, "agent": AGENTS[position] if started else None}

    played = play(
        chat,
        {
            "designer": ["No sections here.", message("It always works.", "None."), DRAFT]
            + [SECOND, CONFIRM_2],
            "logic": ["No verdict here.", REPORT_FAILED] + [REPORT_CLEAN] * 5,
            "audit": [OBJECTION, APPROVE_2],
        },
    )
    entries = record(chat, played.run)
    answers = [entry for entry in entries if entry["event"] == "answer"]
    texts = [entry for entry in entries if entry["event"] == "text"]

    assert [(entry["step"], entry["k"], entry["from"], entry["to"]) for entry in answers] == [
        (1, 1, who("designer"), None),
        (2, 1, who("designer"), who("logic", False)),
        (3, 1, who("logic"), None),
        (4, 1, who("logic"), who("designer")),
        (5, 2, who("designer"), who("logic")),
        (6, 2, who("logic"), who("audit", False)),
        (7, 1, who("audit"), who("logic")),
        (8, 1, who("logic"), who("designer")),
        (9, 1, who("designer"), who("logic")),
        (10, 1, who("logic"), who("audit")),
        (11, 1, who("audit"), who("logic")),
        (12, 1, who("logic"), who("designer")),
        (13, 1, who("designer"), who("logic")),
        (14, 1, who("logic"), None),
    ]
    fields_of_an_answer = ["run", "event", "step", "k", "time", "from", "to", "answer"]
    assert all(list(entry) == fields_of_an_answer for entry in answers)
    assert [entry["k"] for entry in texts] == [entry["k"] for entry in answers]
    assert [(entry["step"], entry["to"]) for entry in texts] == [
        (1, who("designer", False)),
        (2, who("designer")),
        (3, who("logic", False)),
        (4, who("logic")),
        (5, who("designer")),
        (6, who("logic")),
        (7, who("audit", False)),
        (8, who("logic")),
        (9, who("designer")),
        (10, who("logic")),
        (11, who("audit")),
        (12, who("logic")),
        (13, who("designer")),
        (14, who("logic")),
    ]
    assert all(list(entry) == ["run", "event", "step", "k", "to", "text"] for entry in texts)
    assert events(entries)[-1] == "agreed"


# --- 10. The shared register -----------------------------------------------------------------


def test_register_gets_a_line_for_the_start_that_leads_to_the_run_and_says_who_started_it(
    chat: Chat, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Proof: The owner's architectural decision (ADR-0007) says that the router keeps one shared
    register of all runs, so that it can be checked whether the router was really used and so
    that a run can be found in one collection; an entry names its run. The owner also decided
    that the start records who started the run, from where and with which versions. The code
    that carries it is the function `start` with its helpers `_context` and `_title` in
    `src/logic_agent_router/record.py`.

    Logic: The test gives the chat session a name through the variable that the Claude
    application sets, and starts a run whose task begins with an empty line. Then it reads the
    register, looks up the run that its one line names in the file of conversations, and compares
    what the line says with the run, with the folder the command was called from and with the
    definition file that was used.

    Justification: Without this test the register could name a run that has no record, could
    leave out the session, so that nobody could tell which chat started the
    run, or could name another definition of the Logic Agent than the one the run used.

    Expected result: The register has one line. It is a start and names the run, and the file of
    conversations holds the start of that run. Its title is the first line of the task
    that holds text. It names the session, the folder of the call, the choice about sources, the
    models,
    the name and the checksum of the definition file, and it has an entry for the repository of
    the call, the version of the router, the account and the computer. Its time carries a time
    zone.
    """
    monkeypatch.setenv("CLAUDE_CODE_SESSION_ID", "session-of-this-chat")

    code, printed = chat.start(texts={"task": "\n  Choose a retry policy.  \nKeep it short."})
    run = fields(printed)["RUN"]
    register = lines(chat.data / "register.jsonl")

    assert code == 0
    assert len(register) == 1
    entry = register[0]
    assert (entry["event"], entry["run"]) == ("start", run)
    assert events(record(chat, run)) == ["start", "text"]
    assert entry["title"] == "Choose a retry policy."
    assert (entry["session"], entry["folder"]) == ("session-of-this-chat", str(Path.cwd()))
    assert (entry["sources"], entry["searcher"], entry["models"]) == (False, None, MODELS)
    assert entry["definition"] == {
        "file": DEFINITION_FILE.name,
        "sha256": checksum(DEFINITION_FILE.read_bytes()),
    }
    assert {"repository", "router", "account", "host"} <= set(entry)
    assert datetime.fromisoformat(entry["time"]).tzinfo is not None


def test_register_gets_a_line_for_the_agreement_with_the_checksum_of_the_record(
    chat: Chat,
) -> None:
    """Proof: The owner's architectural decision (ADR-0007) says that the register serves to
    check that a claimed run is real, and that an entry leads to the record of its run. The code
    that carries it is the end of the function `_advance` in `src/logic_agent_router/record.py`,
    which adds a line to the register when the run is agreed.

    Logic: The test plays the shortest run to agreement and reads the register. It computes the
    checksum of the run's lines in the file of conversations itself and compares it with the one in
    the register. Then it asks
    for the state of the finished run again and reads the register once more.

    Justification: Without this test a run could reach agreement without a trace in the register,
    the register could name a version that was not the agreed one, or every later look at the
    finished run could add another line of agreement.

    Expected result: The register has two lines, the start and the agreement, both for this run.
    The agreement names version 1 and six steps, and its checksum is the checksum of the run's
    lines as they lie in the file of conversations. Asking for the state again changes neither
    file.
    """
    played = play(chat, SHORTEST_RUN)
    register = lines(chat.data / "register.jsonl")

    assert [(entry["event"], entry["run"]) for entry in register] == [
        ("start", played.run),
        ("agreed", played.run),
    ]
    agreed = register[1]
    assert (agreed["version"], agreed["steps"]) == (1, 6)
    conversations = (chat.data / "conversations.jsonl").read_bytes().splitlines(keepends=True)
    assert agreed["sha256"] == checksum(
        b"".join(line for line in conversations if json.loads(line)["run"] == played.run)
    )
    before = files_of(chat.data)
    assert chat.step(played.run)[0] == 0
    assert files_of(chat.data) == before


def test_register_and_conversations_are_one_for_all_runs_and_only_grow(chat: Chat) -> None:
    """Proof: The owner's architectural decision (ADR-0007) says that there is one register for
    all runs, and the owner decided that there is one file of conversations for all runs beside
    it. The owner's rule on records says that what is written is added at the end and nothing is
    rewritten. The code that carries it is
    the helper `_append` in `src/logic_agent_router/record.py`, the only place that writes.

    Logic: Two runs use the same data folder, as two chats on one computer do. The test starts
    the first run and gives it one answer, starts the second run, and then carries the first run
    to agreement. After each of these moments it compares the register and the file of
    conversations with their bytes from the moment before.

    Justification: Without this test the start of a second run could overwrite what the first
    wrote, a run could get files of its own, the lines of one run could be taken for those of the
    other, or a line written earlier could be changed later, and the two files could no longer
    show what happened in which order.

    Expected result: At every moment each of the two files begins with exactly the bytes it had
    the moment before. In the end the register holds three lines: the start of the first run, the
    start of the second and the agreement of the first. The file of conversations holds the lines
    of both runs, the second run's lines between those of the first: the first run is complete,
    from its start to its agreement, and the second holds its start and its first text. The data
    folder holds only these two files.
    """
    code, printed = chat.start()
    first = fields(printed)["RUN"]
    register = chat.data / "register.jsonl"
    conversations = chat.data / "conversations.jsonl"
    give(chat, first, ("designer", DRAFT))
    after_first_start = (register.read_bytes(), conversations.read_bytes())

    code, printed = chat.start(same_data=True)
    second = fields(printed)["RUN"]
    after_second_start = (register.read_bytes(), conversations.read_bytes())
    assert after_second_start[0].startswith(after_first_start[0])
    assert after_second_start[1].startswith(after_first_start[1])

    give(chat, first, ("logic", REPORT_CLEAN), ("audit", APPROVE_1), ("logic", REPORT_CLEAN))
    give(chat, first, ("designer", CONFIRM_1), ("logic", REPORT_CLEAN))
    assert register.read_bytes().startswith(after_second_start[0])
    assert conversations.read_bytes().startswith(after_second_start[1])

    entries = lines(register)
    assert [(entry["event"], entry["run"]) for entry in entries] == [
        ("start", first),
        ("start", second),
        ("agreed", first),
    ]
    assert first != second
    assert events(record(chat, first)) == ["start", *["text", "answer"] * 6, "agreed"]
    assert events(record(chat, second)) == ["start", "text"]
    assert len(lines(conversations)) == 14 + 2
    assert sorted(files_of(chat.data)) == ["conversations.jsonl", "register.jsonl"]


def test_start_refuses_when_the_register_cannot_be_written(chat: Chat) -> None:
    """Proof: The owner's architectural decision (ADR-0007) says that the register is there to
    check that the router was really used. A run that the register does not know would look like
    an invented one. The code that carries it is the order of the two writes in the function
    `start` in `src/logic_agent_router/record.py`: the line of the register is added first, and
    the helper `_append` turns a failure into a refusal.

    Logic: The test puts a folder where the register file should be, so that no line can be
    added to it, and calls `start` with every input.

    Justification: The three first tests of the register always let it be written. Without this
    test a run could start and reach agreement while the register stays silent, and its result
    could not be told from a result that a chat made up.

    Expected result: The call ends with the exit code 1 and prints one line that starts with
    "REFUSED: cannot write" and names the register. No file of conversations is created.
    """
    chat.data = chat.folder / "data-blocked"
    (chat.data / "register.jsonl").mkdir(parents=True)

    code, printed = chat.start(same_data=True)

    assert code == 1
    assert printed.startswith(f"REFUSED: cannot write {chat.data / 'register.jsonl'}")
    assert printed.count("\n") == 1
    assert not (chat.data / "conversations.jsonl").exists()


def test_run_is_read_from_the_end_of_the_file_by_its_name_and_only_back_to_its_start(
    chat: Chat, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Proof: The owner's rule says that the router takes the state of a run from the end of the
    file of conversations, so that the growing file is not read whole at every step, and that it
    must never assume that the last line is the one it looks for, because several chats write to
    the same file. The code that carries it is the function `_lines_of` in
    `src/logic_agent_router/record.py`.

    Logic: The test starts a run and then puts, before the line of its start, one line that
    names the same run and is broken; no real run has a line before its start. Two runs then go
    on in the same file by turns, so that the
    last line belongs now to one and now to the other. The piece that is read at once is made 50
    letters short, far shorter than a line, so every line is cut into many pieces. Both runs are
    carried to agreement with different proposals.

    Justification: Without this test a command could take the last line of the file for its own
    and continue one run with the answer of another, could lose or break a line that does not
    fit into one piece, or could go on reading to the beginning of the file at every step.

    Expected result: Each run is agreed on its own proposal, not on the other's. The record of
    each run holds its fourteen lines, from its start to its agreement, in order. The line that
    lies before the start of the first run is not part of what the command reads for that run:
    the run reaches agreement although that line is not a line of a run at all.
    """
    monkeypatch.setattr("logic_agent_router.record.PIECE", 50)
    other_draft = message("The log shows that two retries were needed in April.", "No restart.")

    code, printed = chat.start()
    first = fields(printed)["RUN"]
    conversations = chat.data / "conversations.jsonl"
    written = conversations.read_bytes()
    conversations.write_bytes(f'{{"run": "{first}", "event": "broken"\n'.encode() + written)

    code, printed = chat.start(same_data=True)
    second = fields(printed)["RUN"]
    assert code == 0 and second != first
    give(chat, first, ("designer", DRAFT))
    give(chat, second, ("designer", other_draft), ("logic", REPORT_CLEAN))
    give(chat, first, ("logic", REPORT_CLEAN), ("audit", APPROVE_1))
    give(chat, second, ("audit", APPROVE_1), ("logic", REPORT_CLEAN), ("designer", CONFIRM_1))
    closing_first = give(
        chat, first, ("logic", REPORT_CLEAN), ("designer", CONFIRM_1), ("logic", REPORT_CLEAN)
    )
    closing_second = give(chat, second, ("logic", REPORT_CLEAN))

    assert fields(closing_first)["RESULT"] == DRAFT
    assert fields(closing_second)["RESULT"] == other_draft
    whole = conversations.read_text(encoding="utf-8").splitlines()[1:]
    entries = [json.loads(line) for line in whole]
    for run in (first, second):
        own = [entry for entry in entries if entry["run"] == run]
        assert events(own) == ["start", *["text", "answer"] * 6, "agreed"]
    assert chat.step(first) == (0, closing_first)


def refused_changes(path: Path) -> dict[str, Callable[[], object]]:
    """What a chat could try on a protected file besides adding a line to it."""
    return {
        "rewrite": lambda: path.open("r+b").close(),
        "empty": lambda: path.open("w").close(),
        "delete": path.unlink,
        "rename": lambda: path.rename(path.with_name("other.jsonl")),
        "new file": lambda: path.with_name("new.txt").write_text("x", encoding="utf-8"),
    }


def test_lines_added_by_several_chats_at_the_same_moment_all_arrive_whole(tmp_path: Path) -> None:
    """Proof: The owner works with several chats at once, and several of them use the Logic Agent
    at the same time; all of them add to the same two files. The code that carries it is the
    helper `_append` in `src/logic_agent_router/record.py`, which opens a file only for adding
    and writes a whole line with one call.

    Logic: The test starts six separate programs at the same moment, the way six chats would run
    the command. Each adds forty lines to the same file, and every line is as long as a long
    agent answer, about a hundred thousand letters. Then the test reads the file line by line.

    Justification: The other tests add lines one after another. Without this test two lines
    written at the same moment could be mixed into each other or one could overwrite the other,
    and the record of a run would hold a broken line or miss an answer.

    Expected result: Every program ends with the exit code 0. The file holds 240 lines. Every
    line reads as a whole entry, and from each of the six programs there are exactly its forty
    lines, numbered 0 to 39 in the order in which it wrote them.
    """
    shared = tmp_path / "data" / "conversations.jsonl"
    writer = (
        "import sys; from pathlib import Path; from logic_agent_router.record import _append\n"
        "for number in range(40):\n"
        "    entry = {'run': sys.argv[2], 'number': number, 'answer': sys.argv[2] * 100000}\n"
        "    _append(Path(sys.argv[1]), entry)\n"
    )

    chats = [
        subprocess.Popen([sys.executable, "-c", writer, str(shared), name]) for name in "abcdef"
    ]

    assert [chat.wait(timeout=120) for chat in chats] == [0] * 6
    entries = lines(shared)
    assert len(entries) == 240
    for name in "abcdef":
        own = [entry for entry in entries if entry["run"] == name]
        assert [entry["number"] for entry in own] == list(range(40))
        assert all(entry["answer"] == name * 100000 for entry in own)


@pytest.mark.skipif(sys.platform != "win32", reason="the rights are those of Windows")
def test_protected_files_can_be_read_and_added_to_but_not_rewritten_or_removed(
    tmp_path: Path,
) -> None:
    """Proof: The owner's rule says that what the script writes is protected against change: an
    ordinary account may read the register and the file of conversations and add to them and
    nothing more, and nobody has to create a file by hand for that. The code that carries it is
    the function `restrict` in `src/logic_agent_router/protect.py`, which sets the rights, and
    the helper `_append` in `src/logic_agent_router/record.py`, which opens a file only for
    adding.

    Logic: The test lets `restrict` set the rights on a data folder in the temporary folder. The
    test itself runs as an ordinary account. For each of the two files it then tries what a chat
    could try: add a line, read the file, open it for rewriting, empty it, delete it and rename
    it. It also tries to put another file beside them. Handing the files to the administrators,
    the second half of the command `protect`, needs administrator rights and is not part of this
    test. In the end the test gives the rights back so the folder can be removed.

    Justification: Without this test the rights could be set so that the script itself can no
    longer add a line, which would stop every run, or so that a chat can still empty or remove
    the register or the conversations, which would make the protection a word only.

    Expected result: For both files adding a line and reading work, and opening for rewriting,
    emptying, deleting and renaming are refused by Windows. Creating another file in the data
    folder is refused. Each file still begins with the bytes it had before and holds one line
    more.
    """
    data = tmp_path / "data"
    files = [data / "register.jsonl", data / "conversations.jsonl"]
    for path in files:
        _append(path, {"event": "start", "run": "first"})
    before = [path.read_bytes() for path in files]

    restrict(data)
    try:
        for path, earlier in zip(files, before, strict=True):
            _append(path, {"event": "start", "run": "second"})
            for name, attempt in refused_changes(path).items():
                with pytest.raises((OSError, RecordError)):
                    attempt()
                    pytest.fail(f"{name} was allowed")
            assert path.read_bytes().startswith(earlier)
            assert [entry["run"] for entry in lines(path)] == ["first", "second"]
    finally:
        subprocess.run(["icacls", str(data), "/reset", "/T", "/Q"], capture_output=True, check=True)


# --- 11. A run is the whole task -------------------------------------------------------------


def test_next_adds_the_following_point_to_the_same_run_and_keeps_its_agents(chat: Chat) -> None:
    """Proof: The owner's architectural decision (ADR-0015) says that a run is the whole task,
    from the sentence that asks for the Logic Agent to the end of the conversation in that chat,
    and that the agents and the settings chosen at its start stay. The code that carries it is
    the function `next_point` in `src/logic_agent_router/record.py`, called by the command `next`
    in `src/logic_agent_router/__main__.py`, and the loop over the points in `_replay`.

    Logic: The test plays the first point of a run to its agreement, gives the second point with
    `next` and plays it to its agreement with the same three agents. It reads the first output
    of the second point, the record of the run and the register.

    Justification: Without this test a second point could open a new run with new agents, so
    that the settings the user chose once would be asked for again, or the second point could
    get the task of the first one.

    Expected result: `next` ends with the exit code 0 and prints step 7 of the same run for the
    Designer, with the Designer's model and the agent that answered in the first point, and
    with the second task and not the first one. After six more steps the output says "STATUS:
    agreed". The record holds one start, the agreement on point 1, the line of point 2 with its
    task, and the agreement on point 2. The register holds one start and two agreements, which
    name points 1 and 2.
    """
    played = play(chat, SHORTEST_RUN)
    run = played.run

    code, printed = chat.next_point(run)
    open_step = fields(printed)
    closing = give(
        chat,
        run,
        ("designer", SECOND),
        ("logic", REPORT_CLEAN),
        ("audit", APPROVE_1),
        ("logic", REPORT_CLEAN),
        ("designer", CONFIRM_1),
        ("logic", REPORT_CLEAN),
    )

    assert code == 0
    assert list(open_step) == OPEN_STEP_LINES
    assert (open_step["RUN"], open_step["STEP"], open_step["POSITION"]) == (run, "7", "designer")
    assert (open_step["MODEL"], open_step["AGENT"]) == (MODELS["designer"], AGENTS["designer"])
    assert SECOND_TASK in open_step["TEXT"]
    assert TASK not in open_step["TEXT"]
    assert fields(closing)["STATUS"] == "agreed"
    assert fields(closing)["RESULT"] == SECOND
    entries = record(chat, run)
    one_point = ["text", "answer"] * 6 + ["agreed"]
    assert events(entries) == ["start", *one_point, "point", *one_point]
    assert [entry["point"] for entry in entries if entry["event"] == "agreed"] == [1, 2]
    point = next(entry for entry in entries if entry["event"] == "point")
    assert (point["point"], point["task"]) == (2, SECOND_TASK)
    register = lines(chat.data / "register.jsonl")
    assert [(entry["event"], entry.get("point")) for entry in register] == [
        ("start", None),
        ("agreed", 1),
        ("agreed", 2),
    ]


def test_next_refuses_before_the_agreement_and_without_a_task_and_adds_nothing(
    chat: Chat,
) -> None:
    """Proof: The owner's rule says that the work is strictly linear, point after point, and the
    decision on the run (ADR-0015) says that `next` gives the following point after an
    agreement. The code that carries it is the comparison of the agreements with the points and
    the check of the task in the function `next_point` in `src/logic_agent_router/record.py`.

    Logic: The test starts a run and calls `next` while the first point is still open. Then it
    plays the first point to its agreement and calls `next` three times with a wrong input: no
    task, a task of blanks only, and a text that `next` does not know. A last call names a run
    that does not exist. After every call the test reads the exit code, the output and both
    files.

    Justification: Without this test two points of one run could be open at the same time, so
    that an answer could be counted for the wrong point, or a point without a task could be
    recorded.

    Expected result: Every call ends with the exit code 1 and prints one line that begins with
    "REFUSED:" and says why: point 1 is not agreed yet, the task is missing, the input is
    unknown, or there is no such run. After every call both files are what they were before it.
    """
    code, printed = chat.start()
    run = fields(printed)["RUN"]
    before = files_of(chat.data)

    code, printed = chat.next_point(run)

    assert (code, printed) == (1, "REFUSED: point 1 is not agreed yet\n")
    assert files_of(chat.data) == before

    give(chat, run, *[(turn.position, turn.answer) for turn in shortest_turns()])
    before = files_of(chat.data)
    cases: list[tuple[str, dict[str, object], str]] = [
        (run, {}, "missing input: the task"),
        (run, {"task": " \n"}, "missing input: the task"),
        (run, {"task": SECOND_TASK, "designer_brief": "Another brief."}, "unknown input: "),
        ("20260101-000000-0123abcd", {"task": SECOND_TASK}, "no run 20260101-000000-0123abcd"),
    ]
    for name, texts, reason in cases:
        code, printed = chat.next_point(name, texts)

        assert code == 1, texts
        assert printed.startswith(f"REFUSED: {reason}"), texts
        assert printed.count("\n") == 1, texts
        assert files_of(chat.data) == before, texts


def test_step_waits_for_the_next_point_after_an_agreement_and_keeps_the_agents_in_it(
    chat: Chat,
) -> None:
    """Proof: The owner's decision on the run (ADR-0015) says that the agents chosen at the start
    of a run stay for the whole task, unless the user orders a change, which is a new run. The
    code that carries it is the function `step` in `src/logic_agent_router/record.py`: it reads
    the agents from all answers of the run, of every point, and it takes no answer while no
    point is open.

    Logic: The test plays the first point to its agreement and gives an answer although no point
    is open. Then it gives the second point and answers its first step with an agent that is not
    the Designer of the run, and after that with the Designer of the run.

    Justification: Without this test an answer could be recorded between two points, where it
    belongs to no step, or a new agent could take a position in a later point, so that the
    run would no longer be the work of the agents the user chose.

    Expected result: The answer between the points is refused with the exit code 1 and the line
    "REFUSED: the point is agreed; `next` gives the next point", and both files stay unchanged.
    The answer of the other agent is refused with "REFUSED: designer is agent agent-d in this
    run". The answer of the Designer of the run is taken, and the next output asks the Logic
    Agent of the run.
    """
    run = play(chat, SHORTEST_RUN).run
    before = files_of(chat.data)

    code, printed = chat.step(run, AGENTS["designer"], SECOND.encode("utf-8"))

    assert (code, printed) == (1, "REFUSED: the point is agreed; `next` gives the next point\n")
    assert files_of(chat.data) == before

    code, printed = chat.next_point(run)
    assert code == 0, printed
    code, printed = chat.step(run, "agent-x", SECOND.encode("utf-8"))

    assert (code, printed) == (1, "REFUSED: designer is agent agent-d in this run\n")

    code, printed = chat.step(run, AGENTS["designer"], SECOND.encode("utf-8"))

    assert code == 0
    assert (fields(printed)["POSITION"], fields(printed)["AGENT"]) == ("logic", AGENTS["logic"])


def shortest_turns() -> list[Turn]:
    """The six answers of the shortest run, in the order in which the router asks for them."""
    order = ["designer", "logic", "audit", "logic", "designer", "logic"]
    left = {position: list(texts) for position, texts in SHORTEST_RUN.items()}
    return [Turn("", position, "", left[position].pop(0)) for position in order]


# --- 12. Sources from the web ----------------------------------------------------------------


def test_start_with_sources_begins_with_the_searcher_on_its_fixed_model_and_effort(
    chat: Chat,
) -> None:
    """Proof: The owner's architectural decision (ADR-0016) says that the user is asked once, at
    the start, whether sources are looked for on the web, and that with "yes" the work begins
    with the Searcher, whose model is Haiku and whose effort is medium, both fixed. The code
    that carries it is the argument `--sources` of `start` in
    `src/logic_agent_router/__main__.py` and, in `src/logic_agent_router/record.py`, the
    constant `SEARCHER`, the function `start` and the function `_advance`.

    Logic: The test calls `start` with the answer "yes". It reads the printed lines, the first
    line of the record and the line of the register.

    Justification: Without this test a run could begin with the Designer although the user asked
    for sources, the Searcher could run on a model or an effort that nobody decided, or the
    record could not show later whether a run had sources.

    Expected result: The exit code is 0. The output has the lines RUN, STEP, POSITION, MODEL,
    EFFORT and AGENT and then TEXT, with step 1, the position "research", the model "haiku", the
    effort "medium" and the agent "NEW". The text holds the task and the date of the start. The
    first line of the record and the line of the register both say that sources are looked for
    and name the model and the effort of the Searcher.
    """
    code, printed = chat.start({"--sources": "yes"})
    open_step = fields(printed)

    assert code == 0
    assert list(open_step) == ["RUN", "STEP", "POSITION", "MODEL", "EFFORT", "AGENT", "TEXT"]
    assert (open_step["STEP"], open_step["POSITION"]) == ("1", "research")
    assert (open_step["MODEL"], open_step["EFFORT"]) == ("haiku", "medium")
    assert open_step["AGENT"] == "NEW"
    head = record(chat, open_step["RUN"])[0]
    assert TASK in open_step["TEXT"]
    assert f"The current date is {head['time'][:10]}." in open_step["TEXT"]
    searcher = {"model": "haiku", "effort": "medium"}
    assert (head["sources"], head["searcher"]) == (True, searcher)
    entry = lines(chat.data / "register.jsonl")[0]
    assert (entry["sources"], entry["searcher"]) == (True, searcher)


def test_sources_are_recorded_and_given_once_to_the_designer_and_to_the_audit_agent(
    chat: Chat,
) -> None:
    """Proof: The owner's decision on sources (ADR-0016) says that the Designer and the Audit
    Agent get the Searcher's list at the beginning, each once, and that the Logic Agent does not
    get it. The code that carries it is the function `Router.run` in
    `src/logic_agent_router/router.py` with `sourced` in `src/logic_agent_router/prompts.py`,
    and the function `step` in `src/logic_agent_router/record.py`, which records the list as the
    Searcher's answer.

    Logic: The test plays a run with sources that has two versions, so the Designer gets three
    texts and the Audit Agent two. It reads every printed text and the record of the run.

    Justification: Without this test the list could be lost between the Searcher and the two
    agents, could be sent again with every text, which the user pays for each time, or could
    reach the Logic Agent, which judges only the logic of a statement.

    Expected result: The first step asks the Searcher and the second the Designer. The first
    text of the Designer and the first text of the Audit Agent hold the list once; no later
    text of theirs and no text of the Logic Agent holds it. The record holds the list as the
    answer of step 1, from the Searcher's agent to the Designer, and the texts in the record are
    the printed ones.
    """
    played = play(
        chat,
        {
            "research": [SOURCES],
            "designer": [DRAFT, SECOND, CONFIRM_2],
            "logic": [REPORT_CLEAN] * 5,
            "audit": [OBJECTION, APPROVE_2],
        },
        sources="yes",
    )
    texts = {
        position: [turn.text for turn in played.turns if turn.position == position]
        for position in AGENTS
    }
    listed = SOURCES.removesuffix("\n")

    assert [turn.position for turn in played.turns[:2]] == ["research", "designer"]
    assert [text.count(listed) for text in texts["designer"]] == [1, 0, 0]
    assert [text.count(listed) for text in texts["audit"]] == [1, 0]
    assert not any(listed in text for text in texts["logic"])
    entries = record(chat, played.run)
    first = next(entry for entry in entries if entry["event"] == "answer")
    assert (first["step"], first["answer"]) == (1, SOURCES)
    assert first["from"] == {"position": "research", "agent": AGENTS["research"]}
    assert first["to"]["position"] == "designer"
    assert [entry["text"] for entry in entries if entry["event"] == "text"] == [
        turn.text for turn in played.turns
    ]


def test_every_point_of_a_run_with_sources_begins_with_the_searcher_of_the_run(
    chat: Chat,
) -> None:
    """Proof: The owner's decisions say that a run is the whole task and may get a point on a new
    subject (ADR-0015), and that the two agents get acquainted with public knowledge on the
    subject before they talk about it (ADR-0016). The code that carries it is the loop over the
    points in `_replay` in `src/logic_agent_router/record.py`, which gives every point of a run
    with sources its day, and with it a search.

    Logic: The test plays the first point of a run with sources and gives the second point with
    `next`. It reads the first output of the second point. Then it does the same in a run
    without sources.

    Justification: Without this test a later point on another subject could be discussed with
    the sources of the first point only, or a run that the user started without sources could
    begin to search in a later point.

    Expected result: In the run with sources the second point begins with step 8 for the
    position "research", on the model "haiku" with the effort "medium", for the agent that
    searched in the first point, and the text holds the second task. In the run without sources
    the second point begins with the Designer.
    """
    with_sources = play(chat, SHORTEST_RUN | {"research": [SOURCES]}, sources="yes").run

    code, printed = chat.next_point(with_sources)
    open_step = fields(printed)

    assert code == 0
    assert (open_step["STEP"], open_step["POSITION"]) == ("8", "research")
    assert (open_step["MODEL"], open_step["EFFORT"]) == ("haiku", "medium")
    assert open_step["AGENT"] == AGENTS["research"]
    assert SECOND_TASK in open_step["TEXT"]

    without_sources = play(chat, SHORTEST_RUN).run

    code, printed = chat.next_point(without_sources)

    assert code == 0
    assert fields(printed)["POSITION"] == "designer"
