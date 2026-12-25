# ADR-0011: One shared file of conversations beside the register

- **Status:** Accepted by the owner on 2026-12-25

## Context
The register (ADR-0007) holds two short lines for a run and no conversation. The texts and answers of a run lay in
a file of their own for each run. The owner plans a second auditor that will later examine the decisions and
answers of the Logic Agent and of the Audit Agent across runs, and does not want a growing number of files.

## Decision
Decisions of the owner. Beside the shared register there is one shared file of conversations. Every run adds its
lines to it: its start, every text the router built, every answer and the agreement. Every line names its run. A
line names its sender and its addressee, always and only these two, each as an agent with its id, and k, the
attempt number that the router counted. What follows a statement is a new line; no line is filled in later. A
command takes the state of its run from the end of the file and never assumes that the last line is its own.

## Consequences
The data folder holds two files, `register.jsonl` and `conversations.jsonl`, and no file for a single run. A
command finds the lines of its run by the run id, reading back from the end of the file to the start of the run, so
a step costs the same however large the file is; the cost grows with the number of runs open at the same time
(ADR-0012). A start no longer looks for an earlier run of the same id; the id carries eight random digits instead
of four. Several chats add to the same file at the same time; a line is written with one call, so lines of
different runs follow each other and do not mix. An agent has no id before its first answer, so a line written
before that names its position only. The file grows by about 0.3 MB for a run.
