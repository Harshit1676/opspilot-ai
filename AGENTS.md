# Contributor instructions

- Work on one approved milestone at a time. Read its roadmap gate and acceptance criteria before editing. Stop for student review before starting the next milestone.
- Keep changes small enough to explain in a review. Avoid unrelated refactoring, new dependencies without a use case, and speculative abstractions.
- Type Python function parameters and return values. Use TypeScript types at interface boundaries. Document public contracts, state transitions and non-obvious failure behavior.
- Add automated tests for new functionality, including relevant rejection and failure paths. Run applicable checks and record actual outcomes. Never fabricate metrics or test results. Identify skipped checks and why.
- Keep secrets out of code, prompts, fixtures, logs and commits. Use runtime configuration for credentials.
- Keep diagnostic tools read-only and scoped to demo services. Never expose a shell, arbitrary file path, host mount or Docker socket to the agent.
- Require explicit human approval before destructive actions. Each runtime recovery requires approval bound to the exact allowlisted action, parameters, incident and isolated target.
- Update the development log and affected documentation after every milestone. Explain each important architectural decision, the alternative considered, its rationale and its cost in terms the student can defend.
- Preserve third-party licenses, notices and attribution. Record the origin and terms when introducing third-party material.
- Use LF line endings. Keep Git changes local unless the user explicitly authorizes external GitHub changes, including creating repositories, pushing branches, opening pull requests or enabling workflows.
