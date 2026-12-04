# ADR-0004: Code-Based Message Router

- **Status:** Proposed
- **Date:** 2026-12-03

## Context
The logic auditor was run in a three-role protocol (Designer, Logic Agent, Audit Agent) with an LLM assistant relaying messages. The assistant had to be woken every time an agent stopped, which cost tokens. The owner wants messages to travel from the Logic Agent directly to the recipient.

## Decision
1. `src/logic_agent_router/router.py` routes messages in code. No model orchestrates.
2. The Logic Agent's definition stays in the sibling `logic-auditor` project (`deliverables/logic-auditor-v0.7-rev5-minimized.md`). It is read from there and sent unchanged; this repository holds no copy. `definition_path` can point elsewhere, and the tests use a stand-in.
3. Every message consists of `PROOF:`, `ACTION:` and `RESULT:` sections.
4. Every message between Designer and Audit Agent goes to the Logic Agent first. `go_signal: TRUE` delivers it unchanged to the recipient. `go_signal: FALSE` returns the report to the sender, who corrects only the flagged fragments and resubmits with k increased by 1.
5. Rule confirmed by the owner on 2026-12-04:
   - k counts correction attempts on one judged message and starts at 1 for each new message.
   - A re-send of the same message after a Logic `FAIL` gets k+1, and only the flagged fragments may change with nothing new added. Anything else, including the Designer's response to an Auditor or owner finding, is a new message at k = 1.

   In the router, whatever a sender submits in reply to a logic report is that re-send: it gets k+1 even if rewritten, and the Logic Agent judges the change against the freeze. A sender therefore cannot reset k by calling a correction new. The router has no input for owner findings.
6. One proposal is handled at a time. Agreement needs all of: the Audit Agent's whole `RESULT` is `APPROVE v<n>` for the current version, that message passes the gate, the Designer's whole `RESULT` is `CONFIRM v<n>`, and that message passes the gate. Any other reply from the Designer is a new version.
7. Routing reads only text. A client returns it in `AnalysisResponse.rationale`; `decision` and `confidence` are ignored, because they do not pass the gate. The contract in `schemas.py` is unchanged.
8. An unreadable verdict or a message without the required structure raises `ProtocolError` and nothing is delivered. The verdict is read only from the report header, before the first `## ` heading.
9. A proposal ends without agreement after `max_k` submissions of one message or after `max_versions` versions (both default to 5).

## The Designer and the Audit Agent are positions, not identities

Required by the owner on 2026-12-04: these two agents have a free hand in what to do and be, and may be different specialists each time. They have no definition files. Their names mark two positions: one proposes, one approves. A run may describe either of them (`designer_brief`, `audit_brief`); the text reaches only that agent, on each of its calls. Without a brief the router says nothing about who the agent is or how it should work. It states only what routing depends on: the message structure, the approval and confirmation markers, the version numbering and the correction rule.

## Context per model call

| Call | Input |
| :--- | :--- |
| Logic Agent | Definition, k, the statement; for k > 1 also the previous statement and the report on it |
| Correction by a sender | The failed message and the report on it |
| Designer, first proposal | The task |
| Designer, answer to a delivered message | The task, the current proposal and that message |
| Audit Agent, review | The task, the current proposal and its own previous delivered message |

Every call to the Designer or the Audit Agent also carries that agent's brief, when the run gives one.

## Consequences
- No live provider is connected. `Router` takes its three clients as arguments, the tests drive it offline with scripted clients, and `OfflineMockClient` stays the project's default client. Choosing a provider is a separate decision.
- A live adapter belongs in `src/logic_agent_router/providers/` and must keep no conversation history, so that each call sees only its input.
- `AnalysisRequest.input_text` allows 10,000 characters. A longer composed input, most likely a k > 1 gate call on long messages, fails validation and stops the run.
