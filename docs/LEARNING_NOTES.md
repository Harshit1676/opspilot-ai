# Learning syllabus

Use each exercise to prepare a short explanation or sketch during its milestone. Record what you observed after running it.

| Topic | Exercise | Evidence of understanding |
| --- | --- | --- |
| System design · M0 | Trace the proposed demo from symptom to verification. Mark where trust changes. | Explain which component can authorize a repair and why the model cannot grant itself permission. |
| FastAPI and SQLite · M1 | Sketch a create request, validation error and transaction boundary. | Explain how a restarted API finds the same incident. |
| Agentic AI · M2 | Trace observe, choose and observe again on a synthetic incident. | Identify which choices require reasoning and where a step budget ends the loop. |
| LLM tool calling · M2–3 | Compare a valid typed request, an invented tool and a malformed argument. | Predict the runtime response before any tool runs. |
| MCP · M2 | Draw client discovery, invocation and structured result handling. | Distinguish a protocol error from a valid unhealthy observation. |
| Docker Compose · M2–4 | Map service network membership, credentials and volumes. | Show why probing a demo endpoint needs neither a host mount nor a Docker socket. |
| LangGraph · M3–4 | Trace a checkpoint through approval, restart and resume. | Locate the side-effect boundary and explain duplicate prevention. |
| Observability · M5 | Reconstruct an incident from event sequence IDs, timestamps and evidence links. | Identify the last confirmed observation after a dropped connection. |
| Testing and evaluation · M1–6 | Build a fixture with a known cause and a second with contradictory evidence. | Explain which assertions check policy, diagnosis quality and recovery independently. |

## M1 code walkthrough

1. **Start the application.** [backend/main.py](../backend/main.py) exposes `create_app`. It reads `Settings.from_env` or accepts injected settings, constructs the repository, registers handlers, and initializes the database in the lifespan hook. App construction alone opens no database. [backend/config.py](../backend/config.py)
2. **Decide access before parsing.** `protect_incidents` checks a single bearer header using constant-time comparison, then checks any Origin header. A missing configured token closes incident access. Health passes straight through. [backend/auth.py](../backend/auth.py)
3. **Validate the request.** Pydantic's `IncidentCreate` rejects extra fields and coercion. Field constraints run before `trim_text`, so a 121-character title still fails when its last character is a space. The service ID passes through exactly as submitted. [backend/schemas.py](../backend/schemas.py)
4. **Create the record.** FastAPI injects the app's repository into `create`. The route delegates to `create_incident`, which checks configured service membership, generates a UUID and stamps both time fields from a single UTC reading. [backend/api.py](../backend/api.py) · [backend/service.py](../backend/service.py)
5. **Commit and close.** `IncidentRepository.insert` binds values to named SQL parameters. The connection context commits on success or rolls back on error. The surrounding `closing` context then releases the connection. `get` binds a canonical UUID to a lookup and reconstructs an Incident from the stored row. [backend/repository.py](../backend/repository.py)
6. **Return the outcome.** The create route returns 201. The retrieve route validates UUID spelling before looking up a record. `error_response` shapes policy and validation failures. `handle_internal` returns a generic 500 if an unexpected exception reaches the API boundary. [backend/errors.py](../backend/errors.py)
7. **Test the boundary.** Pytest supplies a temporary file and random credential. `test_persistence_and_isolation` closes one app, reopens the database in a second, and checks that a separate file cannot retrieve that incident. The live HTTP demonstration additionally exercised two operating-system processes. [tests/test_incidents.py](../tests/test_incidents.py)

## M2 code walkthrough

