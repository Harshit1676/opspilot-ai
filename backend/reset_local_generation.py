"""Operator-only recovery of an uncertain inference slot after stopping Ollama."""

import argparse
import socket
from pathlib import Path

from .repository import connection


def release_after_shutdown(path: Path) -> int:
    """Operator has stopped API, daemon and runners. Refuse a reachable daemon."""
    if not path.is_file():
        raise ValueError("Control database does not exist.")
    try:
        # Windows can take over two seconds to report a closed loopback port.
        # Only an explicit refusal permits release. A timeout remains ambiguous.
        with socket.create_connection(("127.0.0.1", 11434), timeout=5):
            raise RuntimeError("Ollama still accepts connections.")
    except ConnectionRefusedError:
        pass
    with connection(path) as db, db:
        db.execute("BEGIN IMMEDIATE")
        if db.execute("SELECT 1 FROM runs WHERE status='running'").fetchone():
            raise RuntimeError(
                "Reconcile running investigations before releasing the slot."
            )
        return db.execute("""DELETE FROM local_generation WHERE EXISTS (
            SELECT 1 FROM investigation_decisions d WHERE d.run_id=local_generation.run_id
            AND d.ordinal=local_generation.ordinal AND d.disposition IN ('interrupted','rejected'))""").rowcount


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--database", required=True, type=Path)
    cli.add_argument(
        "--confirm-api-daemon-and-runners-stopped", required=True, action="store_true"
    )
    args = cli.parse_args()
    print(f"Released {release_after_shutdown(args.database)} local generation slot(s).")
