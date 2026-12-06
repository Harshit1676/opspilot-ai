import { useEffect, useState } from "react";
import { mutation, api, proposal, Proposal, stamp } from "./api";

export function RecoveryCard({
  item,
  csrf,
  refresh,
  stale = false,
}: {
  item: Proposal;
  csrf: string;
  refresh: () => void;
  stale?: boolean;
}) {
  const [frozen, setFrozen] = useState<{ item: Proposal; decision: "approve" | "deny" } | null>(
    null,
  );
  const [message, setMessage] = useState(""),
    [busy, setBusy] = useState(false);
  const [expiredRevision, setExpiredRevision] = useState<string | null>(null);
  const expired =
    item.state === "awaiting_approval" &&
    (expiredRevision === item.digest || Date.now() >= item.expires_at * 1000);
  useEffect(() => {
    if (item.state !== "awaiting_approval") return;
    const timer = window.setTimeout(
      () => {
        setExpiredRevision(item.digest);
        setFrozen(null);
      },
      Math.max(0, item.expires_at * 1000 - Date.now()),
    );
    return () => window.clearTimeout(timer);
  }, [item.digest, item.expires_at, item.state]);
  useEffect(() => {
    setFrozen(null);
  }, [item.digest, item.revision, item.state]);
  const current =
    frozen?.item.digest === item.digest &&
    frozen?.item.revision === item.revision &&
    item.state === "awaiting_approval" &&
    !expired;
  async function decide() {
    if (!frozen || !current || busy || stale || Date.now() >= frozen.item.expires_at * 1000) return;
    const locked = frozen.item;
    setBusy(true);
    setFrozen(null);
    try {
      await api(
        "/incidents/" + locked.incident_id + "/recoveries/" + locked.proposal_id + "/decisions",
        proposal,
        mutation(csrf, {
          revision: locked.revision,
          digest: locked.digest,
          decision: frozen.decision,
        }),
      );
      setMessage("Decision recorded.");
    } catch (e) {
      setMessage((e as Error).message + " Review the latest revision before deciding again.");
    } finally {
      setBusy(false);
      refresh();
    }
  }
  const outcome =
    item.state === "uncertain"
      ? "Execution uncertain"
      : item.receipt?.outcome === "applied" && item.state !== "resolved"
        ? "Repair applied · verification " +
          (item.state === "verifying" ? "pending" : "unsuccessful")
        : item.state.replaceAll("_", " ");
  return (
    <article className="record">
      <div className="line">
        <h4>{item.action.replaceAll("_", " ")}</h4>
        <strong className={"badge " + item.state}>{outcome}</strong>
      </div>
      <p>
        Revision {item.revision} · {item.service_id}
      </p>
      {item.earlier_record && <p>Earlier record · predates the timeline</p>}
      {expired && <p role="status">Decision window expired at {stamp(item.expires_at)}.</p>}
      {item.decision && (
        <p>
          {item.decision.decision} · {item.decision.operator_id} · {stamp(item.decision.decided)}
        </p>
      )}
      {item.execution_id && (
        <p>
          Execution <code>{item.execution_id}</code>
        </p>
      )}
      {item.receipt && (
        <p>
          Target receipt · {item.receipt.outcome} · {stamp(item.receipt.committed_at)}
        </p>
      )}
      {item.verification.map((v) => (
        <p key={v.invocation}>
          Verification · {v.outcome} · {stamp(v.observed)}
        </p>
      ))}
      {item.reason && <p>{item.reason.replaceAll("_", " ")}</p>}
      <details>
        <summary>Proposal revisions</summary>
        {(item.revisions ?? [item]).map((r) => (
          <p key={r.revision}>
            Revision {r.revision} <code>{r.digest}</code>
          </p>
        ))}
      </details>
      {item.state === "awaiting_approval" && !current && (
        <div className="actions">
          <button
            disabled={busy || stale || expired}
            onClick={() => setFrozen({ item, decision: "approve" })}
          >
            Review approval
          </button>
          <button
            className="secondary"
            disabled={busy || stale || expired}
            onClick={() => setFrozen({ item, decision: "deny" })}
          >
            Review denial
          </button>
        </div>
      )}
      {frozen && current && (
        <section className="confirm" aria-label="Confirm operator decision">
          <h4>Confirm {frozen.decision === "approve" ? "approval" : "denial"}</h4>
          <dl>
            {Object.entries({
              Incident: item.incident_id,
              Target: item.service_id,
              "Fault instance": item.arguments.fault_instance_id,
              Action: item.action,
              Arguments: JSON.stringify(item.arguments),
              Effect: item.expected_effect,
              Revision: item.revision,
              Digest: item.digest,
              Expires: stamp(item.expires_at),
            }).map(([key, value]) => (
              <div key={key}>
                <dt>{key}</dt>
                <dd>{value}</dd>
              </div>
            ))}
          </dl>
          <button disabled={stale} onClick={decide}>
            Confirm {frozen.decision === "approve" ? "approval" : "denial"}
          </button>
          <button className="secondary" onClick={() => setFrozen(null)}>
            Cancel
          </button>
        </section>
      )}
      {message && <p role="status">{message}</p>}
    </article>
  );
}