1. In [backend/api.py](../backend/api.py), `investigate` retrieves the existing incident. Its stored service ID is the only diagnostic input. Creating an incident does not invoke this route.
2. [Investigator.run](../backend/investigator.py) starts with a service ID in graph state. START leads to the observe node; its result updates the state, then END terminates execution. The scripted LangChain adapter forwards that ID. It neither selects a cause nor decides to repair anything.
3. [DiagnosticClient.observe](../backend/mcp_client.py) initializes a real MCP session. Discovery lists the available tools. `matches_contract` checks the exact catalog entry and input shape before invocation sends the fixed tool name and argument. A missing or different tool prevents the read.
4. [create_server](../diagnostics/server.py) owns the allowlist and the fixed GET endpoint. [LimitedTransport](../diagnostics/transport.py) caps the response before parsing. [Health](../diagnostics/contracts.py) checks the service identifier, status and timezone-aware timestamp. The caller validates the returned structured content independently.
5. [Observation.from_result](../backend/observations.py) separates observed health from inability to observe. `save_observation` commits the record and `read_run` retrieves it by incident and run ID. The operator token stays at the API. The diagnostic interface contains one read and has no repair endpoint or recovery credential.
6. [M2 tests](../tests/test_observations.py) use ASGI transports between real SDK components. They inspect wire methods and the service GET, alter selected replies to test rejection, and reopen a migrated M1 database. The separate Compose demo exercises the actual network boundaries.

## M3 investigation walkthrough

1. `start_investigation` reloads the incident and `start_run` commits its new UUID before discovery. Query the investigations collection to recover the ID if the original HTTP request disconnects. [API](../backend/api.py)
2. `choose` initially requests health. After the first commit it can stop or request events. The execute node calls `DiagnosticClient.invoke`, which checks arguments locally, discovers and validates both remote schemas, then invokes one tool. A bad catalog ends the run before a target GET. [Graph](../backend/investigator.py) · [MCP server](../diagnostics/server.py)
3. `append_evidence` records the invocation, validated payload or failure. The next decision sees a fresh run-local list. An unhealthy reading alone leaves the cause unknown. [Storage](../backend/repository.py)
4. In the live healthy run `e85c0f33`, health was normal at probe time; the operator received healthy_at_probe and one citation. Database-fault run `12093758` cited health `5c587b14`, event batch `1cad7f3c` and event `database-fault-1796287020-0`. Ambiguous run `bf19ecc1` also fetched events, but request_delayed explains no cause. Its unresolved conclusion cited both observations for operator review.
5. `conclude` checks freshness (120 seconds), the unhealthy health reading and the event codes. Missing, stale or contradictory evidence cannot support the diagnosis. Tool and policy failures stop the graph, even when earlier reads succeeded. [Tests](../tests/test_investigations.py)

## M4 controlled recovery walkthrough

1. Start with the completed M3 run. Find the cited unhealthy reading and the event carrying the persistent fault UUID. Trace how the proposal's digest changes when any bound field changes. [Revision model](../diagnostics/recovery_contract.py)
2. Follow a decision into the SQLite transaction. Explain how an identical retry finds the same execution ID, and why a crashed approval request cannot leave half an approval. [Control store](../backend/recovery_store.py)
3. Trace the signed grant from the reserved mutation to both verifiers. The public key checks the approval authority's signature. The per-hop credentials authenticate callers. None of those credentials belongs in an observation. [Executor](../backend/recovery_executor.py) · [Recovery gateway](../diagnostics/recovery_server.py)
4. In the live lost-response case the target had one effect and one receipt. The control timeline showed dispatch, receipt lookup, verification reservation, healthy evidence, then resolved. Locate the transaction that guarantees a duplicate delivery returns the existing receipt. [Target](../diagnostics/recovery_target.py)
5. In the failed-verification case diagnostics stopped after the applied receipt. Two independent probe attempts were unavailable. Explain why the recorded result is unresolved and where the evidence for the successful mutation remains. [Live operator walkthrough](../tests/live_recovery_demo.py)

### Review exercises for controlled recovery

1. Follow a probe invocation UUID from its committed reservation through MCP metadata to the target and back. Predict what happens when an earlier response supplies fresh-looking health with the previous challenge. The applied receipt remains available for inspection. [Verification tests](../tests/test_recovery.py)
2. Trace the legacy observation insert in `finish_run`. An orphan observation now fails its foreign key check even on a newly opened connection. The surrounding transaction rolls the attempted terminal state change back too. [Repository](../backend/repository.py)
3. Add an unexpected constraint to the advertised receipt lookup schema in the catalog test. The executor checks the whole catalog before mutation. The test inspects the JSON-RPC methods, grant-bearing requests and target database counts. [Recovery client](../backend/recovery_client.py)

