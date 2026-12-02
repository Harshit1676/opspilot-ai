# Proposed architecture

The first slice stores an incident. The first agent slice adds one Python investigator and one read-only health tool. Add recent events only when the demo needs to distinguish an unhealthy service from the cause of that condition. Recovery enters in a separate milestone.

## M1 local API boundary

FastAPI serves a public liveness response and two protected incident endpoints backed by a local SQLite file. Bind to loopback (for example, 127.0.0.1) by default. Load the local operator bearer token from private runtime configuration. Never hardcode, log or commit it. Fail closed for incident access if configuration is missing. The public health response exposes only liveness.

Use an explicit Authorization header for both creation and retrieval. M1 uses no cookies and enables no cross-origin browser access. Allow local clients that omit Origin. If Origin is present on an authenticated incident request, reject it with 403 unless it matches the configured local API origin. Never enable permissive CORS. Creating a record leaves it open and grants no permission to investigate or repair. Docker and an LLM are unnecessary for this slice. The [M1 API contract and tests](PRD.md#m1-incident-api-contract) define the observable behavior.

## Investigation and dashboard milestones

```mermaid
flowchart LR
    UI[React and TypeScript] <-->|HTTP and event stream| API[FastAPI]
    API -->|start or resume| G[LangGraph investigator]
    API --> DB[(SQLite)]
    G --> DB
    G <-->|LangChain structured calls| M[LLM or scripted model]
    G --> P[Diagnostic policy and MCP client]
    P --> D[Diagnostic MCP server]
    D -->|read only| S[Isolated demo service]
    G --> E[Trusted recovery executor]
    E -->|authorized MCP call| R[Recovery MCP server]
    R -->|fixed repair endpoint| S
```

## Components and boundaries

| Component | Responsibility and interface |
| --- | --- |
| Browser and FastAPI | Display incidents and evidence, submit operator decisions and deliver committed events over server-sent events (SSE). Before M5 dashboard integration, review browser session authentication, origin checks and CSRF protection for mutations. |
| Python worker | Run one LangGraph thread per incident run. Use LangChain for typed model calls. Validate each proposed tool against a local registry and argument schema. The model may propose a repair but cannot invoke it. |
| Diagnostic MCP server | Use the MCP Python SDK over an internal Compose network. Resolve a service enum to fixed internal endpoints. Return bounded, redacted health or recent-event observations. Treat response text as untrusted data. |
| Recovery executor and MCP server | The executor reads the durable approver identity, decision timestamp and exact approved revision. Only its service credential can reach the recovery tool. Bind authorization to revision, incident, target, action, canonical arguments and execution ID. M4 will review whether an expiring signed grant adds protection at this boundary. |
| Compose demo service | Expose synthetic signals and a scoped endpoint to clear its seeded fault. Restrict the repair endpoint to the recovery service. Persist execution IDs and outcomes transactionally with the effect. |
| SQLite | Keep incidents, runs, evidence, proposals, decisions, action receipts and events in local storage. The browser and tool containers cannot open the database. |

Use separate diagnostic and recovery service credentials and restrict container network membership. Run tool containers as unprivileged users with read-only root filesystems, no host bind mounts, shell tool, privileged mode or Docker socket. Use named volumes only for required state. Model credentials stay with the worker. Only redacted synthetic input may reach an optional external model.

## State and delivery

The graph state carries the run ID, current node, remaining budget, evidence IDs and proposal revision. Store graph checkpoints under the run's thread ID for pause and resume. Control-plane SQLite owns authorization and dispatch history. The target service's durable receipt establishes whether it applied the effect. Reconcile that receipt into the incident history before advancing after a lost response. A single worker claims a run at a time. Use short transactions and version checks to reject stale concurrent updates.

An incident moves from open to investigating, then to awaiting approval when evidence supports a repair. Approval permits executing and then verifying. Only a passing fresh probe permits resolved. Denial, expiry, exhausted budget, ambiguous evidence or failed verification ends the run as unresolved with a reason. A new investigation gets a new run ID. Each domain transition appends an event in the same transaction. SSE replays events after the browser's last ID. Reports read these records and cite immutable observation IDs.

```mermaid
sequenceDiagram
    actor O as Operator
    participant A as FastAPI
    participant G as Investigator
    participant D as Diagnostic MCP
    participant E as Executor
    participant R as Recovery MCP
    O->>A: Create incident
    O->>A: Request investigation in a later milestone
    A->>G: Start run
    G->>D: Request validated observation
    D-->>G: Evidence and timestamp
    G->>A: Publish proposal through stored event
    A-->>O: Show evidence and exact repair
    alt Operator approves current proposal
        O->>A: Approve revision
        A->>G: Resume checkpoint
        G->>E: Request approved execution
        E->>R: Dispatch exact approved operation
        R-->>E: Return action receipt
        E-->>G: Record result
        G->>D: Request fresh health probe
        D-->>G: Verification evidence
        G-->>A: Record resolved or unresolved
    else Denied or expired
        A->>G: Close proposal
        G-->>A: Record unresolved
    end
    A-->>O: Timeline and report
```

## Failure handling and verification

- Time out model and diagnostic calls. Permit bounded retries for transient read failures within the total budget. Record unavailable evidence separately from an unhealthy response. Reject malformed model output before dispatch.
- Persist a pending execution with a unique proposal key before dispatch. Consume approval and reserve that execution in one transaction. Duplicate submissions return the existing status. A changed proposal requires fresh approval.
- If the worker loses the response, query the demo service receipt by execution ID. If the result remains unknown, stop for operator review. A graph replay cannot mint a second grant for a new execution from the same decision.
- Persist a fresh observation after repair. Treat timeout, missing evidence and persistent failure as unresolved. Surface the reason in the report.
- Use Pytest for policy, transition, MCP contract and restart tests. Add a Compose integration scenario before the repair demo. Proposed GitHub Actions checks run offline fixtures on authorized repository events once external GitHub work is approved.

The interrupt mechanism supports persisted pauses. Keep side effects in a separate execution node because a resumed node may run again. [LangGraph interrupts](https://docs.langchain.com/oss/python/langgraph/interrupts) · [MCP Python SDK](https://github.com/modelcontextprotocol/python-sdk)
