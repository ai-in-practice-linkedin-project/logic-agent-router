# ADR-0009: The script only adds to its files, and no message is a file

- **Status:** Accepted by the owner on 2026-12-25

## Context
A run used to get a folder with two files for every step, and the command `start` took its texts as files. The
record was also rewritten at every step and compared with its earlier state.

## Decision
Decisions of the owner. Records are written the way logs are: a line is added at the end and nothing is rewritten.
Communication by files is removed from the script: every text comes in on standard input or goes out in the
command's output. A run does not get a pile of files. The comparison of a record with its earlier state is removed
from the code.

## Consequences
`start` takes its texts as one JSON object on standard input. A run adds one line for every text and every answer
(ADR-0011 says where). The agreed proposal is printed in the output and is the last line of the run's record; there
is no result file.
