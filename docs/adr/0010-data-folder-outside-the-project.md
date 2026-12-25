# ADR-0010: One data folder outside the project, protected by one command

- **Status:** Accepted by the owner on 2026-12-25

## Context
The owner asked where the register is kept so that the design is right, and how it is protected without anyone
creating a file by hand after downloading the project. A register inside the project folder would be lost with
the folder, and every copy of the project would have its own.

## Decision
Decisions accepted by the owner. Each has its reason.

1. The register and the file of conversations lie in one data folder of the computer, outside every project.
   **Why:** a register inside a project folder is lost with the folder, and every copy of a project would have its
   own, while the register has to be one for all chats and all projects (ADR-0007).
2. On Windows the folder is `C:\ProgramData\logic-agent-router`, elsewhere `~/.local/state/logic-agent-router`.
   **Why:** `C:\ProgramData` is the place Windows gives to data that an application shares between the accounts of
   a computer. The folder of one account, `AppData\Local`, does not serve: a folder that a chat of the Claude
   desktop application creates there is a private copy that only that application sees (tried on 2026-12-25).
3. The script creates the folder itself at the first run, without administrator rights.
   **Why:** someone who downloads the project must not have to create anything by hand.
4. The command `protect` hands the folder and both files to the administrators and leaves every other account the
   right to read the two files and to add to them.
   **Why:** no chat may delete or rewrite what was recorded. An account that owns a file can give itself every
   right to it again, so the files cannot belong to the account the chats run under.

## Consequences
A downloaded project works without any step by hand; protection is one command and one confirmation by an
administrator. The folder is shared by all accounts of the computer, so every account can read the conversations
of every other. Protection is built for Windows only at this stage.
