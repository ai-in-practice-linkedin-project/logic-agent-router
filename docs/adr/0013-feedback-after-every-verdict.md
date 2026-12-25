# ADR-0013: Feedback after every verdict; a verdict always has its proof

- **Status:** Accepted by the owner on 2026-12-25
- **Kind:** strategic decision

## Context
In a recorded run the author of a message learned something only when the Logic Agent rejected it: the message came
back with the report. After a pass nobody was told anything. The message simply went on, the author never saw the
report, and the addressee got the message without it. A report with the verdict `PASS` held one sentence of summary
and no reasons, so the record of a run could show that a message passed but not why.

## Decision
Strategic decisions of the owner. Each has its reason.

1. Feedback is given always: the reasons of the Logic Agent travel with every verdict, the positive one as well as
   the negative one.
   **Why:** an agent that is told nothing after a pass has nothing to learn from and repeats what it already had.
   In the recorded run nobody was told anything after a pass.
2. A pass is justified, which means it carries its proof; there is always a proof.
   **Why:** a verdict without reasons cannot be audited: neither the owner nor a later auditor of the Logic Agent
   can tell a pass that was examined from a pass that was waved through.
3. Who receives a message that passed the Logic Agent has the duty to analyse it according to its instructions and
   may then at most carry it out or examine it further.
   **Why:** a message that passed is sound in its logic, so its addressee has no ground to set it aside unread or
   to reject it without an examination. What is left to do with it is to act on it or to look into it further.

## Consequences
The router hands the report of the Logic Agent on after a pass as it does after a rejection: to the addressee
together with the message, and to the author with the author's next text. The text for the addressee states the
duty above. After the last report of a run nobody is asked again, so that report lies only in the record of the
run. The Logic Agent definition is not changed for this decision: the owner plans a second Logic Agent that
audits the first, and that is the safeguard for the content of its reports.
