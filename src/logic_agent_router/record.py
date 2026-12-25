"""Run record: a chat session carries the texts, the router leads the run.

The texts travel in the command's output and the answers on its standard input; no message is a
file. Only this script writes files, and it only adds lines to them: one shared file of
conversations, with every text and every answer of every run, and one shared register with a line
for each start and each agreement. A line of a conversation names its sender and its addressee
and k, the attempt number that the router counted.
A run is a whole task (ADR-0015): `start` opens it with its first point, `next` adds the following
point after an agreement, and the agents of the run stay for all its points.
Every command replays the run from the recorded answers and stops at the first step that has none.
The router is deterministic, so the same answers give the same path.
"""

import getpass
import hashlib
import json
import os
import platform
import re
import subprocess
import sys
from collections.abc import Mapping
from datetime import UTC, datetime
from pathlib import Path
from secrets import token_hex
from typing import Any, Literal

from logic_agent_router.router import LOGIC_DEFINITION_PATH, Outcome, Router
from logic_agent_router.schemas import AnalysisRequest, AnalysisResponse

ROUTER_ROOT = Path(__file__).resolve().parents[2]
REGISTER = "register.jsonl"
CONVERSATIONS = "conversations.jsonl"
# How much of the file of conversations is read at once, going back from its end (ADR-0012).
PIECE = 64 * 1024
Position = Literal["research", "designer", "logic", "audit"]
# The positions whose model the user chooses. The Searcher's model and effort are fixed (ADR-0016).
POSITIONS: tuple[Position, ...] = ("designer", "logic", "audit")
SEARCHER = {"model": "haiku", "effort": "medium"}
TEXTS = (
    ("task", "the task"),
    ("start_question", "the start question"),
    ("start_answer", "the answer to the start question"),
)
BRIEFS = (("designer_brief", "the Designer brief"), ("audit_brief", "the Audit Agent brief"))


class RecordError(ValueError):
    """The record refuses a command and changes nothing."""


class _OpenStep(Exception):
    """The run waits for the answer to this step."""

    def __init__(self, number: int, position: Position, text: str, k: int) -> None:
        super().__init__(f"step {number} waits for {position}")
        self.number = number
        self.position = position
        self.text = text
        self.k = k


def data_dir() -> Path:
    """The folder of the register and the conversations. It lies outside every project folder."""
    given = os.environ.get("LOGIC_AGENT_ROUTER_DATA")
    if given:
        return Path(given)
    if sys.platform == "win32":
        return Path(os.environ.get("PROGRAMDATA", r"C:\ProgramData")) / "logic-agent-router"
    state = os.environ.get("XDG_STATE_HOME") or str(Path.home() / ".local" / "state")
    return Path(state) / "logic-agent-router"


class _Run:
    """One run, read from its lines in the file of conversations."""

    def __init__(self, data: Path, run_id: str) -> None:
        self.data = data
        self.run_id = run_id
        self.path = data / CONVERSATIONS
        lines = [json.loads(line) for line in _lines_of(self.path, run_id)]
        if not lines:
            raise RecordError(f"no run {run_id} in {data}")
        self.head: dict[str, Any] = lines[0]
        # The start is the first point of the task; every `next` adds one.
        self.points = [line for line in lines if line["event"] in ("start", "point")]
        self.answers: list[dict[str, Any]] = [line for line in lines if line["event"] == "answer"]
        self.agreed = [line for line in lines if line["event"] == "agreed"]
        self.texts = {line["step"] for line in lines if line["event"] == "text"}
        self.calls = 0

    @property
    def agents(self) -> dict[str, str]:
        """The agent of every position that has answered."""
        return {line["from"]["position"]: line["from"]["agent"] for line in self.answers}

    def party(self, position: str) -> dict[str, str | None]:
        """A position with its agent. An agent has no id before its first answer."""
        return {"position": position, "agent": self.agents.get(position)}

    def answer(self, position: Position, request: AnalysisRequest) -> AnalysisResponse:
        self.calls += 1
        number = self.calls
        if number > len(self.answers):
            raise _OpenStep(number, position, request.input_text, request.k)
        return AnalysisResponse(
            task_id=request.task_id,
            decision="needs_review",
            confidence=0.0,
            rationale=self.answers[number - 1]["answer"],
        )


