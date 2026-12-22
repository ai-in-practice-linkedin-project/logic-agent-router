# ADR-0004: This project holds no Git or GitHub rules

- **Status:** Accepted by the owner on 2026-12-23

## Context
This project carried a pinned copy of the shared Git procedure and of the GitHub agent, a lock file, a sync
script and a CI step that compared them. Each copy lagged behind the source after every change there. The owner
decided: the rules for sending live in one place only, and the assistant that pushes follows them there.

## Decision
`deliverables/git-github.md`, `agents/github-agent.md`, `orchestrator.lock`, `scripts/sync-orchestrator.ps1`, the
CI step and the sections of `AGENTS.md` and the README about saving, installing and syncing are removed.
`AGENTS.md` keeps this project's own checks, CI workflow and pull request template.

## Consequences
An assistant working here finds no Git rules in this repository; the owner's own assistant settings point it to
the shared procedure. Earlier decision records, sources and frozen versions may still name the removed files.
