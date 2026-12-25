"""Run record: a chat session carries the texts, the router leads the run.

The texts travel in the command's output and the answers on its standard input. Only this script
writes files: the record of the run. Every command replays the run from the recorded answers and
stops at the first step that has none. The router is deterministic, so the same answers give the
same path.
"""

import hashlib
import json
from datetime import UTC, datetime
from pathlib import Path
from secrets import token_hex
from typing import Any, Literal

from logic_agent_router.router import LOGIC_DEFINITION_PATH, Router
from logic_agent_router.schemas import AnalysisRequest, AnalysisResponse

RUNS_DIR = Path(__file__).resolve().parents[2] / "runs"
Position = Literal["designer", "logic", "audit"]
POSITIONS: tuple[Position, ...] = ("designer", "logic", "audit")


class RecordError(ValueError):
    """The record refuses a command and changes nothing."""


class _OpenStep(Exception):
    """The run waits for the answer to this step."""

    def __init__(self, number: int, position: Position) -> None:
        super().__init__(f"step {number} waits for {position}")
        self.number = number
        self.position = position


class _Run:
    def __init__(self, folder: Path) -> None:
        self.folder = folder
        if not (folder / "run.json").is_file():
            raise RecordError(f"no run record in {folder}")
        self.meta: dict[str, Any] = json.loads(_read(folder / "run.json"))
        self._calls = 0

    def save(self) -> None:
        _write(self.folder / "run.json", json.dumps(self.meta, indent=2) + "\n")

    def files(self, number: int, position: str) -> tuple[Path, Path]:
        steps = self.folder / "steps"
        return steps / f"{number:03d}-{position}-in.md", steps / f"{number:03d}-{position}-out.md"

    def answer(self, position: Position, request: AnalysisRequest) -> AnalysisResponse:
        self._calls += 1
        number = self._calls
        text_file, answer_file = self.files(number, position)
        if not text_file.exists():
            _write(text_file, request.input_text)
        elif _read(text_file) != request.input_text:
            raise RecordError(f"the run record was changed: {text_file.name}")
        steps: list[dict[str, Any]] = self.meta["steps"]
        if number > len(steps):
            raise _OpenStep(number, position)
        answer = _read(answer_file) if answer_file.is_file() else ""
        if _digest(answer) != steps[number - 1]["sha256"]:
            raise RecordError(f"the run record was changed: {answer_file.name}")
        return AnalysisResponse(
            task_id=request.task_id, decision="needs_review", confidence=0.0, rationale=answer
        )


class _Client:
    def __init__(self, run: _Run, position: Position) -> None:
        self._run = run
        self._position = position

    def analyze(self, request: AnalysisRequest) -> AnalysisResponse:
        return self._run.answer(self._position, request)


def start(
    *,
    task_file: Path,
    start_question_file: Path,
    start_answer_file: Path,
    point: int,
    points: int,
    models: dict[Position, str],
    designer_brief_file: Path | None = None,
    audit_brief_file: Path | None = None,
    runs_dir: Path = RUNS_DIR,
    definition_path: Path = LOGIC_DEFINITION_PATH,
) -> str:
    """Create a run record and return its first open step. Refuses when an input is missing."""
    texts = {
        "task.md": _required(task_file, "the task"),
        "start-question.md": _required(start_question_file, "the start question"),
        "start-answer.md": _required(start_answer_file, "the answer to the start question"),
    }
    if designer_brief_file is not None:
        texts["designer-brief.md"] = _required(designer_brief_file, "the Designer brief")
    if audit_brief_file is not None:
        texts["audit-brief.md"] = _required(audit_brief_file, "the Audit Agent brief")
    if not 1 <= point <= points:
        raise RecordError("missing input: a point number between 1 and the number of points")
    for position in POSITIONS:
        if not models.get(position, "").strip():
            raise RecordError(f"missing input: the model for {position}")

    now = datetime.now(UTC)
    run_id = f"{now:%Y%m%d-%H%M%S}-{token_hex(2)}"
    folder = runs_dir / run_id
    (folder / "steps").mkdir(parents=True)
    for name, text in texts.items():
        _write(folder / name, text)
    meta = {
        "run_id": run_id,
        "started": now.isoformat(timespec="seconds"),
        "point": point,
        "points": points,
        "models": models,
        "agents": {},
        "steps": [],
        "open": None,
        "state": "open",
        "version": None,
    }
    _write(folder / "run.json", json.dumps(meta, indent=2) + "\n")
    return _advance(folder, definition_path)


