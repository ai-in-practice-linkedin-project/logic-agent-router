# ADR-0005: One model at this stage: Claude

- **Status:** Accepted by the owner on 2026-12-25; amends ADR-0002

## Context
ADR-0002 requires the rules and tooling to work with any AI model. Running the router from a chat session
depends on how an assistant tool starts agents, continues them and shows them to the user. These dependencies
may not be universal.

## Decision
The owner gives up global availability at this stage of development. The router is run from a chat session
with one model only: Claude. Other models and tools are left for later development.

## Consequences
What ADR-0002 says about any AI model does not hold for running the router from a chat session at this stage.
The router code itself still takes any three clients with the `AnalysisRequest -> AnalysisResponse` contract.
