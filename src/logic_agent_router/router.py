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
from logic_agent_router.prompts import Passed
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
        searcher: AnalysisClient | None = None,
        definition_path: Path = LOGIC_DEFINITION_PATH,
    ) -> None:
        self._senders: dict[Sender, AnalysisClient] = {"designer": designer, "audit": audit}
        self._logic = logic
        self._searcher = searcher
        self._definition = definition_path.read_text(encoding="utf-8")

    def run(
        self,
        task_id: str,
        task: str,
        *,
        designer_brief: str = "",
        audit_brief: str = "",
        today: str = "",
    ) -> Outcome:
        """Negotiate one proposal for the task.

        A brief says who an agent is in this run and reaches only that agent. Without one, the
        agent decides that for itself.

        With `today`, the date of the day, the work begins with the Searcher: it looks for
        sources on the web, and its list goes once to the Designer and once to the Audit Agent,
        each in its first text. The list does not go to the Logic Agent or through the gate
        (ADR-0016).

        Agreement needs all of: the Audit Agent approves the current version, the approval passes
        the gate, the Designer confirms that version, the confirmation passes the gate. Every
        message goes through the gate, an approval too, and an approval carries its justification
        as a fourth section (ADR-0014). The Designer gets an approval without the task and the
        proposal, which it has.

        Feedback follows every verdict (ADR-0013): a message that passed travels with the Logic
        Agent's report on it, and its author gets that report with the next text.
        """
        briefs: dict[Sender, str] = {"designer": designer_brief, "audit": audit_brief}
        log: list[Submission] = []
        version = 1
        previous_review: Passed | None = None
        sources = self._search(task_id, task, today)
        first = prompts.sourced(sources, prompts.first_proposal(task))
        proposal = self._send(task_id, "designer", briefs, first, log)

        while True:
            review = prompts.sourced(
                sources, prompts.review(task, version, proposal, previous_review)
            )
            sources = ""
            audit = self._send(
                task_id, "audit", briefs, review, log, approval=partial(approves, version=version)
            )

            approved = approves(audit.message, version)
            if approved:
                answer = prompts.confirmation(version, audit, proposal)
            else:
                answer = prompts.revision(task, version, proposal, audit)
            reply = self._send(task_id, "designer", briefs, answer, log)
            if approved and confirms(reply.message, version):
                return _outcome(version, log, proposal.message)

            # Anything but an exact confirmation is a new version and voids the approval.
            version += 1
            proposal = reply
            previous_review = audit

    def _search(self, task_id: str, task: str, today: str) -> str:
        """The Searcher's list of sources, or nothing when the run has no search."""
        if not today:
            return ""
        if self._searcher is None:
            raise ValueError("a search needs a Searcher")
        return _ask(self._searcher, f"{task_id}:research", prompts.research(task, today), 1)

    def _send(
        self,
        task_id: str,
        sender: Sender,
        briefs: dict[Sender, str],
        prompt: str,
        log: list[Submission],
        approval: Callable[[Message], bool] | None = None,
    ) -> Passed:
        """Take a new message from the sender through the gate.

        `approval` says whether a message of this sender approves the current version; without
        it no message of the sender is an approval.

        Every new message starts at k = 1; k grows only when the Logic Agent fails it, and has no
        limit. Returns the unchanged message once it passes, with the report that let it pass.
        An answer without the required structure goes back to its author and is not an attempt.
        """
        previous: tuple[Message, LogicReport] | None = None
        for k in count(1):
            if previous is not None:
                prompt = prompts.correction(k, *previous)
            trace = f"{task_id}:{len(log) + 1}"
            message = self._message(
                f"{trace}:{sender}", sender, briefs[sender], prompt, k, approval
            )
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
                return Passed(message, report)
            previous = (message, report)
        raise AssertionError("unreachable: count() never ends")

    def _message(
        self,
        trace: str,
        sender: Sender,
        brief: str,
        prompt: str,
        k: int,
        approval: Callable[[Message], bool] | None,
    ) -> Message:
        """Ask the sender until its answer has the message structure.

        An approval must have a justification that is not empty; any other message must have no
        such section (ADR-0014).
        """
        while True:
            answer = _ask(self._senders[sender], trace, prompts.briefed(brief, prompt), k)
            try:
                message = parse_message(answer)
            except ProtocolError:
                prompt = prompts.malformed_message()
                continue
            if approval is not None and approval(message):
                if message.justification:
                    return message
                prompt = prompts.unjustified_approval()
            elif message.justification is None:
                return message
            else:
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
