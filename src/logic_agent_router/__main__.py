"""Commands for a chat session: `start`, `step` and `next` carry a run; `protect` guards it."""

import argparse
import json
import sys
from pathlib import Path

from logic_agent_router.protect import protect
from logic_agent_router.record import RecordError, next_point, start, step


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="logic_agent_router")
    commands = parser.add_subparsers(dest="command", required=True)

    begin = commands.add_parser(
        "start", help="open a run with the texts given on standard input and print the first step"
    )
    begin.add_argument("--sources", choices=("yes", "no"), required=True)
    for name in ("designer-model", "logic-model", "audit-model"):
        begin.add_argument(f"--{name}", required=True)

    advance = commands.add_parser(
        "step", help="record the answer given on standard input and print the next step"
    )
    advance.add_argument("--run", required=True)
    advance.add_argument("--agent-id")

    following = commands.add_parser(
        "next", help="add the next point of the task, given on standard input, to the run"
    )
    following.add_argument("--run", required=True)

    guard = commands.add_parser(
        "protect", help="Windows: let every account only read the register and add to it"
    )
    guard.add_argument("--data", type=Path)

    args = parser.parse_args(argv)
    try:
        if args.command == "start":
            output = start(
                texts=_texts(sys.stdin.buffer.read()),
                sources=args.sources == "yes",
                models={
                    "designer": args.designer_model,
                    "logic": args.logic_model,
                    "audit": args.audit_model,
                },
            )
        elif args.command == "step":
            answer = sys.stdin.buffer.read().decode("utf-8-sig") if args.agent_id else ""
            output = step(args.run, args.agent_id, answer)
        elif args.command == "next":
            output = next_point(args.run, _texts(sys.stdin.buffer.read()))
        else:
            output = protect(args.data)
    except RecordError as refusal:
        _print(f"REFUSED: {refusal}")
        return 1
    _print(output)
    return 0


def _texts(raw: bytes) -> dict[str, object]:
    """The texts of `start` or of `next`: one JSON object on standard input."""
    try:
        texts = json.loads(raw.decode("utf-8-sig"))
    except ValueError as error:
        raise RecordError("standard input is not a JSON object") from error
    if not isinstance(texts, dict):
        raise RecordError("standard input is not a JSON object")
    return texts


def _print(text: str) -> None:
    """Write UTF-8 bytes, whatever the code page of the console."""
    sys.stdout.buffer.write((text + "\n").encode("utf-8"))
    sys.stdout.buffer.flush()


if __name__ == "__main__":
    sys.exit(main())
