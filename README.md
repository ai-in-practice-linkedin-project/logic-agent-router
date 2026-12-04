# logic-agent-router

Code-based router that passes messages between agents through a Logic Agent gate

## Supported assistants

The rules are in `AGENTS.md`. Codex reads it directly; `CLAUDE.md` imports it for Claude Code and
`.gemini/settings.json` points Gemini CLI to it. With any other assistant, ask it to read
`AGENTS.md` first.

## Install a delivered ZIP

Ask an AI assistant with local filesystem and terminal access to follow the ZIP installation
section of `AGENTS.md` directly from the archive, before extraction. The project is installed
beside the ZIP; after successful verification the original ZIP is moved to the local `release/`
directory. Each project has its own Git repository. The mandatory Environment and GitHub
preflight in `AGENTS.md` covers missing tools, authentication and the mandatory
Gitleaks CLI history scan before any push. The scanner requires no license key.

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
