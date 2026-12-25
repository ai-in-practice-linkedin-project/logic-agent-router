# ADR-0015: A run is the whole task

- **Status:** Accepted by the owner on 2026-12-25

## Context
Until now one run of the router was one problem, or one point of a problem that has several points. Every point had
its own start, its own question about the models and its own agents. The procedure told the assistant to ask the
user "before every run", and nothing said what a run is. The user asks once to have a subject examined with the
Logic Agent and expects one piece of work, with one question at its beginning.

## Decision
Decisions of the owner. Each has its reason.

1. A run is the whole task: from the sentence that asks for the examination with the Logic Agent to the end of the
   conversation in that chat.
   **Why:** the user asks once to have a subject examined, and that is all he says; for him the work that follows
   is one piece. The old rule asked "before every run", and nobody could say what a run was.
2. What is chosen at the start of the run stays for the whole run. The agent that is the Designer stays the
   Designer, in the setting chosen at the start, unless the user orders a change.
   **Why:** an agent that stays knows the earlier points of the task. And a choice that the user made is his: it
   is not made again for him and not asked for again; only he changes it.
3. The user is asked once, at the start of the run.
   **Why:** every further question stops the work and waits for the user, who has already said what he wants.

## Consequences
`start` opens a run with its first point and takes no point number any more. The new command `next` adds the
following point of the task to the run. It refuses while a point is open, so the work stays linear: point after
point. The models, the briefs and the choice about sources are those of the start.

The owner spoke of the Designer. The router applies the same to every position: the agents of a run are read from
all its answers, so an answer from another agent is refused in a later point as it is in the first one. A change of
the models or of the agents that the user orders is a new run, with a new start.

The register has one start for a run and one agreement for every point, with the number of the point. The numbers
of the steps run through all points of the run.

The agents of a long run hold all its earlier points in their conversations, and a step late in a long run costs
more than the same step in a short one. A command reads a run back to its start, so a long run is read further
back than a short one (ADR-0012).
