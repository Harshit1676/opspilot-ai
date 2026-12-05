import { z } from "zod";

export const session = z.object({ operator: z.string(), csrf: z.string() });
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
});
export const page = <T extends z.ZodType>(item: T) =>
  z.object({ items: z.array(item), next_cursor: z.string().nullable() });
export const entry = z.object({
  id: z.string(),
  resource: z.uuid(),
  kind: z.string(),
  at: z.number(),
  recovery_event: z.string().nullable(),
});
export const timeline = z.object({ items: z.array(entry), high_water: z.string() });
const evidence = z.object({
  evidence_id: z.uuid(),
  tool: z.string(),
  recorded_at: z.string(),
  result: z.object({ outcome: z.string() }).passthrough(),
});
export const run = z.object({
  run_id: z.uuid(),
  status: z.string(),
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
  state: z.string(),
  reason: z.string(),
  earlier_record: z.boolean().optional(),
  revisions: z.array(revision).optional(),
  decision: z
    .object({ decision: z.string(), operator_id: z.string(), decided: z.number() })
    .nullable(),
  execution_id: z.uuid().nullable(),
  receipt: z.object({ outcome: z.string(), committed_at: z.number() }).nullable(),
  verification: z.array(
    z.object({ invocation: z.uuid(), outcome: z.string(), observed: z.number().nullable() }),
  ),
});
export const reportIndex = z.object({ version: z.int(), created: z.number() });
export const legacy = z.object({
  observation_id: z.uuid(),
  observed_at: z.string(),
  outcome: z.string(),
  health_status: z.string().nullable(),
});
export const report = reportIndex.extend({
  incident,
  cutoff: z.string(),
  legacy_coverage: z.string(),
  investigations: z.array(run),
  recoveries: z.array(proposal),
  earlier_observations: z.array(legacy),
});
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
  if (response.ok) return response;
  if (response.status === 401) window.dispatchEvent(new Event("operator-expired"));
  const body = await response.json().catch(() => null);
  throw new HttpError(response.status, body?.error?.message ?? "Request failed.");
}
export async function api<T>(
  path: string,
  schema: z.ZodType<T>,
  options: RequestInit = {},
): Promise<T> {
  const response = await check(
    await fetch("/api/v1" + path, { credentials: "same-origin", cache: "no-store", ...options }),
  );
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
