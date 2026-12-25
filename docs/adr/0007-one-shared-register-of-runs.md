# ADR-0007: One shared register of runs

- **Status:** Accepted by the owner on 2026-12-25

## Context
Every run has its own full record, written by the router script. Two things are missing. An
assistant can say that it used the Logic Agent although it only invented one, and nothing checks such a claim
automatically. And a run can be found only by opening the run folders one after another.

## Decision
Architectural decisions of the owner. Each has its reason.

1. The router keeps one shared register of all runs.
   **Why:** an assistant often says that it used the Logic Agent, and it later turns out that it invented one. A
   register that only the router script writes shows which runs really went through the router: a run that it does
   not name did not.
2. The register serves two purposes only: the automatic check that a claimed run is real, and searching in one
   collection.
   **Why:** these are the two cases in which it is needed. The router is a deterministic gate that never records an
   approval it did not get, so the register does not have to prove what the router wrote. And one collection is
   searched faster than run folders opened one after another.
3. The router script writes the register and only adds to it, and an entry names its run.
   **Why:** an entry that an assistant could write would prove nothing. The name of the run leads from the short
   entry to the full record of that run.

## Consequences
The README describes what an entry holds. No command checks a run against the register at this stage (ADR-0008).
The script only adds to the register (ADR-0009); the conversations themselves lie in one file beside it
(ADR-0011); where both lie and how they are protected is ADR-0010.
