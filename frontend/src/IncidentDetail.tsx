import { useCallback, useEffect, useRef, useState } from "react";
import { z } from "zod";
import {
  api,
  Entry,
  incident,
  Incident,
  legacy,
  mutation,
  page,
  proposal,
  report,
  reportIndex,
  run,
  stamp,
  timeline,
} from "./api";
import { advance, follow, sequence } from "./stream";
import { RecoveryCard } from "./RecoveryCard";

function usePages<T>(path: string, schema: z.ZodType<T>) {
  const [items, setItems] = useState<T[]>([]),
    [cursor, setCursor] = useState<string | null>(null),
    [error, setError] = useState("");
  const [pending, setPending] = useState(true);
  const generation = useRef(0);
  const read = useCallback(
    async (next: string | null = null, signal?: AbortSignal) => {
      const sequence = ++generation.current;
      setPending(true);
      try {
        const result = await api(
          path + (next ? "?cursor=" + encodeURIComponent(next) : ""),
          page(schema),
          { signal, headers: next ? {} : { "X-OpsPilot-Passive": "1" } },
        );
        if (signal?.aborted || sequence !== generation.current) return false;
        setItems((old) => (next ? [...old, ...result.items] : result.items));
        setCursor(result.next_cursor);
        setError("");
        return true;
      } catch (e) {
        if (!signal?.aborted && sequence === generation.current) setError((e as Error).message);
        return false;
      } finally {
        if (!signal?.aborted && sequence === generation.current) setPending(false);
      }
    },
    [path, schema],
  );
  useEffect(() => {
    const controller = new AbortController();
    void read(null, controller.signal);
    return () => {
      controller.abort();
      generation.current++;
    };
  }, [read]);
  return {
    items,
    pending,
    read,
    more: cursor ? (
      <button className="secondary" onClick={() => void read(cursor)}>
        Load more
      </button>
    ) : null,
    error,
  };
}
export function Evidence({ item }: { item: z.infer<typeof run> }) {
  return (
    <article className="record">
      <div className="line">
        <h4>
          Investigation <code>{item.run_id.slice(0, 8)}</code>
        </h4>
        <span className={"badge " + (item.conclusion?.outcome ?? "")}>
          {item.conclusion?.outcome ?? item.status}
        </span>
      </div>
      <p>
        {stamp(item.started_at)} · {item.status}
      </p>
      {item.conclusion && (
        <>
          <strong>{item.conclusion.reason.replaceAll("_", " ")}</strong>
          <p>
            Cited evidence{" "}
            {item.conclusion.evidence_ids.map((id, i) => (
              <a key={id} href={"#e-" + id}>
                [{i + 1}]{" "}
              </a>
            ))}
          </p>
          {item.conclusion.event_ids.length > 0 && (
            <p>Source events · {item.conclusion.event_ids.join(", ")}</p>
          )}
        </>
      )}
      {item.decision_metadata ? (
        <details>
          <summary>
            {item.decision_metadata.mode === "llm"
              ? "Local inference — no API charge"
              : "Deterministic policy"}{" "}
            · decisions
          </summary>
          {item.decision_metadata.model && (
            <p>
              {item.decision_metadata.model} · pinned digest{" "}
              <code>{item.decision_metadata.digest}</code>
            </p>
          )}
          <ol>
            {item.decision_metadata.decisions.map((d) => (
              <li key={d.ordinal}>
                {d.action ?? "Decision"} · {d.disposition}
                {d.failure && " · " + d.failure}
                {d.latency_ms != null && " · " + d.latency_ms + " ms"}
                {d.prompt_tokens != null && " · input tokens " + d.prompt_tokens}
                {d.generated_tokens != null && " · generated tokens " + d.generated_tokens}
                {d.load_ns != null && " · load " + Math.round(d.load_ns / 1e6) + " ms"}
                {d.generation_ns != null &&
                  " · generation " + Math.round(d.generation_ns / 1e6) + " ms"}
              </li>
            ))}
          </ol>
        </details>
      ) : (
        <p>Legacy investigation · decision metadata unavailable</p>
      )}
      {item.evidence.map((ev) => (
        <details key={ev.evidence_id} id={"e-" + ev.evidence_id}>
          <summary>
            {ev.tool} · {ev.result.outcome}
          </summary>
          <p>
            <code>{ev.evidence_id}</code> · {stamp(ev.recorded_at)}
          </p>
          <pre>{JSON.stringify(ev.result, null, 2)}</pre>
        </details>
      ))}
    </article>
  );
}

