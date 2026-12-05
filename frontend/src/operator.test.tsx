import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { act, cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { App, Login } from "./App";
import { Evidence } from "./IncidentDetail";
import { RecoveryCard } from "./RecoveryCard";
import { api, Entry, incident, Proposal, session, stamp } from "./api";
import { advance, follow, readFrames, sequence } from "./stream";

const id = crypto.randomUUID(),
  fault = crypto.randomUUID(),
  eid = crypto.randomUUID();
const base: Proposal = {
  incident_id: id,
  proposal_id: crypto.randomUUID(),
  revision: 1,
  digest: "a".repeat(64),
  action: "clear_seeded_database_fault",
  service_id: "order-service",
  arguments: { fault_instance_id: fault },
  expected_effect: "Clear the seeded fault",
  expires_at: 1800000000,
  state: "awaiting_approval",
  reason: "",
  decision: null,
  execution_id: null,
  receipt: null,
  verification: [],
};
const item: Entry = {
  id: id + ".2",
  at: 1800000000,
  resource: eid,
  kind: "evidence_saved",
  recovery_event: null,
};
const json = (o: unknown, status = 200) =>
  new Response(JSON.stringify(o), { status, headers: { "Content-Type": "application/json" } });
beforeEach(() => {
  vi.stubGlobal("scrollTo", vi.fn());
  history.replaceState(null, "", "/");
});
afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
  vi.useRealTimers();
});
describe("API and stream contracts", () => {
  it("rejects a malformed typed resource", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn(async () => json({ status: "open" })),
    );
    await expect(api("/incidents/" + id, incident)).rejects.toThrow();
  });
  it("normalizes seconds and ISO UTC while preserving unavailable timestamps", () => {
    expect(stamp(0)).toBe(stamp("1970-01-01T01:00:00+01:00"));
    expect(stamp(null)).toBe("Time unavailable");
  });
  it("retains sequence precision and rejects duplicate, gap and foreign events", () => {
    expect(sequence(id + ".9007199254740993", id)).toBe(9007199254740993n);
    expect(advance(id + ".2", item, id)).toBe(false);
    expect(advance(id + ".1", item, id)).toBe(true);
    expect(() => advance(id + ".0", item, id)).toThrow(/gap/);
    expect(() => sequence(id + ".1", eid)).toThrow();
  });
  it("rejects mismatched frame and payload IDs", async () => {
    const response = new Response("id: " + id + ".3\ndata: " + JSON.stringify(item) + "\n\n", {
      headers: { "Content-Type": "text/event-stream" },
    });
    await expect(readFrames(response, () => {}, new AbortController().signal)).rejects.toThrow(
      /identity/,
    );
  });
  it("reconnects using the last confirmed ID and stops on cancellation", async () => {
    const controller = new AbortController(),
      cursors: string[] = [];
    vi.stubGlobal(
      "fetch",
      vi.fn(async (_url: string, options: RequestInit) => {
        cursors.push((options.headers as Record<string, string>)["Last-Event-ID"]);
        if (cursors.length === 2) controller.abort();
        return new Response("id: " + item.id + "\ndata: " + JSON.stringify(item) + "\n\n", {
          headers: { "Content-Type": "text/event-stream" },
        });
      }),
    );
    const accepted = vi.fn(),
      state = vi.fn();
    await follow(id, id + ".1", controller.signal, accepted, state);
    expect(cursors).toEqual([id + ".1", id + ".2"]);
    expect(accepted).toHaveBeenCalledTimes(1);
    expect(state).toHaveBeenCalledWith("Disconnected · reconnecting");
  });
  it("signals session expiration without retrying the request", async () => {
    const expired = vi.fn();
    window.addEventListener("operator-expired", expired, { once: true });
    const request = vi.fn(async () => json({ error: { message: "Expired" } }, 401));
    vi.stubGlobal("fetch", request);
    await expect(api("/session", session)).rejects.toThrow("Expired");
    expect(request).toHaveBeenCalledTimes(1);
    expect(expired).toHaveBeenCalled();
  });
});
describe("operator controls", () => {
  it("shows pairing validation and server failure without retaining the code", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn(async () => json({ error: { message: "Invalid pairing code" } }, 401)),
    );
    render(<Login success={vi.fn()} />);
    const field = screen.getByLabelText("Pairing code") as HTMLInputElement;
    expect(field.validity.valueMissing).toBe(true);
    fireEvent.change(field, { target: { value: "short" } });
    fireEvent.click(screen.getByText("Open workspace"));
    expect(await screen.findByRole("alert")).toHaveProperty("textContent", "Invalid pairing code");
    expect(field.value).toBe("");
  });
  it("shows pending load and rejects stale results after moving between incidents", async () => {
    const pending = new Map<string, (r: Response) => void>();
    vi.stubGlobal(
      "fetch",
      vi.fn((url: string) => {
        if (url.endsWith("/session"))
          return Promise.resolve(json({ operator: "student", csrf: "csrf" }));
        return new Promise<Response>((resolve) => pending.set(url, resolve));
      }),
    );
    render(<App />);
    expect(screen.getByRole("status").textContent).toContain("Loading");
    await screen.findByText("Incident overview");
    const navigate = (i: string) =>
      act(() => {
        history.pushState(null, "", "/incidents/" + i);
        window.dispatchEvent(new PopStateEvent("popstate"));
      });
    navigate(id);
    await waitFor(() => expect(pending.has("/api/v1/incidents/" + id)).toBe(true));
    navigate(fault);
    await waitFor(() => expect(pending.has("/api/v1/incidents/" + fault)).toBe(true));
    const data = {
      incident_id: id,
      title: "Previous incident",
      symptom: "slow",
      service_id: "order-service",
      status: "open",
      created_at: "t",
      updated_at: "t",
    };
    await act(async () => {
      pending.get("/api/v1/incidents/" + id)!(json(data));
      pending.get("/api/v1/incidents/" + fault)!(
        json({ ...data, incident_id: fault, title: "Current incident" }),
      );
    });
    expect(screen.queryByText("Previous incident")).toBeNull();
    expect(screen.getByText("Current incident")).toBeTruthy();
  });
  it("links a supported conclusion to its evidence", () => {
    render(
      <Evidence
        item={{
          run_id: id,
          status: "completed",
          evidence: [
            {
              evidence_id: eid,
              tool: "get_service_health",
              recorded_at: "t",
              result: { outcome: "observed" },
            },
          ],
          conclusion: {
            outcome: "supported",
            reason: "synthetic_database_unreachable",
            evidence_ids: [eid],
            event_ids: [],
          },
        }}
      />,
    );
    const link = screen.getByRole("link");
    expect(link.getAttribute("href")).toBe("#e-" + eid);
    expect(document.getElementById("e-" + eid)).toBeTruthy();
  });
  it("requires a fresh confirmation when a revision changes", () => {
    const { rerender } = render(<RecoveryCard item={base} csrf="csrf" refresh={vi.fn()} />);
    fireEvent.click(screen.getByText("Review approval"));
    expect(screen.getByText(base.digest, { selector: "dd" })).toBeTruthy();
    expect(screen.getByText(fault)).toBeTruthy();
    rerender(
      <RecoveryCard
        item={{ ...base, revision: 2, digest: "b".repeat(64) }}
        csrf="csrf"
        refresh={vi.fn()}
      />,
    );
    expect(screen.queryByRole("button", { name: "Confirm approval" })).toBeNull();
  });
  it("pauses confirmation during refresh and retains the reviewed matching revision", () => {
    const refresh = vi.fn();
    const view = render(<RecoveryCard item={base} csrf="csrf" refresh={refresh} />);
    fireEvent.click(screen.getByRole("button", { name: "Review approval" }));
    view.rerender(<RecoveryCard stale item={base} csrf="csrf" refresh={refresh} />);
    const confirm = () => screen.getByRole("button", { name: "Confirm approval" }) as HTMLButtonElement;
    expect(confirm().disabled).toBe(true);
    view.rerender(<RecoveryCard item={{ ...base }} csrf="csrf" refresh={refresh} />);
    expect(confirm().disabled).toBe(false);
  });
  it("sends denial only after explicit confirmation with its digest", async () => {
    const request = vi.fn(async (_url: string, _opts: RequestInit) => json(base));
    vi.stubGlobal("fetch", request);
    render(<RecoveryCard item={base} csrf="csrf" refresh={vi.fn()} />);
    fireEvent.click(screen.getByText("Review denial"));
    expect(request).not.toHaveBeenCalled();
    fireEvent.click(screen.getByRole("button", { name: "Confirm denial" }));
    await screen.findByText("Decision recorded.");
    expect(JSON.parse(String(request.mock.calls[0][1].body))).toEqual({
      revision: 1,
      digest: base.digest,
      decision: "deny",
    });
  });
  it.each([
    ["uncertain", "Execution uncertain"],
    ["unresolved", "Repair applied · verification unsuccessful"],
  ])("distinguishes %s", (state, label) => {
    render(
      <RecoveryCard
        item={{
          ...base,
          state,
          receipt: state === "uncertain" ? null : { outcome: "applied", committed_at: 0 },
        }}
        csrf="csrf"
        refresh={vi.fn()}
      />,
    );
    expect(screen.getByText(label)).toBeTruthy();
  });
});
