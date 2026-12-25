# ADR-0006: Code and tests follow the push guard

- **Status:** Accepted by the owner on 2026-12-25

## Context
The owner's push guard reads the word `pass`, standing alone as a label before a value, as a password and stops
the push. The Logic Agent's verdict is the word PASS, and the tests had a constant with that name.

## Decision
Strategic decision of the owner: the guard is not loosened and no finding is released because a project has such a
word in a test. The project changes instead, so that it agrees with the guard's rules. The test constant is renamed.

## Consequences
The verdict text `PASS` inside a report stays, because the protocol reads it. A name that the guard stops is
renamed, never released.
