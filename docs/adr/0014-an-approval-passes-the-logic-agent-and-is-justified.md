# ADR-0014: An approval passes the Logic Agent and carries its justification

- **Status:** Accepted by the owner on 2026-12-25

## Context
Until now an approval of the Audit Agent went straight to the Designer. It was the only message of a run that the
Logic Agent did not judge, and it is the message that leads to the end of the run. An approval can be illogical like
any other message. It could also say next to nothing: the three sections with "APPROVE vN" as the result show that
the agent answered, not that it examined anything.

## Decision
Decisions of the owner.

1. An approval of the Audit Agent goes through the Logic Agent like every other message. It reaches the Designer
   only after a pass. Its attempt number starts at 1 and grows by one only when the Logic Agent rejects it and the
   Audit Agent sends it again.
2. A message in which the Audit Agent approves has four sections. After PROOF, ACTION and RESULT comes
   JUSTIFICATION: the reason for the approval, which is the result of the audit. An audit cannot be a bare "OK",
   because then nothing shows that the agent examined anything.

## Consequences
The router has no way around the Logic Agent any more: every message is judged. A run that ends at once now takes
six steps and not five. An approval without the fourth section, or with an empty one, goes back to the Audit Agent
with a fixed notice before the Logic Agent or the Designer sees it. The fourth section belongs to the approval
only: any other message that has it goes back to its author. The script checks that the justification is there and
not empty; whether it is sound is for the Logic Agent to judge, which gets the whole approval, the justification
included. Only the router changes. The Logic Agent definition stays as it is.
