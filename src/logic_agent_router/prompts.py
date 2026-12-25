"""Input text for every model call. Each builder takes only what that call needs.

The router gives the proposing and the judging agent no identity. Beyond the material, it states
only what routing depends on. Who an agent is comes from the optional brief of the run.
"""

from logic_agent_router.protocol import LogicReport, Message

MESSAGE_FORMAT = """Answer with one message in exactly this structure, with nothing before it:
PROOF: <the evidence that the actions below bring the result below>
ACTION: <the actions that will be taken>
RESULT: <the effect expected from those actions>"""


def gate(
    definition: str,
    k: int,
    message: Message,
    previous: tuple[Message, LogicReport] | None,
) -> str:
    """Logic Agent: its definition, k, the statement and, for k > 1, what the freeze needs."""
    blocks = [definition, f"k = {k}"]
    if previous is not None:
        previous_message, previous_report = previous
        blocks.append(_block("PREVIOUS STATEMENT", previous_message.text))
        blocks.append(_block("REPORT ON THE PREVIOUS STATEMENT", previous_report.text))
    blocks.append(_block("STATEMENT TO ASSESS", message.text))
    return "\n\n".join(blocks)


def correction(k: int, message: Message, report: LogicReport) -> str:
    """Sender of a failed message: only that message and the report on it."""
    return "\n\n".join(
        [
            f"The Logic Agent returned your message. Resubmit it with k = {k}.\n"
            "Correct only the fragments flagged in the report. "
            "Add no new content and change nothing else.",
            MESSAGE_FORMAT,
            _block("YOUR MESSAGE", message.text),
            _block("LOGIC REPORT", report.text),
        ]
    )


def malformed_message() -> str:
    """Author of an answer without the message structure: a fixed notice and the structure."""
    return "\n\n".join(
        [
            "Your answer was not passed on, because it does not have the required structure. "
            "Send it again.",
            MESSAGE_FORMAT,
        ]
    )


def malformed_report() -> str:
    """Logic Agent after a report without a readable verdict: a fixed notice and the rule."""
    return (
        'Your report was not read. Its header, the part before the first "## " heading, must have '
        'exactly one "Verdict:" line with PASS or FAIL and exactly one "go_signal:" line with '
        "TRUE or FALSE, and the two must agree. Send the report again."
    )


def briefed(brief: str, prompt: str) -> str:
    """Put the run's description of an agent, verbatim, before that agent's input."""
    return f"{_block('YOUR BRIEF', brief)}\n\n{prompt}" if brief else prompt


def first_proposal(task: str) -> str:
    return "\n\n".join(
        [
            "Send one proposal for the task.",
            MESSAGE_FORMAT,
            _block("TASK", task),
        ]
    )


def review(task: str, version: int, proposal: Message, previous_review: Message | None) -> str:
    blocks = [
        f"This is proposal v{version}.\n"
        f"To approve exactly this version, make the whole RESULT section: APPROVE v{version}\n"
        "Any other RESULT means it is not approved.",
        MESSAGE_FORMAT,
        _block("TASK", task),
        _block(f"PROPOSAL v{version}", proposal.text),
    ]
    if previous_review is not None:
        blocks.append(_block("YOUR PREVIOUS MESSAGE", previous_review.text))
    return "\n\n".join(blocks)


def revision(task: str, version: int, proposal: Message, reply: Message) -> str:
    return _answer_to_proposal(
        f"Proposal v{version} was not approved.\n"
        f"Your answer is read as proposal v{version + 1}, so send it in full.",
        task,
        version,
        proposal,
        reply,
    )


def confirmation(version: int, approval: Message) -> str:
    """Designer after an approval: only the approval, because the Designer has the proposal."""
    return "\n\n".join(
        [
            f"Proposal v{version} was approved.\n"
            f"To confirm exactly this version, make the whole RESULT section: CONFIRM v{version}\n"
            f"Any other answer is read as proposal v{version + 1}, so send it in full.",
            MESSAGE_FORMAT,
            _block("APPROVAL", approval.text),
        ]
    )


def _answer_to_proposal(
    notice: str, task: str, version: int, proposal: Message, reply: Message
) -> str:
    return "\n\n".join(
        [
            notice,
            MESSAGE_FORMAT,
            _block("TASK", task),
            _block(f"PROPOSAL v{version}", proposal.text),
            _block("REPLY TO IT", reply.text),
        ]
    )


def _block(title: str, body: str) -> str:
    return f"=== {title} ===\n{body}"