def step(
    folder: Path,
    agent_id: str | None = None,
    answer: str = "",
    *,
    definition_path: Path = LOGIC_DEFINITION_PATH,
) -> str:
    """Record `answer` as the answer of `agent_id` to the open step and return the next open step.

    Without an agent id nothing is recorded and the open step is returned again.
    """
    run = _Run(folder)
    if run.meta["state"] == "agreed":
        if agent_id:
            raise RecordError("the run is finished")
        return _closing(run)
    if not agent_id:
        return _advance(folder, definition_path)
    answer = answer.replace("\r\n", "\n").replace("\r", "\n")
    if not answer.strip():
        raise RecordError("no answer on standard input")
    number, position = run.meta["open"]["number"], run.meta["open"]["position"]
    agents: dict[str, str] = run.meta["agents"]
    if agents.get(position, agent_id) != agent_id:
        raise RecordError(f"{position} is agent {agents[position]} in this run")
    if any(held == agent_id for other, held in agents.items() if other != position):
        raise RecordError(f"agent {agent_id} holds another position in this run")
    agents[position] = agent_id
    _write(run.files(number, position)[1], answer)
    run.meta["steps"].append(
        {
            "number": number,
            "position": position,
            "agent": agent_id,
            "answered": datetime.now(UTC).isoformat(timespec="seconds"),
            "sha256": _digest(answer),
        }
    )
    run.save()
    return _advance(folder, definition_path)


def _advance(folder: Path, definition_path: Path) -> str:
    run = _Run(folder)
    router = Router(
        _Client(run, "designer"),
        _Client(run, "logic"),
        _Client(run, "audit"),
        definition_path=definition_path,
    )
    try:
        outcome = router.run(
            run.meta["run_id"],
            _read(folder / "task.md"),
            designer_brief=_optional(folder / "designer-brief.md"),
            audit_brief=_optional(folder / "audit-brief.md"),
        )
    except _OpenStep as open_step:
        number, position = open_step.number, open_step.position
        run.meta["open"] = {"number": number, "position": position}
        run.save()
        return "\n".join(
            [
                f"RUN: {folder}",
                f"STEP: {number}",
                f"POSITION: {position}",
                f"MODEL: {run.meta['models'][position]}",
                f"AGENT: {run.meta['agents'].get(position, 'NEW')}",
                "TEXT:",
                _read(run.files(number, position)[0]),
            ]
        )
    _write(folder / "result.md", outcome.agreed_proposal)
    run.meta.update(state="agreed", version=outcome.version, open=None)
    run.save()
    return _closing(run)


def _closing(run: _Run) -> str:
    return "\n".join(
        [
            f"RUN: {run.folder}",
            "STATUS: agreed",
            f"VERSION: {run.meta['version']}",
            f"RESULT: {run.folder / 'result.md'}",
        ]
    )


def _required(path: Path, name: str) -> str:
    if not path.is_file() or not _read(path).strip():
        raise RecordError(f"missing input: {name}")
    return _read(path)


def _optional(path: Path) -> str:
    return _read(path) if path.is_file() else ""


def _read(path: Path) -> str:
    return path.read_text(encoding="utf-8")


def _write(path: Path, text: str) -> None:
    path.write_text(text, encoding="utf-8", newline="\n")


def _digest(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()
