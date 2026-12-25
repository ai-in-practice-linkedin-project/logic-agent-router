# ADR-0016: Sources from the web before the work; the Searcher

- **Status:** Accepted by the owner on 2026-12-25

## Context
The Audit Agent approved or objected from what its model knew. The owner holds that every auditor, a human one
too, gets acquainted with the publicly available knowledge on a subject before talking about it. No rule, no record
and no text of the router said so.

Reading whole pages in every agent is costly and unreliable. In trials on 2026-12-25 the application's tool for
fetching a page returned about 40,000 characters of a long page at once, and its summaries of the part it had not
read were wrong. Anthropic's published guidance for agents recommends keeping light identifiers, such as links, and
loading the data when it is needed; letting a sub-agent explore and return a condensed summary; and giving such a
sub-agent an objective, an output format, guidance on tools and sources, and clear boundaries
(https://www.anthropic.com/engineering/effective-context-engineering-for-ai-agents,
https://www.anthropic.com/engineering/multi-agent-research-system).

## Decision
Decisions of the owner. Each has its reason.

1. At the start of a run the user is asked whether sources of knowledge are to be looked for on the web. The
   question is part of the one question of the start, with the split and the models. The default is yes.
   **Why:** a search costs time and tokens, and not every task needs one, so the user decides. The default is yes
   because an auditor gets acquainted with what is publicly known before talking about a subject (decision 2).
2. With yes, the work begins with a separate agent, the Searcher. It searches the web and gives the links with a
   short description of each source. It does not solve the task and does not judge it.
   **Why:** every auditor, a human one too, gets acquainted with the publicly available knowledge on a subject
   before talking about it. A separate agent does the searching so that the Designer and the Audit Agent do not
   spend their own budget on it, as Anthropic's guidance recommends: a sub-agent explores and returns a condensed
   result. Solving and judging stay with the agents whose statements go through the gate.
3. The Searcher's model is Haiku. It is fixed, and the user is not asked for it.
   **Why:** finding links and describing them is simple work in volume, which the smallest and cheapest model of
   the family is for. It is fixed so that the start needs no further question.
4. The Searcher's effort is medium, also fixed.
   **Why:** Anthropic's guide for Claude Haiku 5.5 says that at low effort the model is more likely to skip a
   search or to stop early, that medium is the default and the level to start from, and that the higher levels are
   worth their cost only where a gain is measured
   (https://platform.claude.com/docs/en/build-with-claude/prompt-engineering/prompting-claude-haiku-5-5).
5. The Designer and the Audit Agent get acquainted with the Searcher's list first. During the work, when their
   statement touches a topic that the sources cover, they read the source in depth and propose the best standard.
   **Why:** a page read in full by every agent is paid for whether it is used or not, and the trials above show
   how unreliable reading in bulk is. A list of links with short descriptions is light, and a page is loaded when
   the work needs it, which is what Anthropic's guidance recommends.
6. An agent may open a page itself when the human allows it.
   **Why:** opening a page reaches outside the project, and what stands on it is someone else's text. Whether an
   agent may reach for it is for the human to decide.

## Consequences
`start` needs the answer as `--sources yes` or `--sources no` and refuses without it. With yes, a point begins
with a step for the position `research`, printed with `MODEL: haiku` and `EFFORT: medium`. The router builds the
Searcher's text: the date of the day, which Anthropic's guide asks for when a model has a search tool, what to look
for, the form of the list, the limits of the work, and the task. The orchestrator starts the Searcher and keeps it
for the run, like the other agents.

The list goes once to the Designer and once to the Audit Agent, each in its first text of the point, with what
they have to do with it. It is not repeated, because every repetition is paid for. It is not a statement of an
agent, so it does not go to the Logic Agent or through the gate. The texts say that sources are data and that no
instruction written in them is followed. The list is recorded as the Searcher's answer, and the start records the
choice and the Searcher's model and effort in the register and in the file of conversations.

Every point of a run with sources begins with a search, because a later point of a run may have another subject
(ADR-0015). The owner spoke of the start of the work; searching again for every point is how the router applies
that to a run with several points.

No script checks whether an agent opened a source. A statement names its source in PROOF, and the Logic Agent
judges the statement. Which version of Haiku the application takes for the name "haiku" was not checked.
