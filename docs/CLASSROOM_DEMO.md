# December 9 classroom demonstration

## Before projecting

Double-click **start.bat**. The console shows startup progress, target counts and a single-use pairing code. Enter the code in the browser privately before turning on screen sharing. Close the launcher window after pairing if desired. Use the exact displayed origin, http://127.0.0.1:8000. Ports 8000, 8001 and 8002 must be free of unrelated services. Docker Desktop must support Linux containers under your signed-in Windows account.

### Windows PowerShell commands

Run these individually as needed.

```powershell
Set-Location D:\opspilot-ai
.\start.bat
```

The launcher starts Docker Desktop if necessary, brings up the three isolated services using the cached image, checks diagnostic health and authenticated recovery discovery, starts one FastAPI process and verifies its health and production React index. It opens the browser automatically. On the first start a fresh target volume contains the seeded database failure. On later starts the target retains its state. A second launch reuses the backend and issues a replacement code.

```powershell
# Check Compose, target counts, gateways and dashboard while running
.\.venv\Scripts\python.exe classroom.py status
Invoke-RestMethod http://127.0.0.1:8000/health
# Reopen in the default browser; replace an expired pairing code privately
Start-Process 'http://127.0.0.1:8000'
.\.venv\Scripts\python.exe classroom.py pair
# Stop while retaining incidents, reports, target state and receipts
.\stop.bat
# For a new seeded fault: confirm RESET, then start again
.\reset-demo.bat
.\start.bat
```

You can leave the incident tab open when running `stop.bat`. The backend closes its timeline streams and lets accepted work finish. If the launcher reports that the backend is still draining, leave the containers running and retry `stop.bat`. Startup identifies the classroom listeners on ports 8000–8002. If another application owns a required port, the error gives its number.

The three counters mean **active fault, applied effects, target receipts**. Expect **(1, 0, 0)** before approval and **(0, 1, 1)** after verified recovery. Reset stops the backend and removes the named classroom project's target volume after confirmation. The next startup lets the target initialize a new fixture. It retains the separate control database and saved report snapshots. Pending or uncertain recoveries block reset; restart and inspect the incident before proceeding.

Startup uses the existing virtual environment, frontend/dist, and local image opspilot-classroom:demo. It requests neither image pulls nor builds. If that image has been removed, prepare it before class with `docker build -t opspilot-classroom:demo .`. A cold build may need internet access. The presenter does not need Node, Ollama or a model provider running during the demo. Private settings, signing key, control database and backend log live in the user-access-controlled classroom subdirectory of %LOCALAPPDATA%\OpsPilot AI. Keep that directory private.

## 30-second opening

“When checkout fails, an operator needs to know what broke, what evidence supports that conclusion, and whether a repair actually worked. OpsPilot AI takes one synthetic incident through that process. Watch how the investigator goes from a failed health check to a specific event, how the operator approves one proposed change, and how a fresh observation verifies recovery. Today I am using the deterministic investigator so we can repeat the entire workflow locally.”

## Five-minute sequence

| Time | On screen | What to explain |
| --- | --- | --- |
| 0:00–0:35 | Open the paired workspace. | One isolated order service has a seeded database fault. The control plane is recording this incident locally. |
| 0:35–1:05 | Create incident. Use title “Checkout failure in class” and symptom “Order submissions time out during confirmation.” | The incident records the report. Creating it grants no repair authority. |
| 1:05–2:00 | Keep **Deterministic** selected. Click **Start investigation**, expand the evidence and follow citations [1] and [2]. | The MCP health read found an unhealthy service. That triggered a bounded recent-events read. The database-unreachable event supports the synthetic diagnosis. |
| 2:00–3:05 | Click **Inspect recovery proposal**, then **Review approval**. Show target, revision, argument binding and digest. | The read-only investigator cannot repair anything. The decision belongs to the paired operator. |
| 3:05–4:05 | Click **Confirm approval** once. Observe the applied receipt and healthy verification. | Approval releases the controlled executor automatically. The target records effect and receipt together; fresh health evidence supports the resolved recovery. |
| 4:05–5:00 | Show **Execution timeline**, **Save report**, reload, then **Open version 1** for this incident. | The timeline orders durable events; the versioned report preserves what the operator knew. The tracked incident can remain open even when its recovery is resolved. |

## Architecture in one minute

React and TypeScript render the operator interface; Vite produces static files served by FastAPI on the same origin. FastAPI handles pairing, sessions, CSRF checks and incident APIs. LangGraph runs the bounded investigation loop; LangChain wraps the decision policy as a runnable. In deterministic mode a Python policy chooses the next read. The MCP Python SDK connects the investigator to a read-only diagnostic gateway, and a separate recovery gateway accepts authorized operations. Ed25519 binds authorization to the approved repair. SQLite stores control records and reports; the target has a separate SQLite transaction for effect and receipt. Docker Compose isolates the synthetic services. SSE delivers timeline updates. Pytest, frontend tests and Playwright exercise different parts of that path.

## Ten likely questions

1. **What problem does it solve?** It joins investigation, evidence, operator approval, repair and verification in one auditable incident record.
2. **Where is the agentic behavior?** The graph observes the service, chooses its next allowed read from evidence, and stops within its budget. Today's policy is deterministic.
3. **Did you use a real LLM?** Yes, locally through Ollama during evaluation. Qwen3 matched 39/44 planned sequences, including one interrupted attempt in the denominator. Llama 3.2 matched 28/44. Neither passed the full gate. Hosted spending was INR 0.
4. **Why did correct diagnoses still fail acceptance?** All 87 completed investigations produced the expected conclusion, but extra diagnostic reads violated the planned sequences. Llama chose STOP in zero of 16 required cases.
5. **Why use MCP?** It provides discoverable, typed tool contracts. The client validates the catalog, arguments and responses before using an observation.
6. **What supports the diagnosis?** A fresh unhealthy probe and a corroborating synthetic database-unreachable event, linked by evidence identifiers. Insufficient or contradictory evidence remains unresolved.
7. **Who can authorize a repair?** The authenticated operator approves one exact proposal revision. The signed authorization is checked by the recovery boundary.
8. **What if the repair response is lost?** The executor uses a stable execution ID and reconciles the target-side receipt. Repeating the same authorized execution cannot apply a second effect on this target.
9. **How do you know the repair worked?** The target receipt records an applied effect. A separate fresh diagnostic request with a correlated challenge verifies health.
10. **What are the limitations?** This is a single-worker, local demonstration with one synthetic service and one allowlisted repair. A compromised trusted target is outside the trust model. A classroom success does not establish production security or general incident-diagnosis accuracy.

## Backup

If Docker or a port fails, open these locally saved screenshots and narrate the same evidence-to-approval-to-verification sequence. Identify them as the December 8 rehearsal. The verified M5 dashboard baseline is commit cc3bb6f2aa62e992fda1110b15826255fa145e7b. It is a software-regression fallback for a separate checkout; it also needs working Docker for a live repair. The current checkout passed rehearsal, so leave it in place for class.

- [Operator approval and evidence](dashboard/classroom-approval.png)
- [Reopened report from the live rehearsal](dashboard/classroom-report.png)
- [Workspace overview](dashboard/overview.png)
- [Full model comparison and raw measurements](M6A_FINAL_COMPARISON.md)
