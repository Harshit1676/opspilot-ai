# OpsPilot AI

OpsPilot AI is a planned college demo of a software incident investigation. A student reports a failing demo service, follows the investigator's evidence, and decides whether to authorize a specific repair. A fresh health check determines the outcome.

**Milestone 0 corrections are ready for review.** The planned first slice is a loopback API with public health and bearer-protected incident creation and retrieval for `order-service`. It stores incidents in SQLite. Implementation awaits milestone approval. [M1 API contract and acceptance tests](docs/PRD.md#m1-incident-api-contract)

## Read in order

1. [Product requirements](docs/PRD.md) define the demo and its acceptance scenarios.
2. [Architecture](docs/ARCHITECTURE.md) follows an incident across the trust boundaries.
3. [Decision record](docs/DECISIONS.md) explains the choices and open questions.
4. [Roadmap](docs/ROADMAP.md) divides implementation into independently reviewable slices.

Use the [learning syllabus](docs/LEARNING_NOTES.md) and [interview questions](docs/INTERVIEW_QUESTIONS.md) to prepare a walkthrough. The [development log](docs/DEVELOPMENT_LOG.md) records completed work. Contributors should read the [development rules](AGENTS.md) and [license notice](LICENSE).
