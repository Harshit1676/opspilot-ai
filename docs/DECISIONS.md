# Decision record

Proposals for milestone review, 2026-12-02.

| Decision | Reason | Alternative and trade-off |
| --- | --- | --- |
| One investigator with deterministic graph transitions | A student can trace which decisions the model made and which rules the runtime enforced. | Multiple specialist agents would add handoffs and complicate attribution of errors. |
| Start with a health read, then add recent events | The second tool gives the model a meaningful choice when health alone cannot explain a fault. | A large initial catalog adds schema and policy work before a scenario needs it. |
| Separate diagnostics from execution | Read credentials cannot clear a fault. Each repair requires approval for its exact revision and arguments. M4 reviews whether signed recovery grants are justified. | Giving an investigator both capabilities would make prompt interpretation part of the authorization boundary. |
| Use SQLite and one local worker | Durable evidence and checkpoints allow a laptop demo to survive a restart. | A queue and server database could scale concurrent runs at a higher setup cost. |
| Model a fault with a fixed repair endpoint | Students can test a real state transition and its idempotency inside one disposable service. | Container restarts through a host Docker socket would expose host-level control. |
| Use SSE with a persisted event cursor | The browser receives one-way progress and can request missed events. | WebSockets would add bidirectional connection state for decisions already submitted over HTTP. |
| Scripted model in CI, optional live model for demos | Deterministic choices make policy regressions reproducible. | Live-only tests add cost and variability. Scripted tests leave model quality to a separate evaluation. |

## M1 and environment decisions

- Use a runtime-configured local bearer token for incident creation and retrieval. A local API client can authenticate without a browser session. Review browser authentication and CSRF before M5 integration.
- Retain Python 3.11.9 pending dependency compatibility checks for M1. Run incident tracking directly against a local SQLite file.
- Select a supported Node 24 LTS patch version before frontend development. Defer the exact patch choice until setup.
- The audit found Docker CLI 29.8.0 and Compose v5.5.1 available, but Docker Engine was unreachable in the desktop-linux context. Docker is not required for M1. Verify engine availability before the M2 Compose demonstration.

### M1 implementation choices

- Use Python 3.11.9 with SQLite 3.45.1 on the verified Windows environment. Pin the clean virtual environment's complete runtime and test dependency set so reviewers can reproduce the same client/server combination.
- Use built-in sqlite3 and one parameterized insert. A single table and two operations do not justify an ORM or migration framework. Fresh per-operation connections simplify ownership across request threads at the cost of connection setup on each call.
- Authenticate in middleware so a malformed body or path cannot bypass credential checks. Check Origin only when supplied, using an exact match against operator configuration. A bearer credential suffices for this loopback client. Cookie sessions and CSRF require a separate dashboard review.
- Use a factory with injectable settings so every test can use its own token and file. Two factory instances can share a path deliberately for the restart test.

### M2 implementation choices

- Use a deterministic LangChain runnable inside a single LangGraph node. The fixed sequence makes discovery, validation and bounded execution observable without inference cost or credentials. Evidence-dependent choices belong to M3.
- Use the official MCP Python SDK's stateless Streamable HTTP transport with JSON replies. A real ClientSession exercises the same protocol in process for tests and over loopback for Compose. The client accepts the reviewed single-tool catalog; an SDK schema change requires review.
- Keep one terminal row for each run and its sole observation. Separate IDs identify the attempt and evidence, while one insert makes their persistence atomic. Multiple observations per run would require a future migration.
- On Docker Desktop the internal-only network did not publish a usable host port. Keep order-service on the internal network and attach only diagnostics to the port-publishing bridge. Local users with loopback access can invoke this synthetic read directly. This deployment grants no recovery capability.

### M3 implementation choices

- Keep the M2 endpoint for callers expecting a single observation. Use a separate investigations resource for the richer lifecycle and conclusions. This costs an additional response model but preserves historical reads.
- Commit evidence at node boundaries. A restart closes abandoned runs as interrupted under the single-worker policy. Full checkpoint resume would require replay semantics for in-flight requests.
- Use one deterministic decision adapter and a separate conclusion rule. A healthy probe can end an investigation cheaply. An unhealthy probe needs corroboration. Only the reviewed database signal plus recent unhealthy health can support the synthetic diagnosis; conflicting database signals require human review.
- Use fixed event codes and stable per-fixture, per-minute IDs. Two runs may independently observe the same synthetic event, with separate invocation and evidence IDs for each read. The bounded sample represents a synthetic recent window rather than a historical log store.

## M4 implementation choices

- Keep a recovery resource alongside the completed investigation. Its immutable revision binds the fault instance and both observations. This preserves M1's open incident status, M2 retrieval and M3 evidence while making recovery outcomes explicit.
- Commit the operator decision and execution intent together. A uniqueness constraint serializes active recovery of the demo target. This costs concurrent throughput and prevents replacement approval while the original effect is uncertain.
- Use one host approval authority and pinned Ed25519 verification at both service boundaries. The signed grant can cross the executor and gateway without giving either container signing authority. Separate hop credentials restrict both mutation and receipt reads. A shared bearer alone would let its holder invent approvals. Trust the single operator's host and protect its runtime configuration. An operator ID identifies a configured bearer holder.
- Give the persistent target its own transactional SQLite file. The target can prove whether its conditional update committed even when the executor lost its reply. Recreating a volume loses that authority. For safety, the executor issues one mutation and permits only receipt reads after a possible dispatch.
- Reserve attempts before I/O and consume them across restart. A crash between reservation and send can leave an uncertain result with zero actual effects. Automating a second send would complicate this single-worker teaching example.
- Use the existing read-only health tool for verification. A validated applied receipt and a later healthy observation answer different questions. Unavailable diagnostics preserve the applied receipt and leave recovery unresolved.

