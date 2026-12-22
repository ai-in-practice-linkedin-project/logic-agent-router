# logic-agent-router

Code-based router that passes messages between agents through a Logic Agent gate

## Supported assistants

The rules are in `AGENTS.md`. Codex reads it directly; `CLAUDE.md` imports it for Claude Code and
`.gemini/settings.json` points Gemini CLI to it. With any other assistant, ask it to read
`AGENTS.md` first.

## Message router

`src/logic_agent_router/router.py` passes messages between a Designer, a Logic Agent and an Audit
Agent in code, with no model orchestrating. The Logic Agent gets its definition unchanged
from the sibling `logic-auditor` project, and a message reaches its recipient only on `go_signal: TRUE`.
`Router(designer, logic, audit).run(task_id, task)` takes any three clients with the
`AnalysisRequest -> AnalysisResponse` contract. Designer and Audit Agent are positions, not
fixed identities: `designer_brief` and `audit_brief` may cast them differently in every run, or
be left out.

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