export function IncidentDetail({ id, csrf }: { id: string; csrf: string }) {
  const path = "/incidents/" + id;
  const [mode, setMode] = useState<"deterministic" | "llm">("deterministic");
  const [availability, setAvailability] = useState("checking");
  useEffect(() => {
    if (mode !== "llm") return;
    const controller = new AbortController();
    api("/local-model", z.object({ status: z.string(), model: z.string() }), {
      signal: controller.signal,
    })
      .then((value) => {
        if (!controller.signal.aborted) setAvailability(value.status);
      })
      .catch(() => {
        if (!controller.signal.aborted) setAvailability("unavailable");
      });
    return () => controller.abort();
  }, [mode]);
  const [item, setItem] = useState<Incident | null>(null),
    [entries, setEntries] = useState<Entry[]>([]),
    [link, setLink] = useState("Connecting");
  const [error, setError] = useState(""),
    [busy, setBusy] = useState(false);
  const [saved, setSaved] = useState<z.infer<typeof report> | null>(null),
    requestId = useRef<string | null>(null);
  const investigations = usePages(path + "/investigation-history", run),
    recovery = usePages(path + "/recoveries", proposal);
  const earlier = usePages(path + "/earlier-observations", legacy),
    versions = usePages(path + "/reports", reportIndex);
  const refreshRuns = investigations.read,
    refreshRecovery = recovery.read;
  const update = () => {
    void refreshRuns();
    void refreshRecovery();
    void versions.read();
    void earlier.read();
  };
  useEffect(() => {
    const controller = new AbortController(),
      signal = controller.signal;
    async function connect() {
      const info = await api(path, incident, { signal });
      if (signal.aborted) return;
      setItem(info);
      async function refreshHistories() {
        const refreshed = await Promise.all([
          refreshRuns(null, signal),
          refreshRecovery(null, signal),
        ]);
        signal.throwIfAborted();
        if (!refreshed.every(Boolean)) throw Error("Incident histories could not be refreshed.");
      }
      async function loadSnapshot() {
        const result = await api(path + "/timeline/snapshot", timeline, {
          signal,
          headers: { "X-OpsPilot-Passive": "1" },
        });
        sequence(result.high_water, id);
        let previous: string | undefined;
        for (const item of result.items) {
          if (sequence(item.id, id) === 0n || (previous && !advance(previous, item, id)))
            throw Error("Invalid timeline snapshot order.");
          previous = item.id;
        }
        if ((previous ?? id + ".0") !== result.high_water) throw Error("Invalid snapshot cutoff.");
        signal.throwIfAborted();
        await refreshHistories();
        signal.throwIfAborted();
        setEntries(result.items);
        return result.high_water;
      }
      const cursor = await loadSnapshot();
      if (signal.aborted) return;
      let refreshScheduled = false;
      await follow(
        id,
        cursor,
        signal,
        (e) => {
          setEntries((old) => [...old.slice(-199), e]);
          if (!refreshScheduled) {
            refreshScheduled = true;
            queueMicrotask(() => {
              refreshScheduled = false;
              if (!signal.aborted) {
                void refreshRuns(null, signal);
                void refreshRecovery(null, signal);
              }
            });
          }
        },
        setLink,
        loadSnapshot,
        refreshHistories,
      );
    }
    void connect().catch((e) => {
      if (!signal.aborted) setError(e.message);
    });
    return () => controller.abort();
  }, [id, path, refreshRuns, refreshRecovery]);
  async function act(fn: () => Promise<unknown>, ambiguous = false) {
    setBusy(true);
    setError("");
    try {
      await fn();
    } catch (e) {
      setError(
        (e as Error).message +
          (ambiguous ? " Check investigation history before submitting again." : ""),
      );
    } finally {
      setBusy(false);
      update();
    }
  }
  const histories = [investigations, recovery, versions, earlier];
  const problem = error || histories.find((h) => h.error)?.error;
  return (
    <>
      <header className="pagehead">
        <div className="eyebrow">Incident workspace</div>
        <h1>{item?.title ?? "Loading incident…"}</h1>
        <p>
          {item?.service_id} · <code>{id}</code>
        </p>
      </header>
      {problem && <p role="alert">{problem}</p>}
      {item && (
        <section className="panel">
          <div className="line">
            <h2>Incident details</h2>
            <span className="badge">{item.status}</span>
          </div>
          <p>{item.symptom}</p>
          <p>Opened {stamp(item.created_at)}</p>
          <label>
            Investigation mode{" "}
            <select
              value={mode}
              disabled={busy}
              onChange={(e) => {
                setAvailability("checking");
                setMode(e.target.value === "llm" ? "llm" : "deterministic");
              }}
            >
              <option value="deterministic">Deterministic</option>
              <option value="llm">Local model — Qwen3 4B</option>
            </select>
          </label>
          {mode === "llm" && <p role="status">Local model · {availability.replaceAll("_", " ")}</p>}
          <button
            disabled={busy || (mode === "llm" && availability !== "available")}
            onClick={() => {
              setMode("deterministic");
              void act(
                () =>
                  api(
                    path + "/investigations",
                    run,
                    mutation(csrf, mode === "llm" ? { decision_mode: mode } : {}),
                  ),
                true,
              );
            }}
          >
            {busy ? "Working…" : "Start investigation"}
          </button>
        </section>
      )}
      <div className="columns">
        <section className="panel">
          <div className="line">
            <h2>Execution timeline</h2>
            <span role="status" className="badge">
              {link}
            </span>
          </div>
          <p className="muted">Latest 200 committed events</p>
          {!entries.length && <p>No timeline events recorded.</p>}
          <ol className="timeline">
            {entries
              .slice()
              .reverse()
              .map((e) => (
                <li key={e.id}>
                  <strong>{e.kind.replaceAll("_", " ")}</strong>
                  <small>
                    {stamp(e.at)} · #{e.id.split(".")[1]}
                  </small>
                </li>
              ))}
          </ol>
        </section>
        <section className="panel">
          <h2>Investigation evidence</h2>
          {!investigations.items.length && <p>No investigations recorded.</p>}
          {investigations.items
            .filter((r) => r.started_at != null)
            .map((r) => (
              <div key={r.run_id}>
                <Evidence item={r} />
                {r.conclusion?.reason === "synthetic_database_unreachable" && (
                  <button
                    disabled={busy}
                    onClick={() =>
                      act(() =>
                        api(path + "/recoveries", proposal, mutation(csrf, { run_id: r.run_id })),
                      )
                    }
                  >
                    Inspect recovery proposal
                  </button>
                )}
              </div>
            ))}
          {investigations.more}
        </section>
      </div>
      <section className="panel">
        <h2>Recovery decisions</h2>
        {!recovery.items.some((p) => !p.earlier_record) && (
          <p>No timeline-era proposals recorded.</p>
        )}
        {recovery.items
          .filter((p) => !p.earlier_record)
          .map((p) => (
            <RecoveryCard
              key={p.proposal_id}
              item={p}
              csrf={csrf}
              refresh={update}
              stale={link !== "Live" || recovery.pending || Boolean(recovery.error)}
            />
          ))}
        {recovery.more}
      </section>
      <section className="panel">
        <h2>Earlier records</h2>
        {!earlier.items.length &&
          !investigations.items.some((r) => r.started_at == null) &&
          !recovery.items.some((p) => p.earlier_record) && (
            <p>No earlier investigations, recoveries or observations.</p>
          )}
        {recovery.items
          .filter((p) => p.earlier_record)
          .map((p) => (
            <RecoveryCard
              key={p.proposal_id}
              item={p}
              csrf={csrf}
              refresh={update}
              stale={link !== "Live" || recovery.pending || Boolean(recovery.error)}
            />
          ))}
        {investigations.items
          .filter((r) => r.started_at == null)
          .map((r) => (
            <Evidence key={r.run_id} item={r} />
          ))}
        {earlier.items.map((r) => (
          <p key={r.observation_id}>
            {r.health_status ?? r.outcome} · {stamp(r.observed_at)}
          </p>
        ))}
        {earlier.more}
      </section>
      <section className="panel">
        <div className="line">
          <h2>Incident reports</h2>
          <button
            disabled={busy}
            onClick={() =>
              act(async () => {
                requestId.current ??= crypto.randomUUID();
                setSaved(
                  await api(
                    path + "/reports",
                    report,
                    mutation(csrf, { request_id: requestId.current }),
                  ),
                );
                requestId.current = null;
              })
            }
          >
            Save report
          </button>
        </div>
        {!versions.items.length && <p>No saved versions.</p>}
        {versions.items.map((v) => (
          <button
            className="secondary"
            key={v.version}
            onClick={() =>
              act(async () => setSaved(await api(path + "/reports/" + v.version, report)))
            }
          >
            Open version {v.version}
          </button>
        ))}
        {versions.more}
        {saved && (
          <article>
            <h3>Report version {saved.version}</h3>
            <p>
              {stamp(saved.created)} · Cutoff {saved.cutoff}
            </p>
            <p>{saved.legacy_coverage}</p>
            <p>
              Snapshot format {saved.snapshot_format} · Saved by {saved.saved_by ?? "Unavailable"}
            </p>
            {saved.snapshot_format === 1 ? (
              <p>{saved.missing_history}</p>
            ) : (
              <details>
                <summary>Saved timeline ({saved.timeline.length} events)</summary>
                <ol>
                  {saved.timeline.map((e) => (
                    <li key={e.id}>
                      <code>{e.id}</code> · {e.kind.replaceAll("_", " ")} · {stamp(e.at)}
                    </li>
                  ))}
                </ol>
              </details>
            )}
            <h4>{saved.incident.title}</h4>
            <p>{saved.incident.symptom}</p>
            {saved.investigations.map((r) => (
              <p key={r.run_id}>
                <strong>{r.conclusion?.outcome ?? r.status}</strong> ·{" "}
                {r.conclusion?.reason.replaceAll("_", " ")} · {r.evidence.length} evidence records
                {r.decision_metadata?.mode === "llm" &&
                  " · Local inference — no API charge · " + r.decision_metadata.model}
                {r.decision_metadata?.mode === "deterministic" && " · Deterministic policy"}
              </p>
            ))}
            {saved.recoveries.map((r) => (
              <p key={r.proposal_id}>
                Recovery revision {r.revision} ·{" "}
                {r.decision
                  ? r.decision.decision +
                    " by " +
                    r.decision.operator_id +
                    " at " +
                    stamp(r.decision.decided)
                  : "Decision unavailable"}{" "}
                · {r.state}
                {r.receipt && " · Target receipt: " + r.receipt.outcome} ·{" "}
                {r.reason.replaceAll("_", " ")}
                {r.state === "uncertain" && " · Execution outcome uncertain"}
                {r.receipt?.outcome === "applied" &&
                  (r.state === "resolved" ? " · Verified healthy" : " · Recovery not verified")}
              </p>
            ))}
            <details>
              <summary>Inspect saved evidence and decision records</summary>
              <pre>{JSON.stringify(saved, null, 2)}</pre>
            </details>
          </article>
        )}
      </section>
    </>
  );
}
