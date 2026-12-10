# Product requirements

A student operator should be able to demonstrate why a service failed, what evidence supports the diagnosis, who authorized a repair, and whether it worked. The reviewer should be able to reconstruct that story from a saved incident.

## Functional requirements and acceptance scenarios

| ID | Capability | Review gate using synthetic data |
| --- | --- | --- |
| F1 | Create and track incidents | Submit a title, symptom and configured service ID. Retrieve the same ID and status after restart. Reject unknown services. |
| F2 | LLM-driven investigation | Given a symptom, the investigator requests an observation and uses its result when choosing the next step. Record the proposed action, its disposition and any validation failure. The evidence-based conclusion records the diagnostic reason. |
| F3 | Dynamic diagnostic selection | Give the investigator health and recent-event tools. Two scripted scenarios exercise different valid choices. Reject invented tool names and invalid arguments. |
| F4 | Custom MCP servers | Discover the diagnostic tools from a configured server using the MCP Python SDK. Validate structured responses. An unavailable server produces a visible failure event. |
| F5 | Evidence-based root cause analysis | For a seeded demo fault, cite evidence IDs that support the diagnosis. With conflicting or missing evidence, record uncertainty and request review. |
| F6 | Human approval | Display target, proposed action, arguments, expected effect and evidence. Exercise approve, deny and expired decisions. Only a current approval can authorize execution. |
| F7 | Restricted recovery | Clear one seeded fault on one allowlisted isolated service. Reject changed arguments, cross-service requests and replayed approvals. |
| F8 | Recovery verification | Perform a fresh read-only probe after the action. A successful action receipt followed by a failing probe leaves the incident unresolved. |
| F9 | Incident reports | Reopen a report showing timeline, cited observations, diagnosis or uncertainty, approval decision with operator identity, decision timestamp and exact proposal revision, attempted action and verification outcome where applicable. |
| F10 | Live execution dashboard | During a run, show ordered progress without a manual refresh. After disconnect, resume from the last event ID and display each event once. |
| F11 | Automated evaluation and testing | Run deterministic scenarios for supported diagnosis, insufficient evidence, denied repair and failed verification. Report observed results and fixture versions. |

## M1 incident API contract

All three endpoints return JSON. The development API binds to loopback by default. The two incident endpoints require the configured local operator bearer token in the Authorization header.

| Endpoint | Success |
| --- | --- |
| `GET /health` | Public liveness check. Return 200 with only `{"status":"ok"}`. |
| `POST /api/v1/incidents` | Validate the request, persist the incident in SQLite and return 201 with the complete record. Creation grants no diagnostic or recovery authority. |
| `GET /api/v1/incidents/{incident_id}` | Accept a UUID path parameter. Return 200 with the complete persisted record. |

### Request and record

The creation body accepts exactly three required string fields. Validate title and symptom lengths on the submitted strings, reject empty or whitespace-only values, and trim surrounding whitespace before storage. Match the service identifier exactly against local configuration.

| Field | Validation |
| --- | --- |
| `title` | Up to 120 characters inclusive. |
| `symptom` | Up to 2000 characters inclusive. |
| `service_id` | The initial configured identifier is `order-service`. Reject unknown IDs. |

Example creation request and corresponding 201 body (illustrative values):

```json
{"title":"Order submission stalled","symptom":"The order form times out.","service_id":"order-service"}
```

```json
{
  "incident_id": "b38dbcae-1a9b-4a0a-8965-127a1189b3ab",
  "title": "Order submission stalled",
  "symptom": "The order form times out.",
  "service_id": "order-service",
  "status": "open",
  "created_at": "2026-12-02T09:30:00Z",
  "updated_at": "2026-12-02T09:30:00Z"
}
```

Generate a unique UUID on the server. Persist all seven response fields. Set the initial status to `open` and both timestamps to the creation instant. Serialize timestamps in RFC 3339 UTC with a trailing `Z`. Retrieval preserves the stored values.

### Errors

Use the same JSON envelope for all contract errors, including FastAPI validation failures. The stable code identifies the error class, the message is safe to display and fields lists offending parameter names. Use an empty array for request-wide errors. Omit submitted values, credentials and internal exception details.

```json
{"error":{"code":"validation_error","message":"Unknown service identifier.","fields":["service_id"]}}
```

| HTTP status | Code | Meaning |
| --- | --- | --- |
| 401 | `unauthenticated` | Missing or invalid bearer token on either incident endpoint. Authenticate before disclosing incident details. |
| 403 | `forbidden` | An authenticated request fails an applicable authorization or origin policy. |
| 404 | `incident_not_found` | The UUID is valid and the incident does not exist. |
| 422 | `validation_error` | Invalid body, field, unknown service ID or malformed UUID. |