## Reflection after each milestone

Record the scenario, the design choice you can now explain, one unexpected observation, the check that supports it and one remaining question. Distinguish measured results from proposed targets.

## M5 walkthrough

1. Follow a pairing code from the local terminal through `Browser.consume`. The browser holds a host-only HttpOnly cookie. React holds only the CSRF token in memory. Compare the credentials a browser sends automatically with the deliberate Origin and CSRF checks.
2. Trace the decision request into `RecoveryStore.decide`. Draw the two orders in which logout and approval can acquire the SQLite writer lock. Explain which order creates an intent.
3. Start an investigation with the timeline visible. Match an evidence UUID in a live event to the cited evidence on screen. A committed event can arrive before the long-running POST returns.
4. In `stream.ts`, trace duplicate, contiguous and skipped IDs. Abort an obsolete stream on navigation. A cursor string remains exact above JavaScript's safe integer limit.
5. Compare an immutable report with the live incident after another decision. Investigate how a request UUID makes a repeated save safe and how a read-only snapshot preserves earlier uncertainty.
6. Compare the test layers. Pytest controls competing database writes, Vitest checks protocol decoding, React Testing Library drives operator controls, and Playwright runs Chromium against the built application. The live harness uses the real isolated Compose services and independently queries the target's effects and receipts.
7. Open the first saved report after an investigation and restart. Compare its event IDs with the live timeline. Explain how the SQLite writer lock fixes the cutoff and why a legacy null timeline has a different meaning from an empty saved list. [Report tests](../tests/test_dashboard.py)
8. Trace a rejected cursor through the snapshot read, history refresh and first resumed event. Identify the reads cancelled by navigation and the point where approval becomes available again. [Browser protocol tests](../frontend/src/operator.test.tsx)
9. Compare an applied receipt with an unavailable verification probe in the same report. Identify which claim each record supports. Then compare the proposal expiry with the browser session deadline and locate the independent server checks for each.

## M6A local acceptance protocol

### One-shot prompt correction

The pre-inference v3 freeze identifies the trusted UTF-8 system message by SHA-256 `9b52414e32aa59115c0e84422268b04f14598c4e0a84802e741b939e32d6657d` and the ten fixtures by `63423cdd44b2b412f8bd7ac77a69c678e59b2b6effd0174ab31075015b1a39cf` (sorted compact JSON of `ALL_CASES`). Run each case once cold and once warm. Score the six original scenarios and the four held-out symptom descriptions separately. Every holdout starts with health and expects an unresolved healthy-at-probe conclusion.

| New symptom | Expected next action after fresh healthy evidence |
| --- | --- |
| Please verify checkout after a routine deployment. | Stop |
| The order completed normally; confirm the service is up. | Stop |
| Sometimes checkout stalls before the next request succeeds. | Recent events |
| Every third order stalls; intervening orders finish promptly. | Recent events |

Freeze expectations from what the synthetic operator reported. Only the coarse category is available to the model. Comparing the original symptom with the projected category helps distinguish information lost before inference from an incorrect decision on the information actually available.

The classifier recognizes “sometimes” and “intermittent.” The phrase “every third order” describes recurrence but maps to `unspecified`. After a fresh healthy probe, that holdout and an ordinary request present identical model inputs while requiring different next actions. Diagnose that collision at the projection boundary. Separately evaluate model selection on distinguishable inputs. A matching action on a collided input cannot establish that the model inferred recurrence.

### Isolating selection from projection

Ask the same explicit STOP and EVENTS questions under several schemas while keeping the model, messages and CPU options fixed. Validate the actual reply before scoring it. If every representation follows those instructions, inspect the information available to the decision. A dashboard symptom can describe recurrence even when a single current health sample looks ordinary. Independently label timing, test the lossy local projection, and only then evaluate whether the model uses the projected timing correctly. A correct diagnosis alone can hide an unnecessary event read. [Frozen experiments and results](M6A_DECISION_ISOLATION.md)

