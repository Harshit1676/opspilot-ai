# Interview practice

Use a concrete incident from the demo when answering. Each advanced question asks for a failure case or trade-off.

| Topic | Foundational | Applied | Advanced |
| --- | --- | --- | --- |
| Agentic AI | What choice does the investigator make? | When should it ask for more evidence? | How would you detect a loop that makes distinct but irrelevant calls? |
| Tool calling | What is a tool schema? | Where do invalid arguments get rejected? | Why can a schema-valid call still violate authorization? |
| MCP | What do client and server each own? | How does a service expose a health observation? | What should happen if a discovered schema changes mid-run? |
| LangGraph | What is a graph node? | What state survives an approval pause? | What happens if a resumed node already caused a side effect? |
| FastAPI and data | What makes an incident ID useful? | How should the API respond to a stale proposal revision? | How do you keep a state transition and its audit event consistent? |
| Security and Docker | Why isolate the demo target? | Which container needs write credentials? | Why would mounting the Docker socket undermine the recovery boundary? |
| Observability | What is an evidence ID? | How does the dashboard resume after disconnect? | How can a report distinguish failed remediation from a failed verification probe? |
| Testing | Why use a scripted model? | Which test demonstrates that denial prevents execution? | How would you assess live diagnosis quality without rewarding guesses? |
| System design | Why start with SQLite? | Why use SSE for progress? | Which assumptions change first when two operators investigate the same service? |

## M3 review prompts

- Why do the healthy and ambiguous fixtures consume different numbers of tool calls?
- What distinguishes a completed unresolved investigation from a failed or interrupted one?
- Which database commits can an operator rely on if the process dies during the second MCP call?
- Why cite both evidence UUIDs and synthetic event IDs? What prevents a previous run's successful probe from supporting the current diagnosis?
- How do adapter choice validation, MCP catalog validation and local payload validation protect different boundaries?

## M4 review prompts

- **Foundational.** Which persisted fact authorizes the repair? Which fact proves it was applied? Which additional observation supports resolved?
- **Applied.** If revision 2 changes only the fault instance UUID, where will a decision for revision 1 fail? How would a direct caller fare with only diagnostic access?
- **Applied.** Walk through a target blocked on SQLite's write lock until the grant expires. Explain why checking only at HTTP ingress would be insufficient.
- **Advanced.** Compare two crashes immediately after dispatch reservation and immediately after target commit. Which records survive, which calls are permitted on restart, and when is uncertainty unavoidable?
- **Advanced.** What can a pinned public key verify? What does it leave dependent on clock integrity, single-worker ownership and retention of the target volume?

## M2 review prompts

- **Foundational:** Which component owns the service URL, and what does the investigator learn during discovery?
- **Applied:** If the service exceeds the two-second deadline, what gets persisted, which timestamp is used, and what conclusion can the operator draw?
- **Applied:** Trace a wrong argument schema from tools/list to the saved outcome. How many service GETs should appear?
- **Advanced:** Explain why reopening version 1 is safe, and what a crash between the diagnostic GET and SQLite commit would leave behind.

## M1 review prompts

- Why must an over-limit title fail even if trimming would make it fit? Trace the order of field checks in IncidentCreate.
- Why does a malformed POST without credentials receive 401? Identify where Origin is checked and what a valid token with a disallowed Origin receives.
- What does the connection context manager do on an exception, and which context actually closes the connection?
- How does the restart test establish persistence, and what additional failure would a second independent process reveal?

## M5 browser systems

| Difficulty | Topic | Question |
| --- | --- | --- |
| Foundation | React state | Which state survives a reload, and how does the UI recover the session and CSRF token? |
| Foundation | Browser security | Which requests carry the HttpOnly cookie? What do SameSite, exact Origin and the CSRF header each check? |
| Intermediate | SQLite | How could an authorization check before a transaction accept a revoked session? Demonstrate both writer orders. |
| Intermediate | Streaming | How does the snapshot high-water value close the gap between reading history and opening SSE? What does BigInt protect? |
| Intermediate | UI correctness | What happens if an old incident fetch resolves after navigation or a revision changes during confirmation? |
| Advanced | Reports and recovery | How can a report honestly contain an applied receipt and unresolved recovery? Which database row authorizes the claim that the repair took effect? |
| Advanced | Testing | How would you prove an evidence event arrived before POST completion and that reconnect did not duplicate it in the DOM? |

## M6A decision adapter

| Difficulty | Topic | Question |
| --- | --- | --- |
| Foundation | Quantization | What does Q4_K_M change, and why can a 2.5 GB download require more than 2.5 GB of runtime RAM? |
| Foundation | Measurement | Which counters distinguish loading the weights from generating tokens? How would you report a missing counter and zero API charge? |
| Intermediate | Data minimization | Which fields reach the model when the operator supplies an instruction in the symptom? Where are raw input and model prose excluded? |
| Intermediate | Structured output | Give an example of a schema-valid decision that the graph must reject. Which database rows distinguish a choice from an observation? |
| Advanced | Cancellation | What happens if the API dies after the daemon accepts a request? Explain the slot, startup reconciliation, and evidence required before another generation. |
| Advanced | Portability | Which contract would a hosted adapter have to satisfy? Which additional privacy and spending decisions would hosting introduce? |