### M1 acceptance tests

| Case | Required assertion |
| --- | --- |
| Public health | Without credentials, health returns 200 and exactly the documented liveness body. |
| Create and retrieve | An authenticated valid POST returns 201. Assert the seven fields, initial open status, a server-generated UUID and two equal, parseable UTC timestamps ending in Z. An authenticated GET returns 200 and the same record. |
| Unique identifiers | Two successful creations with identical input receive distinct UUIDs. |
| Invalid input | Exercise missing, extra, non-string, empty and whitespace-only fields. Accept title and symptom at their limits and reject each one character over. Reject a malformed path UUID. Assert 422 and the structured error. |
| Unknown service and missing incident | Reject an unconfigured service with 422. Retrieve an unused valid UUID with valid credentials and assert 404. Check the distinct error codes. |
| Access policy | Exercise missing and incorrect bearer tokens on both incident endpoints (401), and an authenticated request with a disallowed Origin (403). Check the error envelope and absence of reflected secrets. |
| Restart durability | Create through the API, close the application and its database connection, start a fresh application against the same database file, and retrieve the identical record using the configured token. |

## M3 investigation API

Under `/api/v1/incidents/{incident_id}/investigations`, POST waits for a new run and returns 201 with its status, ordered evidence and conclusion. GET on the collection returns the latest 20 run IDs in descending creation order; GET on `/{run_id}` returns that incident's run or 404. The M1 bearer and Origin rules apply. A second active POST receives 409. A running record has no conclusion yet.

A terminal conclusion has outcome supported or unresolved, a reason, evidence IDs and any supporting event IDs. Operators can find an interrupted run from the collection after restart. A follow-up POST starts a new run. M1 incidents and the M2 observation-shaped responses on `/runs` retain their original contracts.

## Controlled recovery API

The loopback operator API applies the existing bearer and Origin checks to every recovery resource. The server maps the authenticated credential to a configured operator ID. All resource paths below are relative to `/api/v1/incidents/{incident_id}/recoveries`.

| Request | Contract |
| --- | --- |
| POST collection with `{"run_id":"<uuid>"}` | 201 with a proposal derived from a completed, supported investigation of this incident. An identical source returns its existing proposal. |
| GET `/{proposal_id}` | 200 with the current revision, cited evidence, digest, expected effect, expiry, decision, execution ID, receipt, verification attempts and ordered events. |
| POST `/{proposal_id}/revisions` with `{"expected_revision":1,"run_id":"<new uuid>"}` | 201 after replacing the current pointer with a newly derived immutable revision. Only a still-pending revision can change. |
| POST `/{proposal_id}/decisions` with `{"revision":1,"digest":"<returned digest>","decision":"approve"}` | 202 for an active execution. Read the recovery resource for the final result. Denial uses `deny` and returns 200. Matching retries return the existing execution or terminal record. |

Reject missing authentication (401), disallowed Origin or disabled recovery (403), missing incident-scoped records (404), conflicting or expired decisions and ineligible evidence (409), and malformed or extra request fields (422). Use the existing error envelope. Decision time and identity are server-owned. Recovery clock fields use UTC Unix seconds. M1 incident status remains open; recovery state and outcome belong to the separate resource.

A resolved recovery requires approval of the exact revision, an applied target receipt, and an independent fresh healthy observation. Denial, expiry or unsuccessful verification ends unresolved. A known pre-dispatch failure or target precondition rejection ends failed. An unconfirmed effect after possible dispatch ends uncertain and blocks replacement recovery. [Operator routes](../backend/recovery_api.py)

## Non-functional requirements

- **Safety and privacy.** Test malformed input, instruction-like log lines and unknown targets. The policy boundary must reject unauthorized calls. Check that seeded credential markers never appear in stored evidence, prompts or browser events.
- **Bounded execution.** Configure maximum steps, tool duration, result size and elapsed investigation time. Force each limit in tests and verify a recorded stop reason.
- **Durability and auditability.** Persist transitions and ordered events together. Restart at approval and after dispatch. Demonstrate a recoverable timeline and at most one application of the approved effect.
- **Reproducibility.** Run core tests offline with a scripted model and synthetic service fixtures. Record model and fixture configuration for optional live demonstrations.
- **Usability.** A reviewer can trace each factual diagnosis claim to a specific observation and distinguish service failure, tool failure and inconclusive verification in the interface.

## Limitations and exclusions

