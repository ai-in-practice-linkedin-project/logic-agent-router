import io
import json
import sys
from functools import partial
from pathlib import Path

import pytest

from logic_agent_router import prompts
from logic_agent_router.__main__ import main
from logic_agent_router.record import RecordError, start, step

DEFINITION = Path(__file__).parent / "fixtures" / "definition_stub.md"
TASK = "Choose a retry policy for the nightly job."
CLEAN_REPORT = "**Verdict:** PASS\n**go_signal:** TRUE\n**Summary:** Clean.\n"
DRAFT = "PROOF: draft one\nACTION: Propose.\nRESULT: Awaiting review.\n"
APPROVE_1 = "PROOF: limit is present\nACTION: Propose.\nRESULT: APPROVE v1\n"
CONFIRM_1 = "PROOF: same text\nACTION: Propose.\nRESULT: CONFIRM v1\n"
MODELS = {"designer": "model-d", "logic": "model-l", "audit": "model-a"}
AGENTS = {"designer": "agent-d", "logic": "agent-l", "audit": "agent-a"}


def begin(tmp_path: Path, **changes: object) -> str:
    """Start a run in a temporary folder; `changes` replace single arguments of `start`."""
    texts = {"task.md": TASK, "question.md": "Split? Models?", "answer.md": "One run, defaults."}
    for name, text in texts.items():
        (tmp_path / name).write_text(text, encoding="utf-8")
    arguments: dict[str, object] = {
        "task_file": tmp_path / "task.md",
        "start_question_file": tmp_path / "question.md",
        "start_answer_file": tmp_path / "answer.md",
        "point": 1,
        "points": 1,
        "models": dict(MODELS),
        "runs_dir": tmp_path / "runs",
        "definition_path": DEFINITION,
    }
    arguments.update(changes)
    return start(**arguments)  # type: ignore[arg-type]


def fields(printed: str) -> dict[str, str]:
    """The named lines of a command's output; `TEXT` is everything after the line `TEXT:`."""
    head, _, text = printed.partition("\nTEXT:\n")
    return dict(line.split(": ", 1) for line in head.splitlines()) | {"TEXT": text}


def answer(printed: str, text: str, agent: str | None = None) -> str:
    """Give the answer to the open step and record it as the agent of that position."""
    step_fields = fields(printed)
    return step(
        Path(step_fields["RUN"]),
        agent or AGENTS[step_fields["POSITION"]],
        text,
        definition_path=DEFINITION,
    )


def command(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    arguments: list[str],
    stdin: bytes = b"",
) -> tuple[int, str]:
    """Run the command line with `stdin` as its standard input; return exit code and output."""
    monkeypatch.setattr(
        "logic_agent_router.__main__.step", partial(step, definition_path=DEFINITION)
    )
    monkeypatch.setattr(sys, "stdin", io.TextIOWrapper(io.BytesIO(stdin)))
    code = main(arguments)
    return code, capsys.readouterr().out


def answer_file(run: Path, number: int, position: str) -> Path:
    return run / "steps" / f"{number:03d}-{position}-out.md"


def test_start_refuses_without_the_answer_to_the_start_question(tmp_path: Path) -> None:
    with pytest.raises(RecordError, match="the answer to the start question"):
        begin(tmp_path, start_answer_file=tmp_path / "missing.md")

    (tmp_path / "blank.md").write_text(" \n", encoding="utf-8")
    with pytest.raises(RecordError, match="the answer to the start question"):
        begin(tmp_path, start_answer_file=tmp_path / "blank.md")

    assert not (tmp_path / "runs").exists()


def test_start_refuses_without_a_model_for_every_position(tmp_path: Path) -> None:
    with pytest.raises(RecordError, match="the model for logic"):
        begin(tmp_path, models={"designer": "model-d", "logic": " ", "audit": "model-a"})


def test_start_refuses_a_point_outside_the_points(tmp_path: Path) -> None:
    with pytest.raises(RecordError, match="a point number"):
        begin(tmp_path, point=3, points=2)


