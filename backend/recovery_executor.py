"""Single-worker recovery. Each claim is committed before its corresponding await."""

import asyncio
import os
import re
import sqlite3
import time
from uuid import uuid4

import jwt
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

from diagnostics.recovery_contract import (
    AUDIENCE,
    ISSUER,
    PURPOSE,
    Clock,
    Intent,
    Receipt,
    key_bytes,
)

from .config import Settings
from .mcp_client import DiagnosticClient
from .observations import ProbeResult, VerificationResult
from .recovery_client import BeforeDispatch, RecoveryClient
from .recovery_store import RecoveryStore


class ApprovalAuthority:
    def __init__(self, key: Ed25519PrivateKey) -> None:
        self._key = key

    def sign(self, intent: Intent) -> str:
        return jwt.encode(
            {
                "iss": ISSUER,
                "aud": AUDIENCE,
                "purpose": PURPOSE,
                "exp": intent.dispatch_before,
                "binding": intent.model_dump(mode="json"),
            },
            self._key,
            algorithm="EdDSA",
        )


class Recovery:
    def __init__(
        self,
        store: RecoveryStore,
        operator: str,
        authority: ApprovalAuthority,
        client: RecoveryClient,
        diagnostic: DiagnosticClient,
    ) -> None:
        if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]{0,63}", operator):
            raise ValueError("Invalid recovery operator identity")
        self.store, self.operator, self.authority = store, operator, authority
        self.client, self.diagnostic = client, diagnostic
        self.lock = asyncio.Lock()

    @classmethod
    def configured(cls, settings: Settings, clock: Clock = time.time) -> "Recovery | None":
        if not os.environ.get("OPSPILOT_APPROVAL_PRIVATE_KEY"):
            return None
        token = os.environ["OPSPILOT_EXECUTOR_TOKEN"]
        if not settings.token or not token or token == settings.token:
            raise ValueError("Distinct operator and executor credentials required")
        authority = ApprovalAuthority(
            Ed25519PrivateKey.from_private_bytes(key_bytes("OPSPILOT_APPROVAL_PRIVATE_KEY"))
        )
        return cls(
            RecoveryStore(settings.db_path, clock),
            os.environ["OPSPILOT_OPERATOR_ID"],
            authority,
            RecoveryClient(token),
            DiagnosticClient(),
        )

    def _authorized(self, db: sqlite3.Connection, pid: str, intent: Intent) -> bool:
        decision = db.execute(
            """SELECT operator_id,decided,digest FROM recovery_decisions
                                 WHERE id=? AND revision=? AND decision='approve'""",
            (pid, intent.proposal.revision),
        ).fetchone()
        return (
            decision is not None
            and tuple(decision) == (intent.operator_id, intent.approved_at, intent.digest)
            and self.store.revision(db, pid) == intent.proposal
            and intent.operator_id == self.operator
        )

    def _claim(self, pid: str) -> tuple[str, Intent, str, float, str | None] | None:
        with self.store.transaction() as db:
            row = db.execute(
                """SELECT state,payload FROM recoveries JOIN recovery_intents USING(id)
                                WHERE id=? AND state IN ('ready','dispatch_reserved','verifying')""",
                (pid,),
            ).fetchone()
            if not row:
                return None
            phase, intent = row[0], Intent.model_validate_json(row[1])
            now = self.store.clock()
            last = db.execute("SELECT max(at) FROM recovery_events WHERE id=?", (pid,)).fetchone()[0]
            before = intent.dispatch_before if phase == "ready" else intent.deadline
            if now < last or now >= before or not self._authorized(db, pid, intent):
                terminal = {"ready": "failed", "dispatch_reserved": "uncertain", "verifying": "unresolved"}[
                    phase
                ]
                self.store.transition(db, pid, phase, terminal, "deadline_or_authorization")
                return None
            invocation = str(uuid4())
            grant = None
            if phase == "ready":
                # Sign only the reloaded, approved and still-current execution.
                grant = self.authority.sign(intent)
                self.store.transition(db, pid, phase, "dispatch_reserved")
                kind = "dispatch"
            else:
                kind = "lookup" if phase == "dispatch_reserved" else "probe"
                attempts = db.execute(
                    "SELECT count(*) FROM recovery_events WHERE id=? AND kind=?", (pid, kind)
                ).fetchone()[0]
                if attempts >= 2:
                    terminal = "uncertain" if kind == "lookup" else "unresolved"
                    self.store.transition(
                        db,
                        pid,
                        phase,
                        terminal,
                        "receipt_unknown" if kind == "lookup" else "verification_failed",
                    )
                    return None
            self.store.event(db, pid, kind, invocation)
            return kind, intent, invocation, now, grant

    def _save_receipt(self, pid: str, intent: Intent, receipt: Receipt) -> None:
        with self.store.transaction() as db:
            if receipt.binding != intent or receipt.committed_at > self.store.clock():
                self.store.transition(db, pid, "dispatch_reserved", "uncertain", "receipt_mismatch")
                return
            db.execute(
                "INSERT INTO recovery_receipts VALUES (?,?)",
                (str(intent.execution_id), receipt.model_dump_json()),
            )
            if receipt.outcome == "applied":
                self.store.transition(db, pid, "dispatch_reserved", "verifying")
            else:
                self.store.transition(db, pid, "dispatch_reserved", "failed", "target_precondition")

    def _save_probe(
        self, pid: str, intent: Intent, invocation: str, started: float, result: ProbeResult
    ) -> None:
        eid = str(intent.execution_id)
        with self.store.transaction() as db:
            reservation = db.execute(
                """SELECT e.at FROM recovery_events e JOIN recoveries r ON r.id=e.id
                                        JOIN recovery_intents i ON i.id=r.id AND i.revision=e.revision
                                        WHERE e.id=? AND e.invocation=? AND e.kind='probe' AND i.execution=?
                                        AND r.state='verifying'""",
                (pid, invocation, eid),
            ).fetchone()
            if reservation is None:
                raise RuntimeError("Verification has no matching reservation")
            started = max(started, reservation[0])
            row = db.execute("SELECT payload FROM recovery_receipts WHERE execution=?", (eid,)).fetchone()
            receipt = Receipt.model_validate_json(row[0])
            now = self.store.clock()
            health = result.health
            observed = health.observed_at.timestamp() if health else None
            outcome = result.outcome if result.outcome != "observed" else "invalid_probe"
            if (
                health
                and isinstance(result, VerificationResult)
                and result.challenge == invocation
                and result.outcome == "observed"
                and health.service_id == intent.proposal.service_id
                and receipt.binding == intent
                and receipt.outcome == "applied"
                and receipt.committed_at <= started < observed <= now < intent.deadline
                and self._authorized(db, pid, intent)
            ):
                seen = db.execute(
                    "SELECT 1 FROM recovery_verifications WHERE observed=?", (observed,)
                ).fetchone()
                outcome = "replayed_probe" if seen else health.status
            db.execute(
                "INSERT INTO recovery_verifications VALUES (?,?,?,?,?,?)",
                (invocation, eid, now, observed, outcome, result.model_dump_json()),
            )
            self.store.event(db, pid, "probe_" + outcome)
            if outcome == "healthy":
                self.store.transition(db, pid, "verifying", "resolved", "fresh_healthy")
            elif outcome == "unhealthy":
                self.store.transition(db, pid, "verifying", "unresolved", "still_unhealthy")

    async def drive(self, pid: str) -> None:
        async with self.lock:
            while claim := self._claim(pid):
                kind, intent, invocation, started, grant = claim
                cutoff = intent.dispatch_before if kind == "dispatch" else intent.deadline
                remaining = cutoff - self.store.clock()
                receipt = None
                try:
                    async with asyncio.timeout(min(5, remaining)):
                        if kind == "probe":
                            result = await self.diagnostic.observe(intent.proposal.service_id, challenge=invocation)
                        else:
                            receipt = await self.client.call(intent.execution_id, grant)
                except BeforeDispatch:
                    with self.store.transaction() as db:
                        self.store.transition(db, pid, "dispatch_reserved", "failed", "mutation_not_sent")
                    return
                except Exception:  # noqa: BLE001 — an unclassified wire failure cannot establish an effect.
                    # SDK task groups may wrap wire errors. Never log request bodies/grants.
                    result = ProbeResult(outcome="tool_failure")
                if kind == "probe":
                    self._save_probe(pid, intent, invocation, started, result)
                elif receipt is not None:
                    self._save_receipt(pid, intent, receipt)
                elif kind == "lookup":
                    await asyncio.sleep(0.1)

    async def resume(self) -> None:
        self.store.expire()
        with self.store.transaction() as db:
            pending = [
                r[0]
                for r in db.execute(
                    "SELECT id FROM recoveries WHERE state IN ('ready','dispatch_reserved','verifying')"
                )
            ]
        for pid in pending:
            await self.drive(pid)