class _Client:
    def __init__(self, run: _Run, position: Position) -> None:
        self._run = run
        self._position = position

    def analyze(self, request: AnalysisRequest) -> AnalysisResponse:
        return self._run.answer(self._position, request)


def start(
    *,
    texts: Mapping[str, object],
    sources: bool,
    models: Mapping[Position, str],
    data: Path | None = None,
    definition_path: Path = LOGIC_DEFINITION_PATH,
) -> str:
    """Open a run and return its first open step. Refuses when an input is missing.

    `texts` holds the task of the first point, the start question and the answer to it, and may
    hold a brief for the Designer and for the Audit Agent. `sources` is the user's answer to
    whether sources are looked for on the web; with it every point begins with the Searcher.
    """
    names = dict(TEXTS + BRIEFS)
    for key in texts:
        if key not in names:
            raise RecordError(f"unknown input: {key}")
    for key, name in TEXTS + BRIEFS:
        required = (key, name) in TEXTS
        if (required or key in texts) and not _filled(texts.get(key)):
            raise RecordError(f"missing input: {name}")
    for position in POSITIONS:
        if not models.get(position, "").strip():
            raise RecordError(f"missing input: the model for {position}")

    data = data or data_dir()
    now = datetime.now(UTC)
    stamp = now.isoformat(timespec="seconds")
    run_id = f"{now:%Y%m%d-%H%M%S}-{token_hex(4)}"
    path = data / CONVERSATIONS
    opening = {"models": dict(models), "sources": sources}
    opening |= {"searcher": SEARCHER if sources else None}
    _append(
        data / REGISTER,
        {"time": stamp, "event": "start", "run": run_id, "title": _title(str(texts["task"]))}
        | opening
        | _context(definition_path),
    )
    _append(path, {"run": run_id, "event": "start", "time": stamp} | opening | dict(texts))
    return _advance(_Run(data, run_id), definition_path)


def next_point(
    run_id: str,
    texts: Mapping[str, object],
    *,
    data: Path | None = None,
    definition_path: Path = LOGIC_DEFINITION_PATH,
) -> str:
    """Add the next point of the task to the run and return its first open step.

    `texts` holds the task of that point. The models, the briefs, the choice about sources and
    the agents are those of the run. Refuses while the point before is not agreed.
    """
    for key in texts:
        if key != "task":
            raise RecordError(f"unknown input: {key}")
    if not _filled(texts.get("task")):
        raise RecordError("missing input: the task")
    data = data or data_dir()
    run = _Run(data, run_id)
    if len(run.agreed) < len(run.points):
        raise RecordError(f"point {len(run.points)} is not agreed yet")
    point: dict[str, Any] = {"run": run_id, "event": "point", "point": len(run.points) + 1}
    point["time"] = datetime.now(UTC).isoformat(timespec="seconds")
    _append(run.path, point | {"task": texts["task"]})
    return _advance(_Run(data, run_id), definition_path)


def step(
    run_id: str,
    agent_id: str | None = None,
    answer: str = "",
    *,
    data: Path | None = None,
    definition_path: Path = LOGIC_DEFINITION_PATH,
) -> str:
    """Record `answer` as the answer of `agent_id` to the open step and return the next open step.

    Without an agent id nothing is recorded and the open step is returned again.
    """
    data = data or data_dir()
    run = _Run(data, run_id)
    if len(run.agreed) == len(run.points):
        if agent_id:
            raise RecordError("the point is agreed; `next` gives the next point")
        return _closing(run_id, run.agreed[-1])
    if not agent_id:
        return _advance(run, definition_path)
    answer = answer.replace("\r\n", "\n").replace("\r", "\n")
    if not answer.strip():
        raise RecordError("no answer on standard input")
    waiting = _replay(run, definition_path)
    if not isinstance(waiting, _OpenStep):
        raise RecordError("the point is agreed; `next` gives the next point")
    position = waiting.position
    if run.agents.get(position, agent_id) != agent_id:
        raise RecordError(f"{position} is agent {run.agents[position]} in this run")
    if any(held == agent_id for other, held in run.agents.items() if other != position):
        raise RecordError(f"agent {agent_id} holds another position in this run")
    given: dict[str, Any] = {"run": run_id, "event": "answer", "step": waiting.number}
    given["k"] = waiting.k
    given["time"] = datetime.now(UTC).isoformat(timespec="seconds")
    given["from"] = {"position": position, "agent": agent_id}
    run.answers.append(given | {"answer": answer})
    reached = _replay(run, definition_path)
    given["to"] = _addressee(run, position, reached)
    given["answer"] = answer
    _append(run.path, given)
    return _advance(run, definition_path, reached)


