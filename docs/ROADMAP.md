# Reviewed milestones

Each row is a separate scope. Present the diff, demonstration, actual validation results and learning notes to the student. Record feedback and obtain approval before the next row.

| Milestone | Deliverable | Exit demonstration |
| --- | --- | --- |
| 0 · Foundation | Requirements, design, learning plan and local Git baseline | Review the trust boundaries, scope and documentation checks. |
| 1 · Incident tracking | Typed Python incident model, FastAPI create/read endpoints, SQLite and Pytest fixtures | Create an incident, reject an invalid target and retrieve the record after restart (F1). |
| 2 · First observation | Compose demo service, one custom diagnostic MCP health tool and one LangGraph investigator with a LangChain adapter | Trace a single bounded read from a scripted model to stored evidence. Demonstrate timeout handling (F2, F4). |
| 3 · Investigation | Add recent-event reads, dynamic selection, cited diagnosis and uncertainty handling | Compare two tool paths. Show how ambiguous evidence stops a proposal (F3, F5). |
| 4 · Controlled recovery | Operator review, durable interrupts, isolated recovery MCP tool, receipts and verification | Exercise approval, denial, replay, restart and a failed post-check (F6–F8). |
| 5 · Operator experience | React/TypeScript dashboard, replayable SSE and saved report | Disconnect during a run, reconnect and reconstruct the result from evidence (F9–F10). |
| 6 · Evaluation | Versioned scenarios, repeatable evaluation and proposed GitHub Actions workflow | Run offline cases locally and summarize measured outcomes. External CI execution needs separate authorization (F11). |

Automated tests and documentation accompany each functional slice. M6 consolidates evaluation across the entire incident lifecycle.