The initial deployment serves one local operator and one active investigation. A simulated health check establishes recovery only for its defined condition. LLM quality depends on evidence and the selected model. Use synthetic operational data throughout.

Production infrastructure, arbitrary commands or file reads, autonomous approval, internet target discovery, multi-tenant identity, enterprise incident integrations and multi-agent coordination are outside the demo scope.

## Dashboard API and acceptance

The dashboard is enabled by explicit browser-mode configuration. All paths below use `/api/v1`. A session response supplies the configured operator and an in-memory CSRF token. A browser mutation requires the exact configured Origin and one `X-CSRF-Token` header. A missing, expired or revoked session yields 401. Policy failure yields 403. Pairing accepts JSON and an exact Origin, returns 415 for another media type and 429 on rate limits. CLI callers retain existing bearer and optional-Origin semantics.

| Endpoint | Observable result |
| --- | --- |
| POST /session, GET /session, DELETE /session | Pair using `{"code":"…"}` or inspect the session. Both responses include `expires_at` in Unix seconds. Logout revokes the session and expires the cookie (204). |
| GET /dashboard, GET /incidents | Persisted totals and a descending keyset page of incidents. |
| GET /incidents/{id}/investigation-history, /earlier-observations, /recoveries | Incident-scoped pages with evidence, pre-run observations or revision/decision/receipt/verification history. Child paths share the incident prefix. |
| GET /incidents/{id}/timeline, /events | Ascending committed events with snapshot high-water, or replayable SSE. Event IDs use canonical incident UUID, dot, decimal sequence. |
| GET /incidents/{id}/timeline/snapshot | Return the latest 200 committed events in ascending order and the high-water cursor observed in the same read transaction. An empty incident timeline has sequence zero. |
| POST /incidents/{id}/reports | Body contains a request UUID in `request_id`. A fresh request creates a version (201). Reusing that UUID returns the original version. |
| GET /incidents/{id}/reports, /reports/{version} | Page saved versions or retrieve the immutable snapshot at that incident and version. |

List pages return `items` and nullable `next_cursor`; follow a cursor on its originating collection. The timeline instead returns `items` and `high_water`. Supply `cursor` for snapshot pages and `Last-Event-ID` for stream replay. Limits range from 1 to 100. Invalid or foreign cursors produce 422, future stream positions 409 and unavailable positions 410. Snapshots over one MiB produce 413. A missing child produces 404.

Acceptance requires live evidence before the investigation POST finishes, replay without duplicates, approval against a frozen revision, zero effects on denial, visible unresolved verification after an applied receipt, report retrieval after restart and session rejection after logout. Earlier resources retain their available timestamps and evidence. M1 incident status stays open through recovery.

The dashboard summary returns counts for every persisted recovery state in `recoveries_by_state`, including zero counts. A pending proposal may have expired since the last write. Decision controls require a live connection, current recovery data and an unexpired revision. Passive reads leave the session idle deadline unchanged. Session-authenticated reads and POSTs advertise the effective deadline in `X-OpsPilot-Session-Expires`. A rejected CSRF check cannot extend it.

Each new report uses snapshot format 2. It records the saving principal, each committed event through the cutoff in order, approval attribution, receipts and verification evidence. The one-MiB limit covers the entire serialized snapshot. An oversized save returns 413 without allocating a stored version. Reading or resubmitting an older format-1 report returns null timeline and saver with an explicit missing-history explanation. Report version numbers remain incident-local and independent of snapshot format.

## M6A investigation decisions

An authenticated `POST /api/v1/incidents/{id}/investigations` accepts an optional JSON object with one field, `decision_mode`, either `deterministic` (default) or `llm` (explicit local opt-in). Bodyless requests and the M2 health-only route use the offline policy. Existing browser Origin, session and CSRF checks apply. A disabled local mode returns 409. Authenticated `GET /api/v1/local-model` checks readiness without generating text. With local mode enabled, a started run returns its recorded terminal state even when the provider fails.

The model may select health or stop initially, then recent events with limit four or stop after validated health. Two completed reads or any diagnostic failure end selection. A supported diagnosis requires committed unhealthy health plus fresh corroborating database-fault events for the same service and no contradictory database event. A decision alone cannot support a diagnosis or authorize a repair.

Acceptance includes explicit per-run selection, strict loopback contract and full digest checks, bounded reads, cancellation, restart without replay, zero provider requests in deterministic mode, historical report readability and separately attributable model measurements. Runtime budgets are two decisions, two reads, 30 seconds per decision and 75 seconds per local investigation. Deterministic investigations keep their eight-second limit. The deployment target for model API spending is ₹0. Real CPU performance and model quality require a separate measured acceptance run.
