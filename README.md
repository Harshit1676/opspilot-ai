# OpsPilot AI

OpsPilot AI is a planned college demo of a software incident investigation. A student reports a failing demo service, follows the investigator's evidence, and decides whether to authorize a specific repair. A fresh health check determines the outcome.

**Milestone 1 implements incident tracking for `order-service`.** A local operator can create an incident, restart the server, and retrieve the same record. See the [API contract](docs/PRD.md#m1-incident-api-contract) and [code walkthrough](docs/LEARNING_NOTES.md#m1-code-walkthrough).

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

## Verification

The [backend CI workflow](.github/workflows/ci.yml) checks pull requests targeting `main` and pushes to `main` on Python 3.11.9. It caches pip downloads, installs the pinned requirements, runs `pip check` and executes the offline tests with temporary SQLite databases.

Malformed JSON syntax and invalid JSON byte encoding on incident creation return 422 with `validation_error`. Other HTTP 400 failures retain their status and use the sanitized `http_error` envelope.

## Read in order

1. [Product requirements](docs/PRD.md) define the demo and its acceptance scenarios.
2. [Architecture](docs/ARCHITECTURE.md) follows an incident across the trust boundaries.
3. [Decision record](docs/DECISIONS.md) explains the choices and open questions.
4. [Roadmap](docs/ROADMAP.md) divides implementation into independently reviewable slices.

Use the [learning syllabus](docs/LEARNING_NOTES.md) and [interview questions](docs/INTERVIEW_QUESTIONS.md) to prepare a walkthrough. The [development log](docs/DEVELOPMENT_LOG.md) records completed work. Contributors should read the [development rules](AGENTS.md) and [license notice](LICENSE).
