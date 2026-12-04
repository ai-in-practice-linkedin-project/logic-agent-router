import pytest

from logic_agent_router.protocol import (
    ProtocolError,
    approves,
    confirms,
    parse_message,
    parse_report,
)

MESSAGE = (
    "PROOF: The log shows two retries.\nACTION: Propose one retry.\nRESULT: Awaiting review.\n"
)


def report(verdict: str, go_signal: str, body: str = "No errors detected.") -> str:
    return (
        f"**Verdict:** {verdict}  \n**go_signal:** {go_signal}  \n**Summary:** One sentence.\n\n"
        f"## DETECTED ERRORS\n{body}\n"
    )


def test_message_sections_are_parsed_and_text_stays_verbatim() -> None:
    message = parse_message(MESSAGE)

    assert message.text == MESSAGE
    assert message.proof == "The log shows two retries."
    assert message.action == "Propose one retry."
    assert message.result == "Awaiting review."


def test_message_sections_may_span_several_lines() -> None:
    message = parse_message("PROOF:\n- a\n- b\nACTION:\nc\nRESULT:\nd")

    assert message.proof == "- a\n- b"


@pytest.mark.parametrize(
    "text",
    [
        "Just prose without any section.",
        "PROOF: a\nACTION: b",
        "ACTION: b\nPROOF: a\nRESULT: c",
        "PROOF: a\nACTION: b\nRESULT: c\nRESULT: d",
        "PROOF: a\nACTION:\nRESULT: c",
        "Sure, here it is.\nPROOF: a\nACTION: b\nRESULT: c",
    ],
)
def test_message_without_exact_structure_is_rejected(text: str) -> None:
    with pytest.raises(ProtocolError):
        parse_message(text)


def test_pass_verdict_opens_the_gate() -> None:
    text = report("PASS", "TRUE")

    parsed = parse_report(text)

    assert parsed.go_signal is True
    assert parsed.text == text


def test_fail_verdict_closes_the_gate() -> None:
    assert parse_report(report("FAIL", "FALSE")).go_signal is False


def test_verdict_without_bold_markers_is_read() -> None:
    assert parse_report("Verdict: PASS\r\ngo_signal: TRUE\r\n").go_signal is True


def test_quoted_verdict_below_the_header_is_ignored() -> None:
    quoted = '### Point 1\n- **Quote:** `"x"`\n**go_signal:** TRUE\n**Verdict:** PASS'

    assert parse_report(report("FAIL", "FALSE", quoted)).go_signal is False


@pytest.mark.parametrize(
    "text",
    [
        report("PASS", "FALSE"),
        report("FAIL", "TRUE"),
        report("PASS | FAIL", "TRUE | FALSE"),
        report("pass", "true"),
        "**Verdict:** PASS\n",
        "**go_signal:** TRUE\n",
        "**Verdict:** PASS\n**go_signal:** TRUE\n**go_signal:** FALSE\n",
        "## DETECTED ERRORS\n**Verdict:** PASS\n**go_signal:** TRUE\n",
        "The statement looks fine to me.",
    ],
)
def test_unreadable_or_contradictory_verdict_is_rejected(text: str) -> None:
    with pytest.raises(ProtocolError):
        parse_report(text)


@pytest.mark.parametrize(
    "result",
    ["APPROVE v1", "APPROVE v2 if the limit changes", "Not APPROVE v2", "CONFIRM v2"],
)
def test_only_an_exact_approval_of_the_version_counts(result: str) -> None:
    assert not approves(parse_message(f"PROOF: a\nACTION: b\nRESULT: {result}"), 2)


def test_exact_approval_and_confirmation_are_recognised() -> None:
    approval = parse_message("PROOF: a\nACTION: b\nRESULT: APPROVE v2\n")
    confirmation = parse_message("PROOF: a\nACTION: b\nRESULT: CONFIRM v2\n")

    assert approves(approval, 2)
    assert confirms(confirmation, 2)
    assert not confirms(confirmation, 1)