def _addressee(
    run: _Run, position: Position, reached: _OpenStep | Outcome
) -> dict[str, Any] | None:
    """The agent an answer goes to, read from the step that follows it.

    The list of the Searcher goes to the Designer, whose text follows it; the Audit Agent gets
    the same list in its first text, which the record holds. A message of the Designer or of
    the Audit Agent goes to the Logic Agent, an approval included. A report of the Logic Agent
    sends the message it judged on to its addressee or back to its author. An answer that is
    asked for again, because it lacks the required structure or a readable verdict, goes to
    nobody, and so does the last report, after which comes the agreement.
    """
    following = reached.position if isinstance(reached, _OpenStep) else None
    return None if following in (position, None) else run.party(following)


def _replay(run: _Run, definition_path: Path) -> _OpenStep | Outcome:
    """Go through the run with the recorded answers, point after point.

    Ends at the open step, or with the agreement on the last point.
    """
    run.calls = 0
    router = Router(
        _Client(run, "designer"),
        _Client(run, "logic"),
        _Client(run, "audit"),
        searcher=_Client(run, "research"),
        definition_path=definition_path,
    )
    outcome: Outcome | None = None
    try:
        for point in run.points:
            outcome = router.run(
                run.run_id,
                point["task"],
                designer_brief=run.head.get("designer_brief", ""),
                audit_brief=run.head.get("audit_brief", ""),
                # The day the point was given, so that a replay builds the same text.
                today=point["time"][:10] if run.head["sources"] else "",
            )
    except _OpenStep as open_step:
        return open_step
    assert outcome is not None
    return outcome


def _advance(run: _Run, definition_path: Path, reached: _OpenStep | Outcome | None = None) -> str:
    """Print the open step, recording its text once, or record and print the agreement."""
    if reached is None:
        reached = _replay(run, definition_path)
    if isinstance(reached, _OpenStep):
        if reached.number not in run.texts:
            text = {"run": run.run_id, "event": "text", "step": reached.number, "k": reached.k}
            _append(run.path, text | {"to": run.party(reached.position), "text": reached.text})
        searching = reached.position == "research"
        model = SEARCHER["model"] if searching else run.head["models"][reached.position]
        return "\n".join(
            [
                f"RUN: {run.run_id}",
                f"STEP: {reached.number}",
                f"POSITION: {reached.position}",
                f"MODEL: {model}",
                *([f"EFFORT: {SEARCHER['effort']}"] if searching else []),
                f"AGENT: {run.agents.get(reached.position, 'NEW')}",
                "TEXT:",
                reached.text,
            ]
        )
    stamp = datetime.now(UTC).isoformat(timespec="seconds")
    point = len(run.points)
    agreed: dict[str, Any] = {"run": run.run_id, "event": "agreed", "point": point, "time": stamp}
    agreed |= {"version": reached.version, "result": reached.agreed_proposal}
    _append(run.path, agreed)
    entry: dict[str, Any] = {"time": stamp, "event": "agreed", "run": run.run_id, "point": point}
    entry |= {"version": reached.version, "steps": len(run.answers)}
    _append(
        run.data / REGISTER,
        entry | {"sha256": _digest(b"".join(_lines_of(run.path, run.run_id)))},
    )
    return _closing(run.run_id, agreed)


def _closing(run_id: str, agreed: Mapping[str, Any]) -> str:
    return "\n".join(
        [
            f"RUN: {run_id}",
            "STATUS: agreed",
            f"VERSION: {agreed['version']}",
            "RESULT:",
            agreed["result"],
        ]
    )


