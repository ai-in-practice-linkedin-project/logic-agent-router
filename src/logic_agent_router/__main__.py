"""Commands for a chat session: `start` a run, then `step` through it."""

import argparse
import sys
from pathlib import Path

from logic_agent_router.record import RecordError, start, step


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="logic_agent_router")
    commands = parser.add_subparsers(dest="command", required=True)

    begin = commands.add_parser("start", help="create a run record and print the first step")
    for name in ("task-file", "start-question-file", "start-answer-file"):
        begin.add_argument(f"--{name}", type=Path, required=True)
    begin.add_argument("--point", type=int, required=True)
    begin.add_argument("--points", type=int, required=True)
    for name in ("designer-model", "logic-model", "audit-model"):
        begin.add_argument(f"--{name}", required=True)
    for name in ("designer-brief-file", "audit-brief-file"):
        begin.add_argument(f"--{name}", type=Path)

    advance = commands.add_parser(
        "step", help="record the answer given on standard input and print the next step"
    )
    advance.add_argument("--run", type=Path, required=True)
    advance.add_argument("--agent-id")

    args = parser.parse_args(argv)
    try:
        if args.command == "start":
            output = start(
                task_file=args.task_file,
                start_question_file=args.start_question_file,
                start_answer_file=args.start_answer_file,
                point=args.point,
                points=args.points,
                models={
                    "designer": args.designer_model,
                    "logic": args.logic_model,
                    "audit": args.audit_model,
                },
                designer_brief_file=args.designer_brief_file,
                audit_brief_file=args.audit_brief_file,
            )
        else:
            answer = sys.stdin.buffer.read().decode("utf-8-sig") if args.agent_id else ""
            output = step(args.run, args.agent_id, answer)
    except RecordError as refusal:
        _print(f"REFUSED: {refusal}")
        return 1
    _print(output)
    return 0


def _print(text: str) -> None:
    """Write UTF-8 bytes, whatever the code page of the console."""
    sys.stdout.buffer.write((text + "\n").encode("utf-8"))
    sys.stdout.buffer.flush()


if __name__ == "__main__":
    sys.exit(main())
