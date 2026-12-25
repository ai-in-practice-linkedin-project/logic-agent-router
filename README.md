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
approves a version, the approval passes the Logic Agent, the Designer confirms the version and the
confirmation passes the Logic Agent. The Logic Agent gets its definition unchanged from the sibling
`logic-auditor` project, and every message, an approval too, reaches its recipient only on
`go_signal: TRUE` (ADR-0014).

A message has three sections. PROOF is the evidence that the actions in ACTION bring the result in
RESULT. ACTION is the actions that will be taken. RESULT is the effect expected from those actions.
An approval of the Audit Agent has a fourth section, JUSTIFICATION: what the agent examined and
what it found, which is the reason for the approval. No other message has it (ADR-0014).
An answer without this structure goes back to the agent that wrote it, with a fixed notice and the
structure. A Logic Agent report without a readable verdict goes back to the Logic Agent with a fixed
notice. Such a return is not a new attempt: the attempt number `k` grows only after a FAIL and has
no limit.

Feedback follows every verdict (ADR-0013). A message that passed the Logic Agent reaches its
addressee together with the report that let it pass, and the text says what the addressee has to
do: analyse both according to its instructions, and after that only carry the message out or
examine it further. The author of a message that passed gets that report with its next text, as
the author of a rejected message gets the report at once.

`Router(designer, logic, audit).run(task_id, task)` takes any three clients with the
`AnalysisRequest -> AnalysisResponse` contract. Designer and Audit Agent are positions, not
fixed identities: `designer_brief` and `audit_brief` may cast them differently in every run, or
be left out.

Sources from the web come before the work when the user asked for them (ADR-0016). With a fourth
client, `searcher`, and the date of the day as `today`, `run` first asks the Searcher for a list
of sources on the task: links, each with a short description. The Designer and the Audit Agent
get that list once, each in its first text, with what they have to do with it: get acquainted
with it, and read a source in depth when their statement touches a topic it covers. The list
does not go to the Logic Agent or through the gate.

## Running from a chat session

In a chat session the assistant starts the agents, so the router cannot call them. Three commands
let the router script carry the run all the same, while the assistant only delivers texts. No message
travels as a file: every text comes in on standard input or goes out in the command's output. Only
the router script writes files.

```powershell
uv run python -m logic_agent_router start --sources <yes|no> --designer-model <name> --logic-model <name> --audit-model <name>
uv run python -m logic_agent_router step --run <run id> --agent-id <id>
uv run python -m logic_agent_router next --run <run id>
```

A run is the whole task (ADR-0015): from the request to examine something with the Logic Agent to
the end of the conversation in that chat. `start` opens it with its first point, and `next` adds
each following point. What the start chose stays for the whole run: the models, the briefs, the
choice about sources and the agents.

- `start` takes its texts as one JSON object on standard input (UTF-8): `task` (the task of the
  first point), `start_question` (the one question put to the user at the start: the split, the
  models and the sources) and `start_answer` (the user's answer to it); `designer_brief` and
  `audit_brief` are optional. It also needs a model for each of the three positions and
  `--sources`, the user's answer to whether sources are looked for on the web. It refuses to start
  when one of them is missing.
- Each command prints the open step: the lines `RUN` (the run id), `STEP`, `POSITION`, `MODEL` and
  `AGENT` (`NEW` until the position has an agent), then a line `TEXT:` and after it, to the end of
  the output, the whole text to deliver, exactly and with nothing else. The output ends with one
  added line break.
- In a run with sources every point begins with a step for the position `research`, the Searcher.
  Its model and effort are fixed and printed: `MODEL: haiku` and, on a line of its own after it,
  `EFFORT: medium` (ADR-0016). Its answer is the list of sources.
- `step --agent-id <id>` takes that agent's answer, unchanged, from standard input (UTF-8), records
  it together with the id and prints the next step. It refuses an empty answer, an answer from
  another agent than the one that holds the position, and an agent that holds another position. A
  refusal prints `REFUSED: ...` and ends with exit code 1. Without `--agent-id` the command reads
  nothing and prints the open step again.
- After agreement the command prints `STATUS: agreed`, the version, a line `RESULT:` and after it,
  to the end of the output, the agreed proposal unchanged. Before agreement there is no result.
- `next` takes the task of the following point as a JSON object on standard input (UTF-8) with the
  one text `task`, and prints the first step of that point. It refuses while the point before is not
  agreed. Between an agreement and `next`, `step` takes no answer. The steps are numbered through
  the whole run, and every position keeps its agent.

## Register and conversations

The script keeps what it writes in one data folder outside every project: on Windows
`C:\ProgramData\logic-agent-router`, elsewhere `~/.local/state/logic-agent-router`. The variable
`LOGIC_AGENT_ROUTER_DATA` names another folder. The script creates the folder itself at the first
run. It holds two files for all runs. The script only adds lines to them and rewrites none.

- `conversations.jsonl` is the one file of all conversations (ADR-0011). Every line names its run.
  A run adds the line of its start, with the task, the start question and its answer, then a line
  for every text the router built and a line for every answer, and the line of the agreement with
  the agreed proposal. Every following point adds a line with its task and then the same. While a run is open, each command replays it from its recorded answers to
  find the open step. It reads the file from its end and only back to the start of its run, and
  takes a line by the run it names, never by its place, because several chats write to the file.
- A line names its sender and its addressee, each as a position with the agent's id. A text has
  `to`, the agent it is for. An answer has `from`, the agent that speaks, and `to`, the agent it
  goes to: the Searcher's list goes to the Designer, a message of the Designer or of the Audit
  Agent goes to the Logic Agent, an approval included. A report of the Logic Agent sends the message it judged on
  to the other agent after a pass and back to its author after a rejection. An answer that is
  asked for again and the last report before the agreement have an empty `to`. An agent has no id
  before its first answer, so until then its `agent` is empty. Every text and every answer also
  has `k`, the attempt number of the message in question. The router counts it; no agent reports
  it.
- `register.jsonl` is the one register of all runs (ADR-0007). A start adds a line with the run id,
  the first line of the task, the models, the choice about sources with the Searcher's model and
  effort, the chat session (`CLAUDE_CODE_SESSION_ID`),
  the folder of the call and the first commit of its repository, the commit of the router, the name
  and SHA-256 of the Logic Agent definition, the account and the computer. An agreement adds a line
  with the point, the version, the number of steps of the run so far and the SHA-256 of the run's
  lines in `conversations.jsonl`.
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
