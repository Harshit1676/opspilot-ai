import { FormEvent, useEffect, useState } from "react";
import { z } from "zod";
import {
  api,
  check,
  HttpError,
  incident,
  Incident,
  mutation,
  page,
  Session,
  session,
  stamp,
  summary,
} from "./api";
import { IncidentDetail } from "./IncidentDetail";

function Brand() {
  return (
    <div className="brand">
      <span className="mark" aria-hidden="true">
        ⌁
      </span>
      OpsPilot <small>AI</small>
    </div>
  );
}

export function Login({ success }: { success: (value: Session) => void }) {
  const [code, setCode] = useState(""),
    [error, setError] = useState(""),
    [busy, setBusy] = useState(false);
  async function submit(e: FormEvent) {
    e.preventDefault();
    setBusy(true);
    setError("");
    try {
      success(
        await api("/session", session, {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ code }),
        }),
      );
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setCode("");
      setBusy(false);
    }
  }
  return (
    <main className="login">
      <Brand />
      <form className="panel" onSubmit={submit}>
        <div className="eyebrow">Operator access</div>
        <h1>Pair your browser</h1>
        <p>Generate a five-minute code in the operator terminal.</p>
        <code>python -m backend.browser</code>
        <label>
          Pairing code
          <input
            autoComplete="off"
            type="password"
            required
            maxLength={128}
            value={code}
            onChange={(e) => setCode(e.target.value)}
          />
        </label>
        {error && <p role="alert">{error}</p>}
        <button disabled={busy}>{busy ? "Pairing…" : "Open workspace"}</button>
      </form>
    </main>
  );
}

