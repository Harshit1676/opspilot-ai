# Development log

## 2026-12-02 · Milestone 0 · Documentation review

- Inspected D:\opspilot-ai on Windows PowerShell. Initially the directory contained only .git. Git reported an unborn main branch and no configured remotes.
- Created the empty local baseline 02c299f on main, then branched to docs/milestone-0-foundation.
- Observed Python 3.11.9, Node.js v25.2.0, Git 2.52.0.windows.1 and Docker Compose v5.5.1 (CLI only). Node 25 has reached end of life. Select a supported LTS release before frontend development. [Node.js release status](https://nodejs.org/en/about/previous-releases)
- Documented product acceptance scenarios, component boundaries, recovery authorization, milestones, learning exercises and interview questions. Established LF checkout policy and local contributor rules.
- Application runtime compatibility and container execution remain untested. This milestone has no application code or dependency installation. Student review is pending.
- Validated the exact 12-file inventory, UTF-8 encoding, LF endings, nine local document links, eleven numbered requirements and both Mermaid block declarations. Diagram rendering was not tested.

## 2026-12-02 · Milestone 0 · Corrections after review of ea39981

- Defined the M1 incident payload, success and error responses, bearer-token boundary and Pytest acceptance cases. The initial service is order-service. A created incident remains open for later investigation.
- Assigned diagnostic contracts to M2, evidence-dependent decisions and operator handoff to M3, approval and recovery safety to M4, and dashboard authentication and SSE replay to M5.
- Recorded Python 3.11.9 pending dependency checks, Node 24 LTS selection before frontend setup and the audited Docker Engine connectivity issue. Provider and spending ceiling remain pending. License changes require owner approval.
- Documentation checks passed for UTF-8 and LF across 12 tracked files, all 12 local link targets including section anchors, the three JSON examples, endpoint and status declarations, both Mermaid block declarations and Git diff whitespace. M1 acceptance tests are specifications for the next review cycle.

## 2026-12-02 · Publication and M0 approval

- Before publication, the baseline and two documentation commits were rewritten with the approved no-reply email. The mapping was 02c299f → fb9e53e, ea39981 → 7848802 and 5ac33ff → 2206347. The published documentation tree matched the reviewed snapshot.
- The owner confirmed independent documentation and architecture review. GitHub reported the public repository's PR #1 open, mergeable and clean at 2206347 with no checks reported. The approved merge commit was e7ffee3. Local main fast-forwarded to it. The 12-file foundation matched the reviewed tree before branching for M1. [Foundation PR](https://github.com/Harshit1676/opspilot-ai/pull/1)

## 2026-12-02 · M1 incident persistence

- Implemented public liveness, bearer-protected creation and retrieval, exact Origin enforcement, strict input validation, UTC records, parameterized SQLite storage and structured errors. The learning notes trace a request through the actual functions.
- Python 3.11.9 and SQLite 3.45.1 were verified locally. Pip's dependency check passed. The offline Pytest suite passed all 33 cases. Starlette emitted one deprecation warning about its HTTPX test-client integration.
- Live loopback HTTP verification used two Uvicorn processes and one temporary SQLite file. Health returned 200, creation returned 201 and retrieval returned 200. After a clean shutdown and restart, the original UUID and all seven record fields matched. Both server processes exited successfully.
- The feature branch is ready for student review. External publication of M1 requires separate approval.

## 2026-12-02 · M1 review corrections

- Published M1 for independent review in [PR #2](https://github.com/Harshit1676/opspilot-ai/pull/2). Restricted HTTP 400 translation to the incident POST's decoder failure. Regression cases exercise malformed JSON syntax, invalid encoding and an unrelated HTTP 400.
- Added read-only GitHub Actions CI for pull requests to main and pushes to main. It uses Python 3.11.9, a requirements-based pip cache, dependency checks and offline tests.
- Local validation passed all 36 tests and pip check. The existing Starlette HTTPX test-client deprecation warning remains.
- The first hosted run stopped before tests because setup-python had no Python 3.11.9 build for Ubuntu 26.04. Pinned the runner to Ubuntu 22.04 to retain the requested interpreter.
- Verified the local author and committer resolve to the GitHub no-reply address. For future GitHub-created merge commits, enable **Keep my email addresses private** under account Settings → Emails. The optional command-line push privacy block provides a separate safeguard. [GitHub commit email settings](https://docs.github.com/en/account-and-profile/how-tos/email-preferences/setting-your-commit-email-address)

## 2026-12-03 · M1 completion and M2 first observation

- Independent M1 review passed. Verified head 8d5a6df and passing PR run 46923698736. Merge commit 137fb91f7b200adec189578a34da3ae537bb8fd4 passed [push-to-main CI](https://github.com/Harshit1676/opspilot-ai/actions/runs/46947975021). M2 branched from that exact commit.
- Implemented one explicit operator-triggered LangGraph node, a scripted LangChain adapter, a real MCP client/server, a synthetic health fixture and a transactional SQLite version-1 migration. No model API is needed.
- Verified Python 3.11.9 with langgraph 1.2.25, langchain 1.5.2, langchain-core 1.8.5 and mcp 1.30.0. The pinned dependency set installed on Windows and in the Linux demo image. Pip check succeeded on both.
- Full Pytest suite passed on both platforms: 36 M1 and 15 M2 cases, 51 total per run with zero failures. The Linux test container ran with networking disabled. Tests preserved an existing M1 incident, upgraded the same database file once, and reopened its saved observation after app recreation.
- Docker Engine 29.10.1 and Compose 5.8.1 ran two end-to-end demonstrations. The seeded fixture returned observed/unhealthy and the healthy fixture returned observed/healthy. Pausing order-service produced timeout (2.56 s end to end in the final run); stopping diagnostics produced mcp_unavailable (2.39 s). Both failure rows had validated=false and null health. A new Uvicorn process reloaded all four records exactly.
- The earlier stop attempt failed at Docker's top-level option parser while the installed CLI versions were changing. The precise transient cause was unconfirmed. Verified project labels and service names before using the long --project-name option. Compose down removed only the review project's two containers and networks. No volumes were deleted.
- Review commands included `python -m pytest -q`, `python -m pip check`, `python -m pip install --dry-run --no-index -r requirements.txt` (in the installed environment), and `git diff --check`. The README gives the live fixture commands. CI remains Docker-independent.

## 2026-12-03 · M3 evidence-dependent investigation

- M2 passed independent review. Two-parent merge 4cda0fabab30ef2dba1be431705557f3b2426a5c passed [main CI](https://github.com/Harshit1676/opspilot-ai/actions/runs/47053345855); the M3 branch started clean at that SHA.
- Added bounded event reads, conditional graph decisions, evidence citations, durable run start, per-call commits and restart reconciliation. Preserved the M2 health-only endpoint and historical observations. Updated schema-version expectations in the M2 migration tests for the new migration.
- All 75 tests passed locally on Python 3.11.9 (36 M1, 15 M2, 24 M3). They include rejection of unexpected MCP content alongside a valid structured payload. Pip check succeeded and the installed environment satisfied the existing pins with the package index disabled. The workflow and dependencies required no changes.
- Docker Desktop initially had an unreachable Linux engine. Started Desktop and ran the isolated opspilot-m3-review project. Three real MCP traces produced healthy_at_probe, synthetic_database_unreachable and insufficient_evidence. All three run snapshots matched subsequent API reads. Project-scoped Compose down removed the containers and networks. Hosted M3 CI requires publication approval.

## 2026-12-03 · M3 review and M4 controlled recovery

M3 passed independent review. PR #4 merged at `6e6bd3df7c3fc671d23f9f3348e70ae1d8a37c05`. Push-to-main CI passed all 75 tests. M4 started on a clean local branch at that commit. [M3 main CI](https://github.com/Harshit1676/opspilot-ai/actions/runs/47075135945)

Implemented the approved single-worker design with a separate approval authority, two independently verified service boundaries, transactional target receipts, and fresh read-only health verification. The target rechecks expiry under its write lock immediately before the effect. The executor commits its reservation before I/O and attaches the signed grant only to the one mutation call. [Architecture](ARCHITECTURE.md#implemented-m4-controlled-recovery)

Python 3.11.9 passed all 117 offline tests in 17.93 seconds (75 existing cases and 42 M4 cases). The migration selection passed four tests. Two initializations against a populated v2 fixture preserved all four legacy tables' records and passed the foreign key check. The earlier schema tests now expect v3 and reject v4. Pip check passed with the existing pins, including PyJWT 2.15.1 and cryptography 51.0.0.

The live walkthrough used Docker Engine 29.10.1 and disposable project `opspilot-m4-e44bcf602065`. Counts below were read directly from the target database after each case.

| Case | Execution or proposal | Terminal trace | Effects / receipts |
| --- | --- | --- | --- |
| Success | execution `d703712c-4fba-4508-bfe5-80202615e075` | Applied receipt, fresh healthy probe, resolved | 1 / 1 |
| Denial | proposal `365ccf9c-4a98-4321-ad73-e22f658844c4` | Denied, unresolved, zero execution IDs | 0 / 0 |
| Dropped response after commit | execution `ed4f868b-9ac2-41f0-9c52-e746cbdcf6af` | One dispatch, one receipt lookup, fresh healthy probe, resolved | 1 / 1 |
| Diagnostics stopped after commit | execution `c9c14624-0dd4-4ceb-86a4-3320e1a19e61` | Applied receipt retained, two unavailable probes, unresolved | 1 / 1 |

The harness removed its disposable containers, networks, target volume and project image tags. A manual deployment retains its named volume across normal shutdown. An uncertain execution requires independent operator investigation. Hosted M4 CI awaits publication approval.

## 2026-12-04 · M4 independent review corrections

PR #5 received a conditional pass at `779b6141da4e5d3c8a033810ee7eec47808e4b8c`. Each verification GET now carries the durably reserved invocation UUID to the target and checks the returned echo before resolution. The control repositories enable foreign keys on every connection, including migration and legacy finalization. The recovery client validates both complete tool contracts before releasing a mutation grant.

The full offline suite passed 138 tests in 30.97 seconds, including the original 117. The 21 additional cases cover correlation across the target and MCP boundaries, stale/replayed evidence, orphan rejection and rollback, and rejected catalogs with zero mutation requests. The populated v2 migration test additionally checks foreign-key enforcement and preserved rows across two initializations. Ruff on all affected Python files, pip check and Git whitespace checks passed.

| Repeated live Compose case | Execution or proposal | Result | Target effects / receipts |
| --- | --- | --- | --- |
| Approved repair | execution `0919e6f5-ed3a-4213-aabb-ca2c99b51aee` | Correlated fresh healthy probe, resolved | 1 / 1 |
| Denied | proposal `3d5d8988-117a-45bf-b6d6-40ce5384d54b` | Unresolved, no execution ID | 0 / 0 |
| Response dropped after target commit | execution `ba12b63a-a518-47ea-88cb-c97199c9ca4f` | One dispatch, one lookup, fresh healthy probe, resolved | 1 / 1 |
| Diagnostics stopped after target commit | execution `d9c99b55-10d2-45b4-898c-9683f286f2ea` | Two unavailable probes, applied receipt retained, unresolved | 1 / 1 |

Project-label checks for `opspilot-m4-e751c7cc35c6` returned zero containers, networks, volumes and image tags after cleanup.

## M5 operator dashboard

M4 passed independent correction review and PR #5 merged at `f57133092058c8af4dab81d6fe29a624e385b344`. GitHub reports a successful push run on that exact SHA. [M4 main CI](https://github.com/Harshit1676/opspilot-ai/actions/runs/47187136815)

On December 5, 2026 the local M5 review build passed 164 backend tests (138 prior cases plus 26 dashboard cases), 14 Vitest/component tests and two deterministic Chromium tests. The v3 migration fixture contained investigation, evidence, proposal and denial records. Two initializations preserved every original row, yielded version 4 with valid foreign keys, and created zero historical events. The existing migration expectations now point to v4; the v2 fixture imports only its historical evidence triggers.

Windows verification used Python 3.11.9, SQLite 3.45.1, Node 24.23.0, npm 11.21.3, Playwright 1.58.2, Docker Engine 29.10.1 and Compose 5.8.1. The Node ZIP digest matched the official release list. The portable runtime used a process-local PATH. The locked install, TypeScript check, production build, pip check and Ruff checks on the new modules passed. A Vite proxy smoke test returned 200 for login, 201 for incident creation and delivered the first SSE event. The npm advisory check found zero vulnerabilities after updating the lock. Vite reported two third-party optimization-comment warnings and emitted the production bundle and license notices.

Browser tests exercised a real cross-origin form submission (403), in-flight evidence, replay and logout (subsequent access 401). The decision tests interleaved expiry, logout and operator remapping after request admission. In each rejection case, decision, intent and target effect counts remained zero. Approval committed first survived subsequent logout. A live test exposed an unnecessary confirmation reset on receipt of an already-displayed revision. The corrected UI temporarily disables confirmation while reloading and preserves it only while the reviewed revision and digest match.

### Live Compose evidence

Each row used a fresh isolated target. Chromium paired, created an incident and saved version 1 before investigating. The harness paced the second diagnostic read by two seconds to make the intermediate evidence observable. The first evidence event arrived while the POST was pending, the harness interrupted the SSE reader, and Chromium resumed from sequence 3. Each scenario saved version 2 after the decision, restarted FastAPI on the same control database and reopened both versions. Version 1 still contained zero investigations and recoveries. All incident records retained status `open`.

| Scenario | Incident | Final timeline sequence | Recovery result | Target effects / receipts |
| --- | --- | ---: | --- | ---: |
| Explicit approval | `4f45337e-785f-4992-97eb-f3ec877887de` | 15 | Applied, independently verified healthy, resolved | 1 / 1 |
| Explicit denial | `f4fedcd6-e33c-4c5e-88df-e6b199f6d688` | 8 | Unresolved, denied, no receipt | 0 / 0 |
| Diagnostics stopped after application | `9438f296-5413-40f1-bc13-ca3a36947a06` | 17 | Applied receipt, two `mcp_unavailable` probes, unresolved | 1 / 1 |

The six live Chromium scenario steps passed. Project-scoped checks returned zero remaining containers, networks, volumes or image tags for the three final projects and the earlier interrupted confirmation run. [Real overview](dashboard/overview.png) · [Real approval screen](dashboard/approval.png)

The single-worker deployment supports one active operator and up to 16 incident streams. Reports are bounded to one MiB. Historical records retain known timestamps and leave unavailable times absent. Hosted M5 CI awaits publication approval.

### M5 independent review corrections · December 6, 2026

The independent review of PR #6 at `8927d88f4103a5c0b7497e54793c4681c4c26599` requested changes to report history, expiry presentation, cursor reset and browser contract validation. New reports persist format 2 with the saving principal and ordered timeline in the original save transaction. Format-1 reads identify missing data. The dashboard now shows persisted recovery counts, the effective session deadline and decision eligibility. Unknown events or invalid cursors trigger a bounded read-only refresh. References: [report and timeline implementation](../backend/dashboard.py), [stream reader](../frontend/src/stream.ts), [decision controls](../frontend/src/RecoveryCard.tsx).

Local verification passed 169 backend tests, 28 frontend tests and two offline Chromium tests. TypeScript, the production build, pip check and Ruff on the changed Python files passed. Vite emitted the two previously observed third-party Zod comment warnings. Regression cases cover immutable history across restart, rejection at the report size limit, legacy bytes, rejected CSRF near idle expiry, expired confirmations, invalid frames, cursor recovery and navigation during a pending reset.

| Live Chromium scenario | Incident | Last sequence | Observed recovery | Target effects / receipts |
| --- | --- | ---: | --- | ---: |
| Approve | `13844172-b0ec-4d91-96e4-a99d2c24f9c0` | 15 | Applied receipt and fresh healthy probe, resolved | 1 / 1 |
| Deny | `39f087ef-5c12-451f-848d-49e65cd2709c` | 8 | Denied, unresolved, no dispatch receipt | 0 / 0 |
| Stop diagnostics after repair | `eb9624cc-9ec3-417b-905d-72f7de9398ed` | 17 | Applied receipt, two unavailable probes, unresolved | 1 / 1 |

All six live workflow and restart steps passed. Each incident stayed open, delivered evidence while the investigation was pending, resumed SSE from sequence 3 and reopened report version 1 with its original single event and saver. Target counts came directly from each isolated target database. After cleanup, Docker label queries returned zero containers, networks, volumes and images for all three demo projects.

## M6A local diagnostic decisions · December 7, 2026

M5 PR #6 merged at `cc3bb6f2aa62e992fda1110b15826255fa145e7b`. Its approved baseline was 169 backend, 28 frontend and two offline Chromium tests. [M5 main CI](https://github.com/Harshit1676/opspilot-ai/actions/runs/47678823721)

M6A adds explicit per-run local model selection, a fixed loopback adapter with a pinned digest, a durable decision record and a generation reservation. Investigation history and newly saved reports attribute decisions separately from MCP evidence. The deterministic default, M2 health route and M4 recovery authority retain their contracts. The v4 upgrade and repeated startup tests preserved existing report bytes, left historical decision metadata absent, passed SQLite foreign-key checks and retained an interrupted generation reservation.

| Mock decision trace | Observed outcome |
| --- | --- |
| Healthy → stop | One read, unresolved with `healthy_at_probe` |
| Healthy → recent events | Two reads, unresolved with `healthy_at_probe` |
| Unhealthy → recent database-fault event | Two reads, supported with cited `synthetic_database_unreachable` evidence |
| Unhealthy → stop | One read, unresolved with `insufficient_evidence` |
| Recent events first / health twice | Invalid order with zero reads / duplicate rejected after one committed read |
| Slow second decision | Clipped to the remaining run deadline, first observation retained, second local generation blocked |

On Windows, 209 backend, 31 frontend and two offline Chromium tests passed. These include all six preregistered benchmark fixtures exercised with mocked model responses. TypeScript, the production build, pip check, Ruff and diff whitespace checks passed. Vite reported the two existing third-party Zod annotation warnings. The project dependency manifests and Compose configuration were unchanged.

Environment inspection found Python 3.11.9, no installed Ollama executable or running daemon, about 3.23 GiB free RAM, 35.5 GiB free on C: and 129 GiB on D:. Registry metadata supplied the pinned manifest and chat template. Installation, weight download and real inference were deferred for separate approval. CPU placement, disconnect behavior, memory pressure, real latency and model quality are unmeasured. The [acceptance protocol](LEARNING_NOTES.md#m6a-local-acceptance-protocol) lists the measurements and pass criteria.

### M6A hardware acceptance · December 7–8, 2026

After installation approval, Ollama 0.40.21 ran the pinned Qwen3 model on the Windows CPU with external model-registry HTTP access blocked. The reviewed adapter rejected all 12 native envelopes. The working-tree correction validates the native cached-token counter and constrains decoding to the current read or stop. The graph continues to validate independently. Cold and warm repeat runs produced 24 accepted decisions, 12 correct diagnoses and 10 correct action sequences. Both healthy runs consumed an unnecessary events read. The preregistered gate failed. The real-model dashboard saved both modes and replayed its stream. Cancellation preserved committed evidence, retained the generation slot and required verified shutdown. Windows refusal timing led to a five-second shutdown-probe limit. The final offline suite passed 216 backend, 31 frontend and two Chromium tests. All changes remain local for review. [Acceptance report and screenshots](M6A_LOCAL_ACCEPTANCE.md) · [Measurements](m6a-local-measurements.json)

### M6A prompt correction · December 8, 2026

Verified the actual sanitized messages for ordinary and intermittent symptoms. Froze prompt `local-decision-v3` and four new holdout descriptions before inference. The single revision explained when an additional read resolves uncertainty and what it costs. The model still chose health followed by events for all 20 completed investigations. JSON and schema validity were 40/40. Action sequences matched 10/12 original and 4/8 holdout expectations. All 20 final diagnoses matched, with zero unsupported diagnoses across 18 negative runs. Six extra reads kept the verdict at **FAIL**. The scorer retained one interrupted warm measurement separately and repeated it once with the same frozen inputs. The dedicated local daemon was stopped after evaluation. Hosted API expenditure was ₹0.

The full offline suite passed 221 backend, 31 frontend and two Chromium tests, including the original 249 checks. The five new cases cover projection/choice preservation and scoring all four holdouts. TypeScript, the production build, pip check, Ruff and whitespace checks passed. Vite emitted the two existing Zod annotation warnings. [Complete matrix and limitations](M6A_LOCAL_ACCEPTANCE.md#v3-results) · [Per-decision evidence](m6a-prompt-v3-measurements.json)

### M6A decision failure isolation · December 8, 2026

All three decoder representations followed both direct instructions in every trial (24/24). Retained the existing phase schemas. The bounded recurrence vocabulary identified all 15 synthetic projection labels, including three periodic faults missed by the existing category. Prompt v4 refers to that field. All 12 original investigations passed. Ten of 12 fresh holdout investigations passed; the ambiguous ticket consumed an unnecessary events read cold and warm. Diagnoses matched in 24/24. Every generation completed, all decisions passed validation, and the acceptance database ended with zero reserved slots. The model was unloaded. Keep the overall verdict at **FAIL** pending independent review. [Protocol, reliability, timings and memory](M6A_DECISION_ISOLATION.md)

The offline suite passed 243 backend tests, 31 frontend tests and two Chromium tests (276 total). TypeScript, production build, pip check, whitespace and Ruff E4/E7/E9/F checks passed. The installed Ruff's broader rules reported the same five findings on the parent versions of the affected files (three import-order and two exception-style findings). The build emitted its existing two Zod annotation warnings. No external inference was performed.

### M6A final local comparison

Both verified model identities ran the same frozen v4 policy. Qwen matched 39/44 sequences and Llama 28/44. All 87 completed investigations had correct diagnoses. One Qwen warm residency check interrupted the attempt before inference. Neither model passed the full gate. The backend keeps operator model mode disabled. Validation passed 257 backend, 31 frontend and two offline Chromium tests, TypeScript checking, the production build and pip check. [Protocol, measurements and decision](M6A_FINAL_COMPARISON.md)

### M6A finalization and classroom handoff (December 10, 2026)

Finalized the experimental Ollama integration at the existing evaluation boundary. Qwen matched 39/44 sequences and Llama matched 28/44. All 87 completed investigations produced the expected diagnosis; one Qwen warm attempt stopped before inference. Neither model passed. Deterministic investigations remain supported and neither pin has operator runtime approval. Hosted inference remains disabled at INR 0 development budget.

Reviewed the three Windows batch launchers, their Python helper, the classroom Compose override, guide and two rehearsal screenshots. Verified startup by absolute batch path, generation of a private pairing code, production dashboard availability and both MCP gateways. All three containers came up using the cached image. The existing fixture was healthy with one effect and one receipt. Stop preserved the fixture and control database. The earlier full classroom recovery rehearsal is documented separately.

Validation passed 257 backend, 31 frontend and two Chromium tests (290 total), TypeScript checking, production build, npm dependency tree checks, pip check and Git whitespace checks. The build retained its two third-party Zod annotation warnings. Credential-pattern checks covered reachable blobs, repository files, the frontend build and OCR of the two classroom screenshots. These scans cannot rule out every secret format. The [Gemini proposal](ARCHITECTURE.md#future-gemini-adapter-design) is design-only; no credentials or hosted model calls were used.

### M6A independent review corrections (December 10, 2026)

On `fe226c2`, an authenticated Chromium workspace kept its timeline stream open while `stop.bat` ran. The launcher exited with status 1 after 35.81 seconds. The stop marker and three running containers remained until the tab closed. The classroom server now signals streams to finish and rejects new writes and streams with HTTP 503 during shutdown. A request-scoped dependency waits through approved recovery background work. Uvicorn's five-second fallback starts after admitted writes finish. A launcher timeout retains the live backend's marker and containers for a later stop attempt.

Startup checks the backend listener and the project's published TCP bindings for both MCP gateways before using them. Failed startup rolls back services created or started by that attempt and preserves target volumes. In a live check, unrelated listeners on 8000, 8001 and 8002 each survived a refused startup. A second successful launch reused the three existing container IDs. The model admission correction adds direct authenticated API tests for both pinned models with the real empty runtime allowlist and local enable flag. Both requests returned 409 with zero outbound transport calls. Default investigations completed using deterministic evidence.

Two corrected launcher rehearsals stopped in 6.53 and 7.02 seconds with the incident tab still open. These times include batch startup and Compose teardown. Both cleared the marker, left zero running project containers, and restarted with the original incident. The server logs showed zero Uvicorn timeout cancellations. Reset cancellation and explicit confirmation used disposable projects. The final rehearsal left zero project containers, networks or volumes, and the existing classroom control database checksum was identical before and after. A separate offline test paused delivery of the recovery receipt after the target committed its effect. Shutdown closed SSE and rejected new work while the recovery remained dispatch-reserved. Releasing the receipt allowed fresh verification and resolution with exactly one effect and one receipt.

Windows validation passed 272 backend tests (15 new), 31 frontend tests and two offline Chromium tests, 305 total. TypeScript, production build, pip check and Ruff E4/E7/E9/F passed. Independent review counted six pre-existing extended Ruff findings and one new B904 in the classroom launcher's startup error handler. The publication correction explicitly chains the backend-still-running error to the original startup exception, preserving its cause for troubleshooting. Vite retained its two Zod annotation warnings. Both models retain their original evaluation verdicts. Hosted API expenditure was ₹0.

Git whitespace checks passed. The pre-commit credential scan found no pattern matches across 277 reachable historical blobs, 111 repository files, the dashboard build and OCR of both classroom screenshots. The prohibited-file scan passed across the index and reachable historical paths.
