# Product requirements

A student operator should be able to demonstrate why a service failed, what evidence supports the diagnosis, who authorized a repair, and whether it worked. The reviewer should be able to reconstruct that story from a saved incident.

## Functional requirements and acceptance scenarios

| ID | Capability | Review gate using synthetic data |
| --- | --- | --- |
| F1 | Create and track incidents | Submit a title, symptom and configured service ID. Retrieve the same ID and status after restart. Reject unknown services. |
| F2 | LLM-driven investigation | Given a symptom, the investigator requests an observation and uses its result when choosing the next step. Record the requested tool and reason. |
| F3 | Dynamic diagnostic selection | Give the investigator health and recent-event tools. Two scripted scenarios exercise different valid choices. Reject invented tool names and invalid arguments. |
| F4 | Custom MCP servers | Discover the diagnostic tools from a configured server using the MCP Python SDK. Validate structured responses. An unavailable server produces a visible failure event. |
| F5 | Evidence-based root cause analysis | For a seeded demo fault, cite evidence IDs that support the diagnosis. With conflicting or missing evidence, record uncertainty and request review. |
| F6 | Human approval | Display target, proposed action, arguments, expected effect and evidence. Exercise approve, deny and expired decisions. Only a current approval can authorize execution. |
| F7 | Restricted recovery | Clear one seeded fault on one allowlisted isolated service. Reject changed arguments, cross-service requests and replayed approvals. |
| F8 | Recovery verification | Perform a fresh read-only probe after the action. A successful action receipt followed by a failing probe leaves the incident unresolved. |
| F9 | Incident reports | Reopen a report showing timeline, cited observations, diagnosis or uncertainty, approval decision, attempted action and verification outcome where applicable. |
| F10 | Live execution dashboard | During a run, show ordered progress without a manual refresh. After disconnect, resume from the last event ID and display each event once. |
| F11 | Automated evaluation and testing | Run deterministic scenarios for supported diagnosis, insufficient evidence, denied repair and failed verification. Report observed results and fixture versions. |

## Non-functional requirements

- **Safety and privacy.** Test malformed input, instruction-like log lines and unknown targets. The policy boundary must reject unauthorized calls. Check that seeded credential markers never appear in stored evidence, prompts or browser events.
- **Bounded execution.** Configure maximum steps, tool duration, result size and elapsed investigation time. Force each limit in tests and verify a recorded stop reason.
- **Durability and auditability.** Persist transitions and ordered events together. Restart at approval and after dispatch. Demonstrate a recoverable timeline and at most one application of the approved effect.
- **Reproducibility.** Run core tests offline with a scripted model and synthetic service fixtures. Record model and fixture configuration for optional live demonstrations.
- **Usability.** A reviewer can trace each factual diagnosis claim to a specific observation and distinguish service failure, tool failure and inconclusive verification in the interface.

## Limitations and exclusions

The initial deployment serves one local operator and one active investigation. A simulated health check establishes recovery only for its defined condition. LLM quality depends on evidence and the selected model. Use synthetic operational data throughout.

Production infrastructure, arbitrary commands or file reads, autonomous approval, internet target discovery, multi-tenant identity, enterprise incident integrations and multi-agent coordination are outside the demo scope.
