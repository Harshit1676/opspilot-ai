import { z } from "zod";

export const session = z.object({ operator: z.string(), csrf: z.string(), expires_at: z.number() });
const recoveryState = z.enum([
  "awaiting_approval",
  "ready",
  "dispatch_reserved",
  "verifying",
  "resolved",
  "unresolved",
  "uncertain",
  "failed",
]);
const probeFailures = [
  "mcp_unavailable",
  "tool_failure",
  "timeout",
  "invalid_response",
  "unknown_service",
  "invalid_request",
  "unexpected_failure",
] as const;
const diagnosticOutcome = z.enum(["observed", ...probeFailures]);
const verificationOutcome = z.enum([
  "healthy",
  "unhealthy",
  "invalid_probe",
  "replayed_probe",
  ...probeFailures,
]);
// Mirrors the domain triggers, RecoveryStore transitions and executor reservations/probe results.
const eventKind = z.union([
  z.enum([
    "incident_created",
    "investigation_started",
    "investigation_completed",
    "investigation_failed",
    "investigation_interrupted",
    "evidence_saved",
    "decision_approve",
    "decision_deny",
    "receipt_saved",
    "recovery_revision_created",
    "recovery_ready",
    "recovery_dispatch_reserved",
    "recovery_dispatch",
    "recovery_lookup",
    "recovery_probe",
    "recovery_verifying",
    "recovery_resolved",
    "recovery_unresolved",
    "recovery_uncertain",
    "recovery_failed",
  ]),
  z.templateLiteral(["recovery_probe_", verificationOutcome]),
]);
export const incident = z.object({
  incident_id: z.uuid(),
  title: z.string(),
  symptom: z.string(),
  service_id: z.string(),
  status: z.literal("open"),
  created_at: z.string(),
  updated_at: z.string(),
});
export const summary = z.object({
  incidents: z.int(),
  runs: z.int(),
  recoveries: z.int(),
  incident_reports: z.int(),
  recoveries_by_state: z.record(recoveryState, z.int().nonnegative()),
});
export const page = <T extends z.ZodType>(item: T) =>
  z.object({ items: z.array(item), next_cursor: z.string().nullable() });
export const entry = z.object({
  id: z.templateLiteral([z.uuid(), ".", z.string().regex(/^[1-9][0-9]{0,18}$/)]),
  resource: z.uuid(),
  kind: eventKind,
  at: z.number(),
  recovery_event: z.string().nullable(),
});
export const timeline = z.object({ items: z.array(entry), high_water: z.string() });
const evidence = z.object({
  evidence_id: z.uuid(),
  tool: z.string(),
  recorded_at: z.string(),
  result: z.object({ outcome: diagnosticOutcome }).passthrough(),
});
export const run = z.object({
  decision_metadata: z
    .object({
      mode: z.enum(["llm", "deterministic"]),
      provider: z.string().nullable(),
      model: z.string().nullable(),
      digest: z.string().nullable(),
      adapter_version: z.string(),
      decisions: z.array(
        z.object({
          ordinal: z.int(),
          disposition: z.enum(["pending", "accepted", "rejected", "interrupted"]),
          action: z.enum(["stop", "get_recent_events", "get_service_health"]).nullable(),
          failure: z.string().nullable(),
          latency_ms: z.int().nullable(),
          prompt_tokens: z.int().nullable(),
          generated_tokens: z.int().nullable(),
          load_ns: z.int().nullable(),
          generation_ns: z.int().nullable(),
        }),
      ),
    })
    .nullish(),
  run_id: z.uuid(),
  status: z.enum(["running", "completed", "failed", "interrupted"]),
  started_at: z.number().nullable().optional(),
  evidence: z.array(evidence),
  conclusion: z
    .object({
      outcome: z.enum(["supported", "unresolved"]),
      reason: z.string(),
      evidence_ids: z.array(z.uuid()),
      event_ids: z.array(z.string()),
    })
    .nullable(),
});
const revision = z.object({
  incident_id: z.uuid(),
  proposal_id: z.uuid(),
  revision: z.int(),
  digest: z.string().regex(/^[0-9a-f]{64}$/),
  action: z.string(),
  service_id: z.string(),
  arguments: z.object({ fault_instance_id: z.uuid() }),
  expected_effect: z.string(),
  expires_at: z.number(),
});
export const proposal = revision.extend({
  state: recoveryState,
  reason: z.string(),
  earlier_record: z.boolean().optional(),
  revisions: z.array(revision).optional(),
  decision: z
    .object({ decision: z.enum(["approve", "deny"]), operator_id: z.string(), decided: z.number() })
    .nullable(),
  execution_id: z.uuid().nullable(),
  receipt: z
    .object({ outcome: z.enum(["applied", "precondition_rejected"]), committed_at: z.number() })
    .nullable(),
  verification: z.array(
    z.object({
      invocation: z.uuid(),
      outcome: verificationOutcome,
      observed: z.number().nullable(),
    }),
  ),
});
export const reportIndex = z.object({ version: z.int(), created: z.number() });
export const legacy = z.object({
  observation_id: z.uuid(),
  observed_at: z.string(),
  outcome: diagnosticOutcome,
  health_status: z.enum(["healthy", "unhealthy"]).nullable(),
});
const reportBody = reportIndex.extend({
  incident,
  cutoff: z.string(),
  legacy_coverage: z.string(),
  investigations: z.array(run),
  recoveries: z.array(proposal),
  earlier_observations: z.array(legacy),
});
export const report = z.discriminatedUnion("snapshot_format", [
  reportBody.extend({
    snapshot_format: z.literal(2),
    saved_by: z.string().min(1),
    timeline: z.array(entry),
  }),
  reportBody.extend({
    snapshot_format: z.literal(1),
    saved_by: z.null(),
    timeline: z.null(),
    missing_history: z.string(),
  }),
]);
export type Incident = z.infer<typeof incident>;
export type Proposal = z.infer<typeof proposal>;
export type Entry = z.infer<typeof entry>;
export type Session = z.infer<typeof session>;

export class HttpError extends Error {
  constructor(
    readonly status: number,
    message: string,
  ) {
    super(message);
  }
}
export async function check(response: Response): Promise<Response> {
  if (response.ok) {
    const expires = Number(response.headers.get("X-OpsPilot-Session-Expires"));
    if (expires > 0 && Number.isFinite(expires)) {
      window.dispatchEvent(new CustomEvent("operator-deadline", { detail: expires }));
    }
    return response;
  }
  if (response.status === 401) window.dispatchEvent(new Event("operator-expired"));
  const body = await response.json().catch(() => null);
  throw new HttpError(response.status, body?.error?.message ?? "Request failed.");
}
export async function api<T>(
  path: string,
  schema: z.ZodType<T>,
  options: RequestInit = {},
): Promise<T> {
  const response = await fetch("/api/v1" + path, {
    credentials: "same-origin",
    cache: "no-store",
    ...options,
  });
  options.signal?.throwIfAborted();
  await check(response);
  return schema.parse(await response.json());
}
export function mutation(csrf: string, body: unknown): RequestInit {
  return {
    method: "POST",
    headers: { "Content-Type": "application/json", "X-CSRF-Token": csrf },
    body: JSON.stringify(body),
  };
}
export function stamp(value: string | number | null | undefined): string {
  if (value == null) return "Time unavailable";
  const date = new Date(typeof value === "number" ? value * 1000 : value);
  return Number.isNaN(date.valueOf())
    ? "Time unavailable"
    : date
        .toISOString()
        .replace("T", " ")
        .replace(/\.\d+Z$/, " UTC");
}
