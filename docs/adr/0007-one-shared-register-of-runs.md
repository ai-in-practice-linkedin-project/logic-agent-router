# ADR-0007: One shared register of runs

- **Status:** Accepted by the owner on 2026-12-25; not built yet

## Context
Every run has its own folder with its full record, written by the router script. Two things are missing. An
assistant can say that it used the Logic Agent although it only invented one, and nothing checks such a claim
automatically. And a run can be found only by opening the run folders one after another.

## Decision
Architectural decision of the owner: the router keeps one shared register of all runs, for two purposes only:

1. an automatic check that the router and the Logic Agent were really used, and that a claimed run is not fiction;
2. searching in one collection.

The router script writes the register and only adds to it. An entry names its run, so it leads to the run folder
that holds the full record of that run.

## Consequences
The register is not built yet, so the README does not describe it. What an entry holds, how the check is run and
how the register file is protected are decided when it is built.
