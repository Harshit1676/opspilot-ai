# Decision record

Proposals for milestone review, 2026-12-02.

| Decision | Reason | Alternative and trade-off |
| --- | --- | --- |
| One investigator with deterministic graph transitions | A student can trace which decisions the model made and which rules the runtime enforced. | Multiple specialist agents would add handoffs and complicate attribution of errors. |
| Start with a health read, then add recent events | The second tool gives the model a meaningful choice when health alone cannot explain a fault. | A large initial catalog adds schema and policy work before a scenario needs it. |
| Separate diagnostics from execution | Read credentials cannot clear a fault. A signed scoped grant ties each repair to human intent. | Giving an investigator both capabilities would make prompt interpretation part of the authorization boundary. |
| Use SQLite and one local worker | Durable evidence and checkpoints allow a laptop demo to survive a restart. | A queue and server database could scale concurrent runs at a higher setup cost. |
| Model a fault with a fixed repair endpoint | Students can test a real state transition and its idempotency inside one disposable service. | Container restarts through a host Docker socket would expose host-level control. |
| Use SSE with a persisted event cursor | The browser receives one-way progress and can request missed events. | WebSockets would add bidirectional connection state for decisions already submitted over HTTP. |
| Scripted model in CI, optional live model for demos | Deterministic choices make policy regressions reproducible. | Live-only tests add cost and variability. Scripted tests leave model quality to a separate evaluation. |

## Assumptions and review questions

- One student operates a loopback-only installation with synthetic data. Which symptom and fixture should anchor the public walkthrough? The proposed first case is a seeded unhealthy flag.
- Which model provider, cost ceiling and retention period should the demo use? Confirm before introducing provider credentials or storing live responses.
- Confirm the supported Node LTS line before frontend setup and the Python dependency pins before M1 implementation.
- The license notice reserves rights pending owner selection. Confirm the intended distribution license and attribution before publication.
