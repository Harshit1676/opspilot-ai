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
