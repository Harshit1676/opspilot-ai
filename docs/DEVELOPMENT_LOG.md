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
