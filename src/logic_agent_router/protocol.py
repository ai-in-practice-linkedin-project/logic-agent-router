"""Deterministic parsing of agent messages and Logic Agent verdicts. No model calls."""

import re

from pydantic import BaseModel, ConfigDict

_SECTION_NAMES = ("PROOF", "ACTION", "RESULT")
_JUSTIFICATION = "JUSTIFICATION"
_SECTION_HEADER = re.compile(rf"^({'|'.join((*_SECTION_NAMES, _JUSTIFICATION))}):", re.MULTILINE)


class ProtocolError(ValueError):
    """A model output does not follow the protocol, so nothing is delivered."""


class Message(BaseModel):
    """A PROOF / ACTION / RESULT message. `text` is the verbatim original.

    `justification` is the fourth section, which only an approval has (ADR-0014): None when the
    message has no such section, and its text, which may be empty, when it has one.
    """

    model_config = ConfigDict(frozen=True)

    text: str
    proof: str
    action: str
    result: str
    justification: str | None = None


class LogicReport(BaseModel):
    """A Logic Agent report with its parsed gate decision."""

    model_config = ConfigDict(frozen=True)

    go_signal: bool
    text: str


def parse_message(text: str) -> Message:
    """Require the sections PROOF, ACTION and RESULT, once each, in order and non-empty.

    A section JUSTIFICATION may follow them, once. Whether a message must or must not have it
    depends on whether it is an approval, which the router decides.
    """
    headers = list(_SECTION_HEADER.finditer(text))
    found = tuple(header.group(1) for header in headers)
    if found not in (_SECTION_NAMES, (*_SECTION_NAMES, _JUSTIFICATION)) or (
        text[: headers[0].start()].strip()
    ):
        raise ProtocolError("A message must consist of PROOF:, ACTION: and RESULT: sections.")

    ends = [header.start() for header in headers[1:]] + [len(text)]
    proof, action, result, *rest = (
        text[header.end() : end].strip() for header, end in zip(headers, ends, strict=True)
    )
    if not (proof and action and result):
        raise ProtocolError("PROOF, ACTION and RESULT must not be empty.")
    return Message(
        text=text, proof=proof, action=action, result=result, justification=next(iter(rest), None)
    )


def parse_report(text: str) -> LogicReport:
    """Read the verdict from the report header, the part before the first `## ` heading.

    Quotes of the audited message appear below that heading, so they cannot set the verdict.
    """
    header = re.split(r"^## ", text, maxsplit=1, flags=re.MULTILINE)[0]
    verdict = _header_value(header, "Verdict", ("PASS", "FAIL"))
    go_signal = _header_value(header, "go_signal", ("TRUE", "FALSE"))
    if (verdict == "PASS") != (go_signal == "TRUE"):
        raise ProtocolError(f"Verdict {verdict} contradicts go_signal {go_signal}.")
    return LogicReport(go_signal=go_signal == "TRUE", text=text)


def approves(message: Message, version: int) -> bool:
    """True only if the whole RESULT section approves exactly this version."""
    return message.result == f"APPROVE v{version}"


def confirms(message: Message, version: int) -> bool:
    """True only if the whole RESULT section confirms exactly this version."""
    return message.result == f"CONFIRM v{version}"


def _header_value(header: str, name: str, allowed: tuple[str, str]) -> str:
    lines: list[str] = re.findall(rf"^(?:\*\*)?{name}:(?:\*\*)?(.*)$", header, re.MULTILINE)
    values = [line.strip() for line in lines]
    if len(values) != 1 or values[0] not in allowed:
        raise ProtocolError(
            f"A logic report needs exactly one '{name}:' line with {allowed[0]} or {allowed[1]}."
        )
    return values[0]
