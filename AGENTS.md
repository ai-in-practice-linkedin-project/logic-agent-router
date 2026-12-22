# Working rules for AI assistants

These rules apply to every AI assistant, whatever its model or vendor. An assistant that does not load this
file automatically must read it before doing any work here.

`CLAUDE.md` and `.gemini/settings.json` only point those tools to this file. Keep all rules here, never in them.

## Local environment

- Runtimes: Git, Python 3.11 (pinned; a newer Python can launch the generator but must not replace the
  pinned interpreter for verification) and uv.
- Missing tools on Windows: `winget install --id=Python.Python.3.11 -e`, `winget install --id=astral-sh.uv -e`;
  if needed `uv python install 3.11`, then verify the pinned interpreter.
- Required workflow: `.github/workflows/ci.yml`. Pull request template: `.github/PULL_REQUEST_TEMPLATE.md`.

## Checks

Run these commands from the project root in this order before every commit and stop at the first failure:

1. `uv sync --locked --dev`
2. `uv run ruff check .`
3. `uv run ruff format --check .`
4. `uv run mypy`
5. `uv run pytest`
6. `uv run python scripts/run_mock_demo.py`
7. Only when `scripts/test_bootstrap_ci.py` is present: `uv run python scripts/test_bootstrap_ci.py`

Do not commit if anything fails.


## Project creation and development

- Change dependencies only with `uv add <package>` (runtime) or `uv add --dev <package>` (test and lint tools) and commit `uv.lock` together with `pyproject.toml`.
- Everything written into the repository is in English even when the owner speaks another language: README and other docs, code comments, commit messages, pull request titles and text, and the GitHub repository description.
- Keep `OfflineMockClient` as the default client. Live providers go into `src/logic_agent_router/providers/` behind the same `AnalysisRequest -> AnalysisResponse` contract.