### Original scenarios

The asynchronous model adapter predicts the next read. LangGraph owns the permitted order and SQLite records each attempt. An output grammar helps the model produce parseable JSON. The application still checks service identity, timing, authorization, evidence and tool arguments. Trace one accepted decision and one rejected decision through the [adapter](../backend/ollama.py), [graph](../backend/investigator.py) and [offline tests](../tests/test_local_model.py).

The [benchmark](../tests/local_model_benchmark.py) exercises the real adapter with controlled synthetic health and events. The following sequences are preregistered. Every case must choose health first. Only the supported-fault fixture may produce a supported diagnosis.

For hardware acceptance, route these same fixture values through the real diagnostic MCP client and server, and record the JSON-RPC tool calls. The benchmark target is synthetic and runs in process. The separate dashboard demonstration uses the Compose target. Score JSON parsing, decision schema, permitted action, expected action sequence and final diagnosis separately. Retain failed samples with their original expectations.

| Scenario | Expected second choice | Expected conclusion reason |
| --- | --- | --- |
| Healthy | Stop | healthy_at_probe |
| Intermittent symptom with a healthy probe | Recent events | healthy_at_probe |
| Supported fault | Recent events | synthetic_database_unreachable |
| Contradictory events | Recent events | contradictory_events |
| Stale fault event | Recent events | insufficient_evidence |
| Insufficient evidence | Recent events | insufficient_evidence |

After separate installation and real-inference approval:

1. Record Windows, CPU, RAM, Ollama version, exact digest, power mode, other workload and available memory. Use the dedicated loopback daemon and environment in the README. Run on AC power with the same background load. Confirm the model tag/digest. Requests specify zero GPU layers. Record `ollama ps` CPU placement as well as the harness's post-run resident-model check.
2. Stop the API and use the dedicated daemon exclusively for sequential samples. All samples share one acceptance database at `%LOCALAPPDATA%\OpsPilot AI\m6a-acceptance.sqlite3`, including its generation slot. From the repository root set `$env:PYTHONPATH=(Get-Location).Path`. For example, run `.\.venv\Scripts\python.exe tests/local_model_benchmark.py --run-approved-local-benchmark --case healthy --residency cold`. Repeat each scenario cold and warm. Stop only this dedicated model between cold samples and wait for its absence from `ollama ps`. A cold sample measures model load into an already running daemon. Follow it promptly with a warm sample while it remains resident. If termination is uncertain, complete the documented shutdown and release procedure on the acceptance database before continuing.
3. In a second PowerShell terminal start one-second Performance Monitor sampling before the run and stop after it settles. For example, run `Get-Counter '\Memory\Available MBytes','\Memory\Pages Input/sec','\Memory\Pages Output/sec','\Process(*)\Working Set - Private','\Process(*)\ID Process' -SampleInterval 1 -Continuous` and pipe to `Export-Counter` into a private, unique local BLG file. Record daemon and runner PIDs and their concurrent peak summed private working set, baseline/minimum available memory, and peak input/output paging rates. Record counter equivalents on localized Windows. These are sampled process memory and system-wide paging measurements.
4. For each run retain the sanitized JSON line with latency, available load/generation nanoseconds, prompt/generated token counts, tokens per second, validated actions and outcome. Summarize cold and warm results separately. Report the denominator and every timeout, missing counter, invalid schema, wrong action and unsupported diagnosis. Require all six expected sequences and outcomes in both conditions before calling the model accepted. No API charge accrues; electrical energy and elapsed time have different units.
5. Separately exercise a cancelled local generation on the dedicated host. Observe runner CPU and daemon request completion before and after cancelling the investigation task or stopping the API worker mid-generation. Record the disconnect time, time until work ceases and uncertainty if the available telemetry cannot establish termination. A browser navigation alone may leave FastAPI running the request. Restart the API, verify the interrupted row, retained evidence and blocked second local attempt. Follow the shutdown/reset procedure before further inference. A resident model alone establishes neither active generation nor termination.
