# ADR-0014: An approval passes the Logic Agent and carries its justification

- **Status:** Accepted by the owner on 2026-12-25

## Context
Until now an approval of the Audit Agent went straight to the Designer. It was the only message of a run that the
Logic Agent did not judge, and it is the message that leads to the end of the run. An approval can be illogical like
any other message. It could also say next to nothing: the three sections with "APPROVE vN" as the result show that
the agent answered, not that it examined anything.

## Decision
Decisions of the owner. Each has its reason.

1. An approval of the Audit Agent goes through the Logic Agent like every other message and reaches the Designer
   only after a pass.
   **Why:** an approval can be completely illogical, like any other message, and it is the message that ends the
   run. Until now it was the only message that nobody judged.
2. Its attempt number starts at 1 and grows by one only when the Logic Agent rejects it and the Audit Agent sends
   it again.
   **Why:** this is the rule for k of every message, and an approval is now a message like the others.
3. A message in which the Audit Agent approves has four sections. After PROOF, ACTION and RESULT comes
   JUSTIFICATION: the reason for the approval, which is the result of the audit.
   **Why:** an audit cannot be a bare "OK", because then nothing shows that the model examined anything.
4. The Logic Agent definition is not changed for this.
   **Why:** the reports of the Logic Agent will be audited by a second Logic Agent, and that is the safeguard on
   that side. Here only the router has to change.

## Consequences
The router has no way around the Logic Agent any more: every message is judged. A run that ends at once now takes
six steps and not five. An approval without the fourth section, or with an empty one, goes back to the Audit Agent
with a fixed notice before the Logic Agent or the Designer sees it. The fourth section belongs to the approval
only: any other message that has it goes back to its author. The script checks that the justification is there and
not empty; whether it is sound is for the Logic Agent to judge, which gets the whole approval, the justification
included. Only the router changes. The Logic Agent definition stays as it is.
