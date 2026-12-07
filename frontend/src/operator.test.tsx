import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { act, cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { App, Login } from "./App";
import { Evidence, IncidentDetail } from "./IncidentDetail";
import { RecoveryCard } from "./RecoveryCard";
import { api, Entry, incident, proposal, Proposal, run, session, stamp } from "./api";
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
  expires_at: Date.now() / 1000 + 120,
  state: "awaiting_approval",
  reason: "",
  decision: null,
  execution_id: null,
  receipt: null,
  verification: [],
};
const item: Entry = {
  id: `${id}.2`,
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
  it("shows local decision attribution and measured tokens separately from evidence", () => {
    const investigation = run.parse({
      run_id: id,
      status: "completed",
      evidence: [],
      conclusion: null,
      decision_metadata: {
        mode: "llm",
        provider: "ollama",
        model: "demo-model",
        digest: "a".repeat(64),
        adapter_version: "local-decision-v1",
        decisions: [
          {
            ordinal: 1,
            disposition: "accepted",
            action: "stop",
            failure: null,
            latency_ms: 45,
            prompt_tokens: 92,
            generated_tokens: 12,
            load_ns: null,
            generation_ns: null,
          },
        ],
      },
    });
    render(<Evidence item={investigation} />);
    fireEvent.click(screen.getByText(/Local inference — no API charge/));
    expect(screen.getByText(/demo-model/)).toBeTruthy();
    expect(
      screen.getByText(/stop · accepted · 45 ms · input tokens 92 · generated tokens 12/),
    ).toBeTruthy();
    expect(screen.queryByText(/observed/)).toBeNull();
  });
  it.each([409, 410, 422])(
    "replaces an invalid cursor on %s and accepts the next event",
    async (status) => {
      const controller = new AbortController();
      const reload = vi.fn(async () => id + ".1");
      const frame = new Response("id: " + item.id + "\ndata: " + JSON.stringify(item) + "\n\n", {
        headers: { "Content-Type": "text/event-stream" },
      });
      const fetcher = vi.fn().mockResolvedValueOnce(json({}, status)).mockResolvedValueOnce(frame);
      vi.stubGlobal("fetch", fetcher);
      const received = vi.fn(() => controller.abort());
      await follow(id, id + ".99", controller.signal, received, vi.fn(), reload);
      expect(reload).toHaveBeenCalledTimes(1);
      expect(fetcher.mock.calls[1][1].headers["Last-Event-ID"]).toBe(id + ".1");
      expect(received).toHaveBeenCalledWith(item);
    },
  );
  it("bounds failed resets and surfaces permanent stale state", async () => {
    vi.useFakeTimers();
    vi.stubGlobal(
      "fetch",
      vi.fn(async () => json({}, 410)),
    );
    const reload = vi.fn(async () => {
      throw Error("Snapshot unavailable");
    });
    const status = vi.fn();
    const task = follow(id, id + ".1", new AbortController().signal, vi.fn(), status, reload);
    await vi.runAllTimersAsync();
    await task;
    expect(reload).toHaveBeenCalledTimes(3);
    expect(status).toHaveBeenLastCalledWith("Timeline reset failed · reopen incident");
  });
  it.each([
    "unknown kind",
    "missing ID",
    "duplicate data",
    "oversized complete",
    "oversized partial",
  ])("rejects %s without accepting a frame", async (fault) => {
    const data =
      "data: " + JSON.stringify(fault === "unknown kind" ? { ...item, kind: "unreviewed" } : item);
    const frames: Record<string, string> = {
      "unknown kind": "id: " + item.id + "\n" + data + "\n\n",
      "missing ID": data + "\n\n",
      "duplicate data": "id: " + item.id + "\n" + data + "\n" + data + "\n\n",
      "oversized complete": ":" + "é".repeat(16500) + "\n\n",
      "oversized partial": ":" + "x".repeat(32800),
    };
    const accept = vi.fn();
    await expect(
      readFrames(
        new Response(frames[fault], { headers: { "Content-Type": "text/event-stream" } }),
        accept,
        new AbortController().signal,
      ),
    ).rejects.toThrow();
    expect(accept).not.toHaveBeenCalled();
  });
  it("rejects unsupported persisted states and verification outcomes", () => {
    expect(proposal.safeParse({ ...base, state: "repaired" }).success).toBe(false);
    expect(
      proposal.safeParse({
        ...base,
        verification: [{ invocation: id, observed: null, outcome: "ok" }],
      }).success,
    ).toBe(false);
    expect(
      run.safeParse({ run_id: id, status: "done", evidence: [], conclusion: null }).success,
    ).toBe(false);
  });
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
    await follow(id, id + ".1", controller.signal, accepted, state, vi.fn());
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
  it.each(["card", "approval", "denial"])(
    "expires an open %s without submitting a decision",
    (mode) => {
      vi.useFakeTimers();
      const request = vi.fn();
      vi.stubGlobal("fetch", request);
      render(
        <RecoveryCard
          item={{ ...base, expires_at: Date.now() / 1000 + 2 }}
          csrf="csrf"
          refresh={vi.fn()}
        />,
      );
      if (mode !== "card") fireEvent.click(screen.getByRole("button", { name: "Review " + mode }));
      act(() => vi.advanceTimersByTime(2001));
      expect(screen.getByRole("status").textContent).toContain("Decision window expired");
      expect(screen.queryByRole("button", { name: /Confirm/ })).toBeNull();
      for (const name of ["Review approval", "Review denial"])
        expect((screen.getByRole("button", { name }) as HTMLButtonElement).disabled).toBe(true);
      expect(request).not.toHaveBeenCalled();
    },
  );
  it("disables decisions while resetting and discards a snapshot returned after navigation", async () => {
    let finish!: (r: Response) => void,
      snapshots = 0;
    const events: string[] = [];
    vi.stubGlobal(
      "fetch",
      vi.fn(async (url: string) => {
        const owner = url.includes(id) ? id : fault;
        if (url.endsWith("/timeline/snapshot")) {
          if (owner === id && ++snapshots === 2)
            return new Promise<Response>((r) => {
              finish = r;
            });
          return json({ items: [], high_water: owner + ".0" });
        }
        if (url.endsWith("/events")) {
          events.push(owner);
          if (owner === id) return json({}, 409);
          return new Promise<Response>(() => {});
        }
        if (url.endsWith(owner))
          return json({
            incident_id: owner,
            title: owner,
            symptom: "slow",
            service_id: "order-service",
            status: "open",
            created_at: "t",
            updated_at: "t",
          });
        return json({
          items: url.endsWith("/recoveries") && owner === id ? [base] : [],
          next_cursor: null,
        });
      }),
    );
    const view = render(<IncidentDetail key={id} id={id} csrf="csrf" />);
    await waitFor(() => expect(finish).toBeTypeOf("function"), { timeout: 3000 });
    expect(
      (screen.getByRole("button", { name: "Review approval" }) as HTMLButtonElement).disabled,
    ).toBe(true);
    view.rerender(<IncidentDetail key={fault} id={fault} csrf="csrf" />);
    await screen.findByRole("heading", { name: fault });
    await act(async () => finish(json({ items: [item], high_water: item.id })));
    expect(events.filter((owner) => owner === id)).toHaveLength(1);
    expect(screen.queryByText("evidence saved")).toBeNull();
    expect(screen.queryByRole("button", { name: "Review approval" })).toBeNull();
  });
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
          return Promise.resolve(
            json({ operator: "student", csrf: "csrf", expires_at: Date.now() / 1000 + 900 }),
          );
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
  it.each(["available", "digest_mismatch"])(
    "requires explicit local selection and checks %s",
    async (status) => {
      const bodies: unknown[] = [];
      const fetcher = vi.fn(async (url: string, options?: RequestInit) => {
        if (url.endsWith("/local-model")) return json({ model: "fixture", status });
        if (url.endsWith("/investigations")) {
          bodies.push(JSON.parse(String(options?.body)));
          return json({ run_id: id, status: "completed", evidence: [], conclusion: null });
        }
        if (url.endsWith("/timeline/snapshot")) return json({ items: [], high_water: id + ".0" });
        if (url.endsWith("/events")) return new Promise<Response>(() => {});
        if (url.endsWith(id))
          return json({
            incident_id: id,
            title: "Synthetic order",
            symptom: "slow",
            service_id: "order-service",
            status: "open",
            created_at: "t",
            updated_at: "t",
          });
        return json({ items: [], next_cursor: null });
      });
      vi.stubGlobal("fetch", fetcher);
      render(<IncidentDetail id={id} csrf="test" />);
      const menu = (await screen.findByLabelText("Investigation mode")) as HTMLSelectElement;
      expect(menu.value).toBe("deterministic");
      expect(fetcher.mock.calls.some(([url]) => url.endsWith("/local-model"))).toBe(false);
      fireEvent.change(menu, { target: { value: "llm" } });
      await screen.findByText("Local model · " + status.replaceAll("_", " "));
      const button = screen.getByRole("button", {
        name: "Start investigation",
      }) as HTMLButtonElement;
      expect(button.disabled).toBe(status !== "available");
      fireEvent.click(button);
      if (status === "available") {
        await waitFor(() => expect(bodies).toEqual([{ decision_mode: "llm" }]));
        expect(menu.value).toBe("deterministic");
      } else expect(bodies).toHaveLength(0);
    },
  );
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
    const confirm = () =>
      screen.getByRole("button", { name: "Confirm approval" }) as HTMLButtonElement;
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
  ] as const)("distinguishes %s", (state, label) => {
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
