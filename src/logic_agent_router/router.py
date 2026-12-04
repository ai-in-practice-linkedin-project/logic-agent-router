"""Code-based router between a Designer, a Logic Agent and an Audit Agent.

No model decides where a message goes: the router reads the Logic Agent's go_signal.
Designer and Audit Agent name two positions, one that proposes and one that approves, not two
fixed identities. Only the Logic Agent has a definition.
"""

from pathlib import Path
from typing import Literal, Protocol

from pydantic import BaseModel, ConfigDict

from logic_agent_router import prompts
from logic_agent_router.protocol import (
    LogicReport,
    Message,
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

    status: Literal["agreed", "k_limit", "version_limit"]
    version: int
    agreed_proposal: str | None
    submissions: tuple[Submission, ...]


class Router:
    """Works on one proposal at a time, from the first draft to agreement or a limit."""

    def __init__(
        self,
        designer: AnalysisClient,
        logic: AnalysisClient,
        audit: AnalysisClient,
        *,
        definition_path: Path = LOGIC_DEFINITION_PATH,
        max_k: int = 5,
        max_versions: int = 5,
    ) -> None:
        if max_k < 1 or max_versions < 1:
            raise ValueError("max_k and max_versions must be at least 1.")
        self._senders: dict[Sender, AnalysisClient] = {"designer": designer, "audit": audit}
        self._logic = logic
        self._definition = definition_path.read_text(encoding="utf-8")
        self._max_k = max_k
        self._max_versions = max_versions

    def run(
        self, task_id: str, task: str, *, designer_brief: str = "", audit_brief: str = ""
    ) -> Outcome:
        """Negotiate one proposal for the task.

        A brief says who an agent is in this run and reaches only that agent. Without one, the
        agent decides that for itself.

        Agreement needs all of: the Audit Agent approves the current version, the approval
        passes the gate, the Designer confirms that version, the confirmation passes the gate.
        """
        briefs: dict[Sender, str] = {"designer": designer_brief, "audit": audit_brief}
        log: list[Submission] = []
        version = 1
        previous_review: Message | None = None
        proposal = self._send(task_id, "designer", briefs, prompts.first_proposal(task), log)

        while proposal is not None:
            review = prompts.review(task, version, proposal, previous_review)
            audit = self._send(task_id, "audit", briefs, review, log)
            if audit is None:
                break

            approved = approves(audit, version)
            if not approved and version == self._max_versions:
                return _outcome("version_limit", version, log)

            ask = prompts.confirmation if approved else prompts.revision
            answer = ask(task, version, proposal, audit)
            reply = self._send(task_id, "designer", briefs, answer, log)
            if reply is None:
                break
            if approved and confirms(reply, version):
                return _outcome("agreed", version, log, proposal)
            if version == self._max_versions:
                return _outcome("version_limit", version, log)

            # Anything but an exact confirmation is a new version and voids the approval.
            version += 1
            proposal = reply
            previous_review = audit

        return _outcome("k_limit", version, log)

    def _send(
        self,
        task_id: str,
        sender: Sender,
        briefs: dict[Sender, str],
        prompt: str,
        log: list[Submission],
    ) -> Message | None:
        """Take a new message from the sender through the gate.

        Every new message starts at k = 1; k grows only when the Logic Agent fails it.
        Returns the unchanged message once it passes, or None if it never does.
        """
        previous: tuple[Message, LogicReport] | None = None
        for k in range(1, self._max_k + 1):
            if previous is not None:
                prompt = prompts.correction(k, *previous)
            trace = f"{task_id}:{len(log) + 1}"
            sent = prompts.briefed(briefs[sender], prompt)
            message = parse_message(_ask(self._senders[sender], f"{trace}:{sender}", sent))
            gate = prompts.gate(self._definition, k, message, previous)
            report = parse_report(_ask(self._logic, f"{trace}:logic", gate))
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
        return None


def _ask(client: AnalysisClient, task_id: str, prompt: str) -> str:
    return client.analyze(AnalysisRequest(task_id=task_id, input_text=prompt)).rationale


def _outcome(
    status: Literal["agreed", "k_limit", "version_limit"],
    version: int,
    log: list[Submission],
    agreed: Message | None = None,
) -> Outcome:
    return Outcome(
        status=status,
        version=version,
        agreed_proposal=None if agreed is None else agreed.text,
        submissions=tuple(log),
    )
