"""Code-based router between a Designer, a Logic Agent and an Audit Agent.

No model decides where a message goes: the router reads the Logic Agent's go_signal.
Designer and Audit Agent name two positions, one that proposes and one that approves, not two
fixed identities. Only the Logic Agent has a definition.
"""

from collections.abc import Callable
from functools import partial
from itertools import count
from pathlib import Path
from typing import Literal, Protocol

from pydantic import BaseModel, ConfigDict

from logic_agent_router import prompts
from logic_agent_router.protocol import (
    LogicReport,
    Message,
    ProtocolError,
    approves,
    confirms,
    parse_message,
    parse_report,
)
from logic_agent_router.schemas import AnalysisRequest, AnalysisResponse

LOGIC_DEFINITION_PATH = (
    Path(__file__).resolve().parents[2].parent
    / "logic-auditor/deliverables/logic-auditor-v0.7-rev5-minimized.md"
)

Sender = Literal["designer", "audit"]


class AnalysisClient(Protocol):
    """Any model adapter. Its answer text is read from `AnalysisResponse.rationale`."""

    def analyze(self, request: AnalysisRequest) -> AnalysisResponse: ...


class Submission(BaseModel):
    """One pass of a message through the logic gate."""

    model_config = ConfigDict(frozen=True)

    sender: Sender
    k: int
    message: str
    report: str
    delivered: bool


class Outcome(BaseModel):
    """How the work on one proposal ended."""

    model_config = ConfigDict(frozen=True)

    status: Literal["agreed"]
    version: int
    agreed_proposal: str
    submissions: tuple[Submission, ...]


class Router:
    """Works on one proposal at a time, from the first draft to agreement."""

    def __init__(
        self,
        designer: AnalysisClient,
        logic: AnalysisClient,
        audit: AnalysisClient,
        *,
        definition_path: Path = LOGIC_DEFINITION_PATH,
    ) -> None:
        self._senders: dict[Sender, AnalysisClient] = {"designer": designer, "audit": audit}
        self._logic = logic
        self._definition = definition_path.read_text(encoding="utf-8")

    def run(
        self, task_id: str, task: str, *, designer_brief: str = "", audit_brief: str = ""
    ) -> Outcome:
        """Negotiate one proposal for the task.

        A brief says who an agent is in this run and reaches only that agent. Without one, the
        agent decides that for itself.

        Agreement needs all of: the Audit Agent approves the current version, the Designer
        confirms that version, the confirmation passes the gate. An approval skips the gate and
        goes straight to the Designer, with nothing else, because the Designer has the proposal.
        """
        briefs: dict[Sender, str] = {"designer": designer_brief, "audit": audit_brief}
        log: list[Submission] = []
        version = 1
        previous_review: Message | None = None
        proposal = self._send(task_id, "designer", briefs, prompts.first_proposal(task), log)

        while True:
            review = prompts.review(task, version, proposal, previous_review)
            audit = self._send(
                task_id, "audit", briefs, review, log, skip_gate=partial(approves, version=version)
            )

            approved = approves(audit, version)
            if approved:
                answer = prompts.confirmation(version, audit)
            else:
                answer = prompts.revision(task, version, proposal, audit)
            reply = self._send(task_id, "designer", briefs, answer, log)
            if approved and confirms(reply, version):
                return _outcome(version, log, proposal)

            # Anything but an exact confirmation is a new version and voids the approval.
            version += 1
            proposal = reply
            previous_review = audit

    def _send(
        self,
        task_id: str,
        sender: Sender,
        briefs: dict[Sender, str],
        prompt: str,
        log: list[Submission],
        skip_gate: Callable[[Message], bool] | None = None,
    ) -> Message:
        """Take a new message from the sender through the gate.

        Every new message starts at k = 1; k grows only when the Logic Agent fails it, and has no
        limit. Returns the unchanged message once it passes. A message for which `skip_gate` is
        true is delivered without the gate and logged with an empty report. An answer without the
        required structure goes back to its author and is not an attempt.
        """
        previous: tuple[Message, LogicReport] | None = None
        for k in count(1):
            if previous is not None:
                prompt = prompts.correction(k, *previous)
            trace = f"{task_id}:{len(log) + 1}"
            message = self._message(f"{trace}:{sender}", sender, briefs[sender], prompt, k)
            if skip_gate is not None and skip_gate(message):
                log.append(
                    Submission(sender=sender, k=k, message=message.text, report="", delivered=True)
                )
                return message
            gate = prompts.gate(self._definition, k, message, previous)
            report = self._report(f"{trace}:logic", gate, k)
            log.append(
                Submission(
                    sender=sender,
                    k=k,
                    message=message.text,
                    report=report.text,
                    delivered=report.go_signal,
                )
            )
            if report.go_signal:
                return message
            previous = (message, report)
        raise AssertionError("unreachable: count() never ends")

    def _message(self, trace: str, sender: Sender, brief: str, prompt: str, k: int) -> Message:
        """Ask the sender until its answer has the message structure."""
        while True:
            answer = _ask(self._senders[sender], trace, prompts.briefed(brief, prompt), k)
            try:
                return parse_message(answer)
            except ProtocolError:
                prompt = prompts.malformed_message()

    def _report(self, trace: str, prompt: str, k: int) -> LogicReport:
        """Ask the Logic Agent until its report has a readable verdict."""
        while True:
            answer = _ask(self._logic, trace, prompt, k)
            try:
                return parse_report(answer)
            except ProtocolError:
                prompt = prompts.malformed_report()


def _ask(client: AnalysisClient, task_id: str, prompt: str, k: int) -> str:
    """Ask an agent. The request carries k, the attempt number the router counted."""
    return client.analyze(AnalysisRequest(task_id=task_id, input_text=prompt, k=k)).rationale


def _outcome(version: int, log: list[Submission], agreed: Message) -> Outcome:
    return Outcome(
        status="agreed",
        version=version,
        agreed_proposal=agreed.text,
        submissions=tuple(log),
    )
