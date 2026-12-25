# ADR-0007: One shared register of runs

- **Status:** Accepted by the owner on 2026-12-25

## Context
Every run has its own full record, written by the router script. Two things are missing. An
assistant can say that it used the Logic Agent although it only invented one, and nothing checks such a claim
automatically. And a run can be found only by opening the run folders one after another.

## Decision
Architectural decision of the owner: the router keeps one shared register of all runs, for two purposes only:

1. an automatic check that the router and the Logic Agent were really used, and that a claimed run is not fiction;
2. searching in one collection.

The router script writes the register and only adds to it. An entry names its run, so it leads to the
full record of that run.

## Consequences
The README describes what an entry holds. No command checks a run against the register at this stage (ADR-0008).
The script only adds to the register (ADR-0009); the conversations themselves lie in one file beside it
(ADR-0011); where both lie and how they are protected is ADR-0010.
