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
the router script carry the run all the same, while the assistant only delivers texts. The models
read and write no file for a message; only the router script writes files.

```powershell
uv run python -m logic_agent_router start --task-file <file> --start-question-file <file> --start-answer-file <file> --point <n> --points <m> --designer-model <name> --logic-model <name> --audit-model <name>
uv run python -m logic_agent_router step --run <run folder> --agent-id <id>
```

- `start` needs the task, the question put to the user before the run (the split and the models),
  the user's answer to it, the number of this point and of all points, and a model for each of the
  three positions. It refuses to start when one of them is missing. `--designer-brief-file` and
  `--audit-brief-file` are optional.
- Each command prints the open step: the lines `RUN`, `STEP`, `POSITION`, `MODEL` and `AGENT` (`NEW`
  until the position has an agent), then a line `TEXT:` and after it, to the end of the output, the
  whole text to deliver, exactly and with nothing else. The output ends with one added line break.
- `step --agent-id <id>` takes that agent's answer, unchanged, from standard input (UTF-8), records
  it together with the id and prints the next step. It refuses an empty answer, an answer from
  another agent than the one that holds the position, and an agent that holds another position. A
  refusal prints `REFUSED: ...`, ends with exit code 1 and changes nothing. Without `--agent-id` the
  command reads nothing and prints the open step again.
- After agreement the command prints `STATUS: agreed`, the version and the path of `result.md`. That
  file holds the agreed proposal unchanged and does not exist before agreement.
- The record of a run is the folder `runs/<run id>/`, ignored by Git: the task, the start question
  and its answer, every text the router built, every answer and `run.json`. The script writes all of
  it itself, for audit. Every command replays the run from the recorded answers, so a record changed
  afterwards is refused.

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
