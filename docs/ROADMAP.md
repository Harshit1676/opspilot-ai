# Reviewed milestones

Each row is a separate scope. Present the diff, demonstration, actual validation results and learning notes to the student. Record feedback and obtain approval before the next row.

| Milestone | Deliverable | Exit demonstration |
| --- | --- | --- |
| 0 · Foundation | Requirements, design, learning plan and local Git baseline | Review the trust boundaries, scope and documentation checks. |
| 1 · Incident tracking | Local FastAPI health and bearer-protected incident API, SQLite and Pytest fixtures | Pass the full [M1 acceptance suite](PRD.md#m1-acceptance-tests), including access failures and restart against the same database file (F1). |
| 2 · First observation | Compose demo service, one custom diagnostic MCP health tool and one LangGraph investigator with a LangChain adapter | Exercise MCP discovery and response validation. Reject malformed observations. Record diagnostic server unavailability separately from unhealthy service evidence. Demonstrate a bounded read and timeout (F4, partial F2). |
| 3 · Investigation | Add recent-event reads, evidence-dependent tool selection, cited diagnosis and insufficient-evidence handoff | Vary the observation and demonstrate different next decisions. With insufficient evidence, close the run as unresolved, give the operator the reason and evidence, and start a new run only on follow-up (complete F2, F3, F5). |
| 4 · Controlled recovery | Durable operator approval, isolated recovery tool, receipts and verification | Exercise denial, expiry, changed proposals, duplicate dispatch, restart and failed verification. Apply the recovery review gates below (F6–F8). |
| 5 · Operator experience | React/TypeScript dashboard, replayable SSE and saved report | Review browser session authentication and CSRF before integration. Define stable SSE event identity and ordering per incident. Replay overlapping events on reconnect and verify client deduplication. Reopen the report with evidence and approval attribution (F9–F10). |
| 6A · Local model decisions | Optional Ollama adapter, bounded decision records and offline regression coverage | Experimental implementation and classroom tooling finalized for independent review. Qwen matched 39/44 sequences and Llama 28/44. Neither passed acceptance. Deterministic mode remains supported. [Final comparison](M6A_FINAL_COMPARISON.md) |
| 6B · Evaluation | Versioned scenarios and repeatable end-to-end evaluation | Summarize measured results across the incident lifecycle (F11). Requires separate scope approval. |

### M4 recovery review gates

- Persist approver identity and decision timestamp with the exact proposal revision. Reject a changed revision even when the action name is unchanged.
- Review whether signed recovery grants are justified given executor isolation, credential ownership and the server's independent checks. Document the chosen mechanism before connecting the repair tool.
- Test recovery receipt authority and reconciliation by dropping the response after the target commits the effect. Reconcile by execution ID. Verify duplicate-effect prevention after replay and leave an unknown outcome for review.
- Define how execution budgets account for approval pauses and restart. Verify that resuming the same run preserves consumed steps and enforces the chosen deadline policy.

Automated tests and documentation accompany each functional slice. M6 consolidates evaluation across the entire incident lifecycle.

### M5 independent review gate

Independent review approved M5, including browser pairing, logout/approval ordering, replay, restart and target effect counts. The [development log](DEVELOPMENT_LOG.md#m5-operator-dashboard) records the demonstrations and correction results.
