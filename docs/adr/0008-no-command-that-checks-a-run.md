# ADR-0008: No command that checks a run at this stage

- **Status:** Accepted by the owner on 2026-12-25

## Context
The register (ADR-0007) is there to tell a real run from an invented one. A command was considered that would take
a run, replay it from its record and compare it with the register.

## Decision
Architectural decision of the owner, with its reason.

1. A command that checks a run against the register is not built now.
   **Why:** when a chat only invents that it ran the router, nothing exists from which the check could be started,
   because nobody knows that there is something to check. A real run is already told from an invented one by the
   register itself (ADR-0007).

## Consequences
Whether a claimed run is real is read from the register: a run that the register does not name did not go through
the router. The router keeps no code that compares a record with an earlier state of it.