def _lines_of(path: Path, run_id: str) -> list[bytes]:
    """The lines of one run in the file of conversations, read from the end of the file.

    Several runs add their lines to the same file, so the lines of a run lie between those of
    others: a line is taken by the run it names, never by its place. An open run is recent, so
    its lines lie near the end. Reading goes back from the end, piece by piece, and stops at the
    line of the run's start; what lies before that line is not read.
    """
    if not re.fullmatch(r"\d{8}-\d{6}-[0-9a-f]{8}", run_id) or not path.is_file():
        return []
    mark = f'{{"run": "{run_id}", '.encode()
    opening = mark + b'"event": "start", '
    found: list[bytes] = []
    with path.open("rb") as conversations:
        position = conversations.seek(0, os.SEEK_END)
        rest = b""
        while position > 0:
            size = min(PIECE, position)
            position -= size
            conversations.seek(position)
            lines = (conversations.read(size) + rest).split(b"\n")
            # The first part may begin in the piece before. The last part is empty, or it is a
            # line of another run that is being written at this moment.
            if position > 0:
                rest = lines[0] + b"\n" if len(lines) > 1 else lines[0]
                lines = lines[1:]
            for line in reversed(lines[:-1]):
                if line.startswith(mark):
                    found.append(line + b"\n")
                    if line.startswith(opening):
                        return found[::-1]
    return found[::-1]


def _context(definition_path: Path) -> dict[str, Any]:
    """Who started the run, from where, and with which versions; for the register."""
    here = Path.cwd()
    definition = definition_path.read_bytes() if definition_path.is_file() else None
    return {
        "session": os.environ.get("CLAUDE_CODE_SESSION_ID"),
        "folder": str(here),
        "repository": _git(here, "rev-list", "--max-parents=0", "HEAD"),
        "router": _git(ROUTER_ROOT, "rev-parse", "HEAD"),
        "definition": {
            "file": definition_path.name,
            "sha256": None if definition is None else _digest(definition),
        },
        "account": getpass.getuser(),
        "host": platform.node(),
    }


def _git(folder: Path, *arguments: str) -> str | None:
    """The first word that a Git command prints in `folder`, or None when there is none."""
    try:
        done = subprocess.run(
            ["git", "-C", str(folder), *arguments],
            capture_output=True,
            text=True,
            timeout=10,
            check=False,
        )
    except (OSError, subprocess.SubprocessError):
        return None
    words = done.stdout.split()
    return words[0] if done.returncode == 0 and words else None


def _title(task: str) -> str:
    """The first line of the task that holds text, for searching the register."""
    return next((line.strip() for line in task.splitlines() if line.strip()), "")[:120]


def _filled(value: object) -> bool:
    return isinstance(value, str) and bool(value.strip())


def _digest(content: bytes) -> str:
    return hashlib.sha256(content).hexdigest()


def _append(path: Path, entry: Mapping[str, Any]) -> None:
    """Add one line to the end of a file. The file is opened only for adding, never rewritten."""
    line = (json.dumps(entry, ensure_ascii=False) + "\n").encode("utf-8")
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        _add_bytes(path, line)
    except OSError as error:
        raise RecordError(f"cannot write {path}: {error.strerror or error}") from error


if sys.platform == "win32":
    import ctypes
    from ctypes import wintypes

    def _add_bytes(path: Path, line: bytes) -> None:
        """Open with the right to add data only, so it also works on a protected register."""
        kernel = ctypes.WinDLL("kernel32", use_last_error=True)
        kernel.CreateFileW.restype = wintypes.HANDLE
        kernel.CreateFileW.argtypes = [
            wintypes.LPCWSTR,
            wintypes.DWORD,
            wintypes.DWORD,
            wintypes.LPVOID,
            wintypes.DWORD,
            wintypes.DWORD,
            wintypes.HANDLE,
        ]
        kernel.WriteFile.argtypes = [
            wintypes.HANDLE,
            wintypes.LPCVOID,
            wintypes.DWORD,
            ctypes.POINTER(wintypes.DWORD),
            wintypes.LPVOID,
        ]
        kernel.CloseHandle.argtypes = [wintypes.HANDLE]
        add_data, share_read_write, open_always, normal = 0x0004, 0x0003, 4, 0x80
        handle = kernel.CreateFileW(
            str(path), add_data, share_read_write, None, open_always, normal, None
        )
        if handle is None or handle == wintypes.HANDLE(-1).value:
            raise ctypes.WinError(ctypes.get_last_error())
        try:
            written = wintypes.DWORD()
            if not kernel.WriteFile(handle, line, len(line), ctypes.byref(written), None):
                raise ctypes.WinError(ctypes.get_last_error())
        finally:
            kernel.CloseHandle(handle)

else:

    def _add_bytes(path: Path, line: bytes) -> None:
        descriptor = os.open(path, os.O_WRONLY | os.O_APPEND | os.O_CREAT, 0o644)
        try:
            os.write(descriptor, line)
        finally:
            os.close(descriptor)
