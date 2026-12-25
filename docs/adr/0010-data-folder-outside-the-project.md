# ADR-0010: One data folder outside the project, protected by one command

- **Status:** Proposed on 2026-12-25; waits for the owner

## Context
The owner asked where the register is kept so that the design is right, and how it is protected without anyone
creating a file by hand after downloading the project. A register inside the project folder would be lost with
the folder, and every copy of the project would have its own.

## Decision
The register and the file of conversations lie in one data folder of the computer, outside every project: on Windows
`C:\ProgramData\logic-agent-router`, elsewhere `~/.local/state/logic-agent-router`. The script creates the
folder itself at the first run, without administrator rights. The command `protect` then hands the folder and both
files to the administrators and leaves every other account the right to read the two files and to add to them.

## Consequences
A downloaded project works without any step by hand; protection is one command and one confirmation by an
administrator. The folder is shared by all accounts of the computer, so every account can read the conversations
of every other. Protection is built for Windows only at this stage.
