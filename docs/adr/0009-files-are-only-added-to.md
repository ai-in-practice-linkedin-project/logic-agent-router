# ADR-0009: The script only adds to its files, and no message is a file

- **Status:** Accepted by the owner on 2026-12-25

## Context
A run used to get a folder with two files for every step, and the command `start` took its texts as files. The
record was also rewritten at every step and compared with its earlier state.

## Decision
Decisions of the owner. Each has its reason.

1. Records are written the way logs are: a line is added at the end and nothing is rewritten.
   **Why:** every program writes its logs this way, and whoever adds something adds it at the end. What was written
   stays as it was written.
2. Communication by files is removed from the script: every text comes in on standard input or goes out in the
   command's output.
   **Why:** a message carried as a file makes the model write and read a file at every step, and that uses up its
   budget. What the script itself writes costs nothing, so the script may record everything.
3. A run does not get a pile of files.
   **Why:** a folder with files for every run makes no sense and breaks in the end, because Windows has limits for
   files and folders.
4. The comparison of a record with its earlier state is removed from the code.
   **Why:** no application checks whether a file still holds what it wrote, and such a check at every step would
   kill any system. Nobody but the script writes these files, and they are protected from being rewritten
   (ADR-0010).

## Consequences
`start` takes its texts as one JSON object on standard input. A run adds one line for every text and every answer
(ADR-0011 says where). The agreed proposal is printed in the output and is the last line of the run's record; there
is no result file.
