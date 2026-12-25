# logic-agent-router

Code-based router that passes messages between agents through a Logic Agent gate

## Supported assistants

The rules are in `AGENTS.md`. Codex reads it directly; `CLAUDE.md` imports it for Claude Code and
`.gemini/settings.json` points Gemini CLI to it. With any other assistant, ask it to read
`AGENTS.md` first.

At this stage of development the router is run from a chat session with one model only: Claude
(ADR-0005).

What the rules of the procedure mean:

- The procedure is an examination carried out with the Logic Agent and the Audit Agent. It goes only
  through the router.
- "Never by hand" means that the chat has no right to invent its own imaginary Logic Agent or Audit
  Agent.
- "Only Claude" means that for now the work concentrates on the models of Anthropic only, in other
  words on use in the Claude application.

## Message router

`src/logic_agent_router/router.py` passes messages between a Designer, a Logic Agent and an Audit
Agent in code, with no model orchestrating. The router is a fixed script: it builds every text, reads
the Logic Agent's `go_signal`, counts attempts and versions, and ends the run when the Audit Agent
approves a version, the Designer confirms it and the confirmation passes the Logic Agent. The Logic
Agent gets its definition unchanged from the sibling `logic-auditor` project, and a message reaches
its recipient only on `go_signal: TRUE`.

A message has three sections. PROOF is the evidence that the actions in ACTION bring the result in
RESULT. ACTION is the actions that will be taken. RESULT is the effect expected from those actions.
An answer without this structure goes back to the agent that wrote it, with a fixed notice and the
structure. A Logic Agent report without a readable verdict goes back to the Logic Agent with a fixed
notice. Such a return is not a new attempt: the attempt number `k` grows only after a FAIL and has
no limit.

`Router(designer, logic, audit).run(task_id, task)` takes any three clients with the
`AnalysisRequest -> AnalysisResponse` contract. Designer and Audit Agent are positions, not
fixed identities: `designer_brief` and `audit_brief` may cast them differently in every run, or
be left out.

## Running from a chat session

In a chat session the assistant starts the agents, so the router cannot call them. Two commands let
the router script carry the run all the same, while the assistant only delivers texts. No message
travels as a file: every text comes in on standard input or goes out in the command's output. Only
the router script writes files.

```powershell
uv run python -m logic_agent_router start --point <n> --points <m> --designer-model <name> --logic-model <name> --audit-model <name>
uv run python -m logic_agent_router step --run <run id> --agent-id <id>
```

- `start` takes its texts as one JSON object on standard input (UTF-8): `task`, `start_question`
  (the question put to the user before the run: the split and the models) and `start_answer` (the
  user's answer to it); `designer_brief` and `audit_brief` are optional. It also needs the number of
  this point and of all points and a model for each of the three positions. It refuses to start
  when one of them is missing.
- Each command prints the open step: the lines `RUN` (the run id), `STEP`, `POSITION`, `MODEL` and
  `AGENT` (`NEW` until the position has an agent), then a line `TEXT:` and after it, to the end of
  the output, the whole text to deliver, exactly and with nothing else. The output ends with one
  added line break.
- `step --agent-id <id>` takes that agent's answer, unchanged, from standard input (UTF-8), records
  it together with the id and prints the next step. It refuses an empty answer, an answer from
  another agent than the one that holds the position, and an agent that holds another position. A
  refusal prints `REFUSED: ...` and ends with exit code 1. Without `--agent-id` the command reads
  nothing and prints the open step again.
- After agreement the command prints `STATUS: agreed`, the version, a line `RESULT:` and after it,
  to the end of the output, the agreed proposal unchanged. Before agreement there is no result.

## Register and conversations

The script keeps what it writes in one data folder outside every project: on Windows
`C:\ProgramData\logic-agent-router`, elsewhere `~/.local/state/logic-agent-router`. The variable
`LOGIC_AGENT_ROUTER_DATA` names another folder. The script creates the folder itself at the first
run. It holds two files for all runs. The script only adds lines to them and rewrites none.

- `conversations.jsonl` is the one file of all conversations (ADR-0011). Every line names its run.
  A run adds the line of its start, with the task, the start question and its answer, then a line
  for every text the router built and a line for every answer, and the line of the agreement with
  the agreed proposal. While a run is open, each command replays it from its recorded answers to
  find the open step. It reads the file from its end and only back to the start of its run, and
  takes a line by the run it names, never by its place, because several chats write to the file.
- A line names its sender and its addressee, each as a position with the agent's id. A text has
  `to`, the agent it is for. An answer has `from`, the agent that speaks, and `to`, the agent it
  goes to: a message of the Designer or of the Audit Agent goes to the Logic Agent, and an
  approval directly to the Designer. A report of the Logic Agent sends the message it judged on
  to the other agent after a pass and back to its author after a rejection. An answer that is
  asked for again and the last report before the agreement have an empty `to`. An agent has no id
  before its first answer, so until then its `agent` is empty. Every text and every answer also
  has `k`, the attempt number of the message in question. The router counts it; no agent reports
  it.
- `register.jsonl` is the one register of all runs (ADR-0007). A start adds a line with the run id,
  the first line of the task, the point, the models, the chat session (`CLAUDE_CODE_SESSION_ID`),
  the folder of the call and the first commit of its repository, the commit of the router, the name
  and SHA-256 of the Logic Agent definition, the account and the computer. An agreement adds a line
  with the version, the number of steps and the SHA-256 of the run's lines in `conversations.jsonl`.
  A run that cannot add its line to the register does not start.
- `uv run python -m logic_agent_router protect` protects both files on Windows, once for a
  computer. Windows asks for an administrator; after that the administrators own the data folder
  and both files, and every other account can read the files and add to them but cannot rewrite,
  delete or move them. Without this step everything works the same, unprotected.

## Development

```powershell
uv sync --locked --dev
uv run ruff check .
uv run ruff format --check .
uv run mypy
uv run pytest
uv run python scripts/run_mock_demo.py
```

See `AGENTS.md` for the rules AI assistants follow in this repository.