function Overview({ open, csrf }: { open: (id: string) => void; csrf: string }) {
  const [counts, setCounts] = useState<z.infer<typeof summary> | null>(null),
    [rows, setRows] = useState<Incident[]>([]);
  const [cursor, setCursor] = useState<string | null>(null),
    [error, setError] = useState(""),
    [creating, setCreating] = useState(false),
    [busy, setBusy] = useState(false);
  useEffect(() => {
    const controller = new AbortController(),
      signal = controller.signal;
    Promise.all([
      api("/dashboard", summary, { signal }),
      api("/incidents", page(incident), { signal }),
    ])
      .then(([c, p]) => {
        if (!signal.aborted) {
          setCounts(c);
          setRows(p.items);
          setCursor(p.next_cursor);
        }
      })
      .catch((e) => {
        if (!signal.aborted) setError(e.message);
      });
    return () => controller.abort();
  }, []);
  async function create(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    const form = new FormData(e.currentTarget);
    if (!String(form.get("title")).trim() || !String(form.get("symptom")).trim()) {
      setError("Enter a title and symptom.");
      return;
    }
    setBusy(true);
    setError("");
    try {
      const data = await api(
        "/incidents",
        incident,
        mutation(csrf, {
          title: form.get("title"),
          symptom: form.get("symptom"),
          service_id: "order-service",
        }),
      );
      open(data.incident_id);
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setBusy(false);
    }
  }
  return (
    <>
      <header className="pagehead line">
        <div>
          <div className="eyebrow">Operations console</div>
          <h1>Incident overview</h1>
        </div>
        <button onClick={() => setCreating((v) => !v)}>
          {creating ? "Close form" : "+ Create incident"}
        </button>
      </header>
      {error && <p role="alert">{error}</p>}
      {creating && (
        <form className="panel" onSubmit={create}>
          <h2>Create incident</h2>
          <label>
            Title
            <input name="title" maxLength={120} required />
          </label>
          <label>
            Symptom
            <textarea name="symptom" maxLength={2000} required />
          </label>
          <p>Target · order-service</p>
          <button disabled={busy}>Create and inspect</button>
        </form>
      )}
      <div className="metrics">
        {(["incidents", "runs", "recoveries", "incident_reports"] as const).map((k, i) => (
          <div key={k}>
            <span>{["Incidents", "Investigations", "Recoveries", "Saved reports"][i]}</span>
            <strong>{counts?.[k] ?? "—"}</strong>
          </div>
        ))}
      </div>
      <section className="panel">
        <h2>Incident queue</h2>
        {counts && (
          <p>
            Recoveries by persisted state ·{" "}
            {Object.entries(counts.recoveries_by_state)
              .map(([state, count]) => state.replaceAll("_", " ") + " " + count)
              .join(" · ")}
          </p>
        )}
        {!counts && !error && <p role="status">Loading workspace…</p>}
        {counts && !rows.length && (
          <p>No incidents yet. Create an incident to investigate a symptom.</p>
        )}
        {rows.length > 0 && (
          <div className="tablewrap">
            <table>
              <thead>
                <tr>
                  <th>Incident</th>
                  <th>Service</th>
                  <th>Status</th>
                  <th>Created (UTC)</th>
                </tr>
              </thead>
              <tbody>
                {rows.map((r) => (
                  <tr key={r.incident_id}>
                    <td>
                      <a
                        href={"/incidents/" + r.incident_id}
                        onClick={(e) => {
                          e.preventDefault();
                          open(r.incident_id);
                        }}
                      >
                        {r.title}
                      </a>
                    </td>
                    <td>{r.service_id}</td>
                    <td>
                      <span className="badge">{r.status}</span>
                    </td>
                    <td>{stamp(r.created_at)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
        {cursor && (
          <button
            disabled={busy}
            className="secondary"
            onClick={async () => {
              setBusy(true);
              try {
                const p = await api(
                  "/incidents?cursor=" + encodeURIComponent(cursor),
                  page(incident),
                );
                setRows((v) => [...v, ...p.items]);
                setCursor(p.next_cursor);
              } catch (e) {
                setError((e as Error).message);
              } finally {
                setBusy(false);
              }
            }}
          >
            Load more incidents
          </button>
        )}
      </section>
    </>
  );
}
export function App() {
  const [operator, setOperator] = useState<Session | null>(null),
    [loading, setLoading] = useState(true),
    [error, setError] = useState("");
  const [route, setRoute] = useState(location.pathname);
  useEffect(() => {
    if (!operator) return;
    const timer = window.setTimeout(
      () => setOperator(null),
      Math.max(0, operator.expires_at * 1000 - Date.now()),
    );
    return () => window.clearTimeout(timer);
  }, [operator]);
  useEffect(() => {
    const controller = new AbortController();
    const expired = () => {
        setOperator(null);
      },
      pop = () => setRoute(location.pathname);
    window.addEventListener("operator-expired", expired);
    const deadline = (event: Event) => {
      const expires = (event as CustomEvent<number>).detail;
      setOperator((old) =>
        old && expires > old.expires_at ? { ...old, expires_at: expires } : old,
      );
    };
    window.addEventListener("operator-deadline", deadline);
    window.addEventListener("popstate", pop);
    api("/session", session, { signal: controller.signal })
      .then(setOperator)
      .catch((e) => {
        if (!controller.signal.aborted && !(e instanceof HttpError && e.status === 401))
          setError(e.message);
      })
      .finally(() => {
        if (!controller.signal.aborted) setLoading(false);
      });
    return () => {
      controller.abort();
      window.removeEventListener("operator-expired", expired);
      window.removeEventListener("operator-deadline", deadline);
      window.removeEventListener("popstate", pop);
    };
  }, []);
  function navigate(path: string) {
    history.pushState(null, "", path);
    setRoute(path);
    window.scrollTo(0, 0);
  }
  if (loading)
    return (
      <main className="login" role="status">
        Loading operator session…
      </main>
    );
  if (!operator)
    return (
      <>
        {error && <p role="alert">{error}</p>}
        <Login
          success={(s) => {
            setError("");
            setOperator(s);
          }}
        />
      </>
    );
  const id = route.match(/^\/incidents\/([\da-f-]+)$/i)?.[1];
  return (
    <div className="shell">
      <aside>
        <Brand />
        <nav aria-label="Workspace">
          <a
            href="/"
            onClick={(e) => {
              e.preventDefault();
              navigate("/");
            }}
          >
            ▦ &nbsp; Overview
          </a>
          {id && <span>↳ &nbsp; Incident workspace</span>}
        </nav>
        <div className="identity">
          <span className="eyebrow">Signed in</span>
          <strong>{operator.operator}</strong>
          <small>Session expires {stamp(operator.expires_at)}</small>
          <button
            className="secondary"
            onClick={async () => {
              try {
                await check(
                  await fetch("/api/v1/session", {
                    method: "DELETE",
                    headers: { "X-CSRF-Token": operator.csrf },
                  }),
                );
                setOperator(null);
              } catch (e) {
                setError((e as Error).message);
              }
            }}
          >
            Sign out
          </button>
        </div>
      </aside>
      <main className="workspace">
        {error && <p role="alert">{error}</p>}
        {id ? (
          <IncidentDetail key={id} id={id} csrf={operator.csrf} />
        ) : (
          <Overview open={(id) => navigate("/incidents/" + id)} csrf={operator.csrf} />
        )}
      </main>
    </div>
  );
}
