# OpsPilot AI

OpsPilot AI is a local incident investigation demo. An operator reports a failing synthetic service, follows the investigator's evidence and decides whether to authorize a specific repair. A target receipt records the effect. A fresh health check determines the recovery outcome.

**Milestone 6A adds optional local model selection for diagnostic reads.** Deterministic mode remains the default. With the bounded recurrence field, the local CPU model matched all 12 original action sequences and 10/12 fresh holdout sequences. It made an unnecessary read in both runs of an ambiguous ticket. All 24 final diagnoses matched. The full evaluation gate remains unmet. [Local model setup](#m6a-local-model-investigations) · [Decision isolation and measured results](docs/M6A_DECISION_ISOLATION.md)

**Milestone 5 adds the operator dashboard.** Pair a browser, follow evidence as it arrives, review the exact recovery proposal and reopen a saved report after restart. [Dashboard setup](#m5--operator-dashboard)

**Milestone 3 investigates a reported incident using health and recent synthetic events.** The local operator starts each run explicitly. A supported diagnosis cites its observations and event IDs. Insufficient evidence produces an unresolved result for operator review. [Investigation walkthrough](docs/LEARNING_NOTES.md#m3-investigation-walkthrough)

**Milestone 4 adds operator-approved recovery for one persistent synthetic database fault.** A proposal cites a completed investigation. Approval creates one execution ID. The target commits its receipt together with the repair, and the operator can inspect a fresh verification result. [Recovery contract](docs/PRD.md#controlled-recovery-api)

## Run locally on Windows

From the repository root with Python 3.11.9, run these PowerShell commands. Dependency installation needs the package index or a populated local cache. The test suite runs offline.

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m pip check
.\.venv\Scripts\python.exe -m pytest -q
$env:OPSPILOT_OPERATOR_TOKEN = & .\.venv\Scripts\python.exe -c "import secrets; print(secrets.token_urlsafe(32))"
.\.venv\Scripts\python.exe -m uvicorn backend.main:create_app --factory --host 127.0.0.1 --port 8000
```

The token belongs to this shell. To test with the same environment, set it in a parent shell and start the server command in a child PowerShell, or supply the same private token to a second client shell. Restart the server from the same directory to reopen `opspilot.sqlite3`. The [.env.example](.env.example) lists the process variables. Set them in the environment before startup. An absent token leaves only public liveness available among the three contract endpoints.

```powershell
$base = 'http://127.0.0.1:8000'
$headers = @{ Authorization = "Bearer $env:OPSPILOT_OPERATOR_TOKEN" }
Invoke-RestMethod "$base/health"
$body = @{ title='Order stalled'; symptom='Checkout timed out'; service_id='order-service' } | ConvertTo-Json
$incident = Invoke-RestMethod "$base/api/v1/incidents" -Method Post -Headers $headers -ContentType 'application/json' -Body $body
Invoke-RestMethod "$base/api/v1/incidents/$($incident.incident_id)" -Headers $headers
```

Python's built-in SQLite driver handles persistence. The tested direct package versions are FastAPI 0.136.1, Pydantic 2.13.4, Uvicorn 0.47.0, Pytest 8.4.2 and HTTPX 0.28.1. [Full dependency pins](requirements.txt)

## M2 · First MCP observation

With the API running and the incident, base URL and authorization header from the example above, start the isolated demo. The default fixture is unhealthy. Only the diagnostic gateway publishes a port, on loopback. The operator explicitly creates a run and can retrieve it later using both IDs.

```powershell
docker compose --project-name opspilot-m2-review config --services
docker compose --project-name opspilot-m2-review up --build -d
$runs = "$base/api/v1/incidents/$($incident.incident_id)/runs"
$run = Invoke-RestMethod $runs -Method Post -Headers $headers
Invoke-RestMethod "$runs/$($run.run_id)" -Headers $headers
```

Set `$env:ORDER_FIXTURE='healthy'` and run `docker compose --project-name opspilot-m2-review up -d order-service` to replace the fixture. Submit a fresh POST once the service is ready. To reproduce the timeout, pause only this project's order-service, POST, then unpause it. To reproduce an unavailable MCP server, stop only this project's diagnostics service and POST again. Use `docker compose --project-name opspilot-m2-review down` for cleanup. Restore `ORDER_FIXTURE` to `unhealthy` for the seeded case.

A 201 means a terminal run was saved. Read `outcome`, `validated` and `health_status` together. A valid unhealthy observation has `observed / true / unhealthy`; a failed connection has `mcp_unavailable / false / null`. A second concurrent POST receives 409 while the investigator is busy. Restarting the API with the same SQLite file preserves completed runs. [M2 walkthrough](docs/LEARNING_NOTES.md#m2-code-walkthrough)

## M3 · Evidence-dependent investigation

Start the API and Compose demo as above. With an existing incident and the same bearer headers, use the investigations endpoint. Each POST creates a fresh run.

```powershell
$path = "$base/api/v1/incidents/$($incident.incident_id)/investigations"
foreach ($fixture in 'healthy','database-fault','ambiguous') {
    $env:ORDER_FIXTURE = $fixture
    docker compose --project-name opspilot-m2-review up -d order-service
    # Wait for the recreated service to be ready before submitting.
    $run = Invoke-RestMethod -Method Post $path -Headers $headers
    $run | ConvertTo-Json -Depth 10
}
Invoke-RestMethod "$path/$($run.run_id)" -Headers $headers
docker compose --project-name opspilot-m2-review down
```

Healthy stops after one GET. An unhealthy result requests up to four recent events. The database-fault fixture supplies an explicit database-unreachable signal; ambiguous supplies only a delayed request. Review the returned reason and evidence IDs before starting a new run. The original M2 `/runs` endpoint remains a single health read.

## Controlled recovery demo

With Docker Engine running, make ports 8001 and 8002 available. From the repository root run:

```powershell
.\.venv\Scripts\python.exe -m tests.live_recovery_demo
```

The operator-side walkthrough generates temporary credentials and a signing key in memory, starts a uniquely named Compose project, creates a real M3 investigation for each case, and submits the specified decision through FastAPI's test client. Both MCP exchanges use real container networking. It prints the target database's effect and receipt counts for success, denial, a dropped response and unavailable verification. Each case owns a disposable target volume that the harness removes. Ordinary Pytest runs use temporary databases and in-process transports.

For an interactive deployment use `compose.yaml` plus `compose.recovery.yaml`. Keep the existing operator bearer, Origin and control database configuration. Provision three distinct random bearer credentials for the operator, executor and target, and an Ed25519 keypair. Encode each raw 32-byte key in standard base64. Preserve this private configuration across restarts. Supply values from your local secret store to the processes below.

| Process | Private runtime configuration |
| --- | --- |
| Local FastAPI | `OPSPILOT_OPERATOR_TOKEN`, `OPSPILOT_OPERATOR_ID`, `OPSPILOT_APPROVAL_PRIVATE_KEY`, `OPSPILOT_EXECUTOR_TOKEN` |
| Recovery MCP | `OPSPILOT_EXECUTOR_TOKEN`, `OPSPILOT_TARGET_TOKEN`, `OPSPILOT_APPROVAL_PUBLIC_KEY` |
| Persistent order service | `OPSPILOT_TARGET_TOKEN`, `OPSPILOT_APPROVAL_PUBLIC_KEY` |

Run `docker compose -p opspilot-recovery -f compose.yaml -f compose.recovery.yaml up --build -d`, then start the API as above with one worker. Use the incident's `/investigations` route followed by the recovery endpoints. On shutdown, use the same Compose arguments with `down` to retain the manual demo's named volume and receipts. A missing private signing key leaves recovery disabled. Base Compose alone retains the stateless M2/M3 fixtures.

## Verification

The [backend CI workflow](.github/workflows/ci.yml) checks pull requests targeting `main` and pushes to `main` on Python 3.11.9. It caches pip downloads, installs the pinned requirements, runs `pip check` and executes the offline tests with temporary SQLite databases.

Malformed JSON syntax and invalid JSON byte encoding on incident creation return 422 with `validation_error`. Other HTTP 400 failures retain their status and use the sanitized `http_error` envelope.

## Read in order

1. [Product requirements](docs/PRD.md) define the demo and its acceptance scenarios.
2. [Architecture](docs/ARCHITECTURE.md) follows an incident across the trust boundaries.
3. [Decision record](docs/DECISIONS.md) explains the choices and open questions.
4. [Roadmap](docs/ROADMAP.md) divides implementation into independently reviewable slices.

Use the [learning syllabus](docs/LEARNING_NOTES.md) and [interview questions](docs/INTERVIEW_QUESTIONS.md) to prepare a walkthrough. The [development log](docs/DEVELOPMENT_LOG.md) records completed work. Contributors should read the [development rules](AGENTS.md) and [license notice](LICENSE).

## M5 · Operator dashboard

The dashboard pairs one browser with a local operator and follows committed incident events. Approvals use the same M4 decision, signature and receipt path as the CLI. The open incident and its recovery outcome appear separately. [Live overview](docs/dashboard/overview.png) · [Operator confirmation](docs/dashboard/approval.png)

The overview counts recoveries by their stored state. Open the incident to check whether a pending revision is still eligible for approval. The dashboard closes an expired confirmation and disables decisions while recovery history is stale. If the event cursor becomes invalid, it reloads the latest 200 events and the current histories before resuming. After three unsuccessful resets, reopen the incident.

A saved report includes the operator, decision attribution, the full committed timeline through its cutoff, target receipts and independent verification results. An applied repair can still have an unresolved outcome. Older reports identify unavailable history explicitly. The session deadline shown in the workspace uses the earlier of the idle and absolute deadlines.

Use Python 3.11.9 and the official Node **24.23.0** LTS distribution with bundled npm **11.21.3**. On Windows, download the x64 ZIP, check its SHA-256 against the release SHASUMS, extract it into a dedicated directory and prepend that directory to the current shell's PATH. Check `node --version` and `npm --version` before continuing. This also works alongside a system-wide Node installation. [Official release archive](https://nodejs.org/en/download/archive/v24.23.0)

```powershell
Push-Location frontend
npm.cmd ci
npm.cmd run typecheck
npm.cmd test
npm.cmd run build
Pop-Location
$env:OPSPILOT_BROWSER_MODE = 'loopback'
$env:OPSPILOT_ORIGIN = 'http://127.0.0.1:8000'
$env:OPSPILOT_OPERATOR_ID = 'demo-operator'
.\.venv\Scripts\python.exe -m uvicorn backend.main:create_app --factory --host 127.0.0.1 --port 8000
```

From another trusted terminal with the same browser settings, working directory and database path, run `python -m backend.browser` using the project interpreter. Open the configured origin and enter the displayed single-use code. The server must have initialized the database first. Keep the terminal and control database private. Set up the M4 recovery stack and its private runtime configuration to enable repair. Browser pairing by itself also supports incident tracking when recovery is disabled.

For Vite development, set the backend's expected origin to `http://127.0.0.1:5173` and restart it. From `frontend`, run `npm run dev`. Open port 5173. The proxy forwards the original Host and Origin to the loopback API on port 8000. For HTTPS use `OPSPILOT_BROWSER_MODE=https`, an exact HTTPS origin and a trusted TLS terminator preserving its Host. Use a single API worker. The built app serves JavaScript and styles from its own origin.

For browser integration verification, first build the frontend and run `npx --no-install playwright install chromium` in `frontend`. From the repository root, set `$env:PYTHONPATH=(Get-Location).Path` and run `.\.venv\Scripts\python.exe tests/dashboard_browser.py`. Add `--compose` for the live demonstrations using free loopback ports 8001 and 8002. The harness generates credentials and removes only its uniquely named demo projects and disposable volumes. [Review evidence](docs/DEVELOPMENT_LOG.md#m5-operator-dashboard)

## M6A local model investigations

Deterministic investigations work with the existing installation. An authenticated operator can select **Local model — Qwen3 4B** for one investigation when the host administrator enables it. The dashboard checks availability on selection and resets to deterministic on submission. A failed model decision ends the run with its recorded evidence. Open the investigation or save a new report to inspect decisions, diagnostic evidence and the final conclusion separately.

The reviewed model is `qwen3:4b-instruct-2507-q4_K_M`, manifest SHA-256 `0edcdef34593eac1aa2be9c7d06c432dcf81945adca5eca2f27662c18f168ba0`. The Windows installer requires at least 4 GB for the installation and the model download is approximately 2.5 GB. Leave additional RAM and disk headroom for the OS, runtime and paging. Installation, the weight download and real inference require separate approval. [Official Windows installation](https://docs.ollama.com/windows) · [Ollama model](https://ollama.com/library/qwen3:4b-instruct-2507-q4_K_M) · [Qwen model card and Apache-2.0 license](https://huggingface.co/Qwen/Qwen3-4B-Instruct-2507)

For an authorized local acceptance run, use one dedicated Ollama daemon on the Windows host. Set `OLLAMA_HOST=127.0.0.1:11434`, `OLLAMA_NO_CLOUD=1` and `OLLAMA_NUM_PARALLEL=1` **before starting that daemon**. Verify its startup configuration and loopback listener. Keep its model store under the local operator's control. In the single FastAPI worker's environment set `OPSPILOT_LOCAL_MODEL=1` and `OLLAMA_NO_CLOUD=1`. The API verifies the exact installed tag and digest on every decision. Its own environment cannot attest to another process's configuration. Keep Compose networking as configured. [Ollama local-only settings](https://docs.ollama.com/faq)

A timeout, cancellation or crash can leave the dedicated generation slot reserved across restart. Inspect the recorded run. Start the API once if necessary to reconcile an interrupted run, then stop it. Quit the daemon, confirm its runner processes have exited and confirm port 11434 is closed. Only then use the project interpreter with `-m backend.reset_local_generation --database <control-db> --confirm-api-daemon-and-runners-stopped` before restarting. This releases a reservation while retaining the audit record. The operator owns this availability trade-off.

The offline suite uses HTTP fixtures. The separate six-scenario acceptance protocol covers CPU placement, speed, memory, paging and cancellation on the actual laptop. Local inference incurs ₹0 in model API charges. Electricity, disk and CPU time are separate costs. [Acceptance protocol](docs/LEARNING_NOTES.md#m6a-local-acceptance-protocol)
