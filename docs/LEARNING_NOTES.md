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

## Reflection after each milestone

Record the scenario, the design choice you can now explain, one unexpected observation, the check that supports it and one remaining question. Distinguish measured results from proposed targets.