def test_the_router_names_every_step_and_the_result_comes_only_after_agreement(
    tmp_path: Path,
) -> None:
    answers = {
        "designer": [DRAFT, CONFIRM_1],
        "logic": [CLEAN_REPORT, CLEAN_REPORT],
        "audit": [APPROVE_1],
    }
    printed = begin(tmp_path)
    first = fields(printed)
    run = Path(first["RUN"])

    assert first["TEXT"] == prompts.first_proposal(TASK)
    assert (run / "steps" / "001-designer-in.md").read_text(encoding="utf-8") == first["TEXT"]
    assert (first["STEP"], first["MODEL"], first["AGENT"]) == ("1", "model-d", "NEW")

    order = []
    while "STATUS: agreed" not in printed:
        position = fields(printed)["POSITION"]
        order.append(position)
        assert not (run / "result.md").exists()
        printed = answer(printed, answers[position].pop(0))

    assert order == ["designer", "logic", "audit", "designer", "logic"]
    assert fields(printed)["VERSION"] == "1"
    assert (run / "result.md").read_text(encoding="utf-8") == DRAFT
    assert answer_file(run, 1, "designer").read_text(encoding="utf-8") == DRAFT
    assert (run / "start-answer.md").read_text(encoding="utf-8") == "One run, defaults."
    assert step(run, definition_path=DEFINITION) == printed


def test_a_position_keeps_one_agent_for_the_whole_run(tmp_path: Path) -> None:
    printed = begin(tmp_path)
    for text in (DRAFT, CLEAN_REPORT, APPROVE_1):
        printed = answer(printed, text)
    again = fields(printed)

    assert (again["POSITION"], again["AGENT"]) == ("designer", "agent-d")
    with pytest.raises(RecordError, match="designer is agent agent-d in this run"):
        answer(printed, CONFIRM_1, agent="agent-x")
    assert fields(answer(printed, CONFIRM_1))["POSITION"] == "logic"


def test_one_agent_cannot_hold_two_positions(tmp_path: Path) -> None:
    printed = answer(begin(tmp_path), DRAFT)

    with pytest.raises(RecordError, match="agent agent-d holds another position"):
        answer(printed, CLEAN_REPORT, agent="agent-d")


def test_a_step_without_an_answer_stays_open(tmp_path: Path) -> None:
    printed = begin(tmp_path)
    run = Path(fields(printed)["RUN"])

    assert step(run, definition_path=DEFINITION) == printed
    record = (run / "run.json").read_bytes()
    for nothing in ("", " \r\n"):
        with pytest.raises(RecordError, match="no answer on standard input"):
            step(run, "agent-d", nothing, definition_path=DEFINITION)
    assert (run / "run.json").read_bytes() == record
    assert not answer_file(run, 1, "designer").exists()


def test_an_answer_is_not_recorded_without_the_id_of_its_agent(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    printed = begin(tmp_path)
    run = Path(fields(printed)["RUN"])

    code, output = command(monkeypatch, capsys, ["step", "--run", str(run)], DRAFT.encode())

    assert (code, output) == (0, printed + "\n")
    assert json.loads((run / "run.json").read_text(encoding="utf-8"))["steps"] == []
    assert not answer_file(run, 1, "designer").exists()


def test_a_malformed_answer_comes_back_as_the_next_step(tmp_path: Path) -> None:
    printed = answer(begin(tmp_path), "Just prose.")
    returned = fields(printed)

    assert (returned["STEP"], returned["POSITION"]) == ("2", "designer")
    assert returned["TEXT"] == prompts.malformed_message()
    assert fields(answer(printed, DRAFT))["POSITION"] == "logic"


def test_a_changed_record_is_refused(tmp_path: Path) -> None:
    printed = begin(tmp_path)
    run = Path(fields(printed)["RUN"])
    answer(printed, DRAFT)

    answer_file(run, 1, "designer").write_text(DRAFT + "One more claim.", encoding="utf-8")

    with pytest.raises(RecordError, match="the run record was changed"):
        step(run, definition_path=DEFINITION)


def test_an_answer_with_crlf_and_polish_letters_is_recorded_and_replays(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    printed = begin(tmp_path)
    run = Path(fields(printed)["RUN"])
    draft = "PROOF: zażółć gęślą jaźń\nACTION: Propose.\nRESULT: Awaiting review.\n"
    step_command = ["step", "--run", str(run)]

    code, output = command(
        monkeypatch,
        capsys,
        [*step_command, "--agent-id", "agent-d"],
        draft.replace("\n", "\r\n").encode("utf-8"),
    )

    assert code == 0
    assert fields(output)["POSITION"] == "logic"
    assert "zażółć gęślą jaźń" in fields(output)["TEXT"]
    assert answer_file(run, 1, "designer").read_bytes() == draft.encode("utf-8")
    assert command(monkeypatch, capsys, step_command) == (0, output)


def test_the_command_prints_a_refusal_and_fails(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert main(["step", "--run", str(tmp_path)]) == 1
    assert capsys.readouterr().out.startswith("REFUSED: no run record in ")