### M4 independent review corrections

- Reuse the reserved probe UUID as a single-use challenge. MCP metadata carries the target echo while preserving the public health schema and the two-tool diagnostic catalog. This adds a correlation check without a new database column. Authenticity still depends on the trusted target and gateway.
- Enable SQLite foreign keys at the control-plane connection boundary. SQLite enforces them per connection, so a migration or one write handler cannot enable them for later operations. Transaction ownership remains with each caller.
- Use one argument-schema comparator for diagnostics and recovery. Additional constraints, fields, output schemas or pages can change what a signed call means. Rejecting drift requires deliberate review when a tool contract changes.

## Assumptions and review questions

- One student operates a loopback-only installation with synthetic data. Which symptom and fixture should anchor the public walkthrough? The proposed first case is a seeded unhealthy flag.
- M6A selects a local-only provider and ₹0 API budget. Hosted provider eligibility, cost limits and retention remain open for any future deployment.
- The license notice reserves rights. Changing the project license requires explicit owner approval.

## M5 approved design and implementation choices

- Use a local terminal pairing code with a server-side session. Putting the CLI bearer in a browser would grant longer-lived authority to page scripts. A new pairing replaces the active session. Database access and the operator terminal remain privileged.
- Use SQLite triggers for event allocation. They cover every existing write path, including startup interruption and M4 executor reservations. A separate publisher or an in-memory stream could lose the event between commit and notification. The cost is schema-level coupling to the domain tables.
- Retain the existing synchronous investigation response and add a separate committed-event stream. A dropped POST can have committed, so the operator checks history before starting another investigation. SSE is an at-least-once read channel with client deduplication.
- Use React component state, explicit typed Zod decoders and abortable Fetch requests. One operator and two top-level routes do not require a global state library. Vite builds static assets; Tailwind is compiled locally. Production makes no CDN requests.
- Store reports as immutable versioned snapshots. Saving consumes more disk space than a query link, but later evidence cannot change a report the operator already reviewed. The single writer holds the lock while building a bounded snapshot.
- Pin Node 24.23.0 and bundled npm 11.21.3, check in the npm lock and use npm ci. Windows development uses a process-scoped PATH for a verified portable distribution. The Python 3.11.9 runtime and requirements remain unchanged.
- The lockfile records npm package origins, integrity hashes and declared licenses. The Vite build publishes the bundled packages' notices at `/assets/third-party-licenses.md`.

### M5 independent review corrections

- Store the exact timeline rows and saver with the rest of the immutable report. Rebuilding an older report from live rows cannot recover what its author saw. The additional bytes count toward the existing rejection limit. For a legacy report, expose which fields were never captured.
- Fetch a bounded timeline tail and its cursor together during reset. Follow it with authoritative history reads and reconnect from the captured cursor so concurrent commits can still be replayed. Three resets without cursor progress bound repeated requests when a client cannot decode the server's contract.
- Keep authorization in the existing decision transaction. A browser timer makes expiry visible without mutating historical data. A stale recovery read temporarily costs the operator the ability to confirm, while preserving the reviewed revision and the server's authority.
- Count stored recovery states separately from incident status. Retain both the target receipt and the independent probe outcome so an operator can explain an applied effect with unavailable verification.

## M6A provider and authority

- Select the Q4_K_M quantization of Qwen3-4B-Instruct-2507 for a separately approved CPU trial on the 16 GB laptop. Four-bit quantization reduces weight storage and can change selection quality. Runtime working memory also includes context, compute buffers and the OS. The 2.5 GB artifact size alone cannot establish usable latency or RAM headroom. The weights carry Apache-2.0 terms and are distributed separately by their publishers. [Model card](https://huggingface.co/Qwen/Qwen3-4B-Instruct-2507) · [Ollama artifact](https://ollama.com/library/qwen3:4b-instruct-2507-q4_K_M)
- Keep deterministic mode as the default and use existing HTTPX, Pydantic and LangChain dependencies for explicit local decisions. The adapter returns a closed choice and optional measurements. Gemini, OpenRouter, OpenAI, Azure OpenAI and Grok are future candidates subject to separate approval of eligibility, price, retention and data handling. A future adapter must implement the same decision interface and validation boundaries. Hosted billing would require its own controls. M6A stores local counters and reserves no money.
- Use 30 seconds per model decision and 75 seconds total as provisional CPU ceilings, with at most two decisions and two reads. The previous four- and twenty-second proposal had no measurements on this CPU. Fail closed on ambiguous termination. Trading local availability for a trusted operator reset avoids assuming an HTTP disconnect killed an inference worker. Hardware acceptance will determine whether the budgets are practical.
- Validate schema and ordering in the application even with Ollama structured output. A syntactically valid choice may still be unsupported by the current evidence. Only durable diagnostic evidence determines the outcome. Persist normalized actions, latency and available counters. Raw model responses, raw prompts and hidden reasoning have no place in the audit log.
