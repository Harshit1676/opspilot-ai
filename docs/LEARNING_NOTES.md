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

## Reflection after each milestone

Record the scenario, the design choice you can now explain, one unexpected observation, the check that supports it and one remaining question. Distinguish measured results from proposed targets.
