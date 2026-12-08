"""Run the fixed M6A investigation matrix once against an idle, pinned local model."""

import asyncio
import io
import json
import sys
from contextlib import redirect_stdout
from datetime import UTC, datetime
from pathlib import Path

from local_model_benchmark import CASES, ISOLATION_HOLDOUTS, benchmark

from backend import decision_store
from backend.ollama import MODEL, Ollama


async def run(db: Path, output: Path) -> None:
    if db.exists():
        raise ValueError("Use a new dedicated benchmark database")
    adapter = Ollama(True)
    await adapter.ready()
    async with adapter.client() as client:
        if (await client.get("/api/ps")).json()["models"]:
            raise RuntimeError("Requires an initially unloaded model")
        with output.open("x", encoding="utf-8", newline="\n") as log:
            for case in (*CASES, *ISOLATION_HOLDOUTS):
                for residency in ("cold", "warm"):
                    print(
                        json.dumps(
                            {
                                "scenario": case,
                                "residency": residency,
                                "started": datetime.now(UTC).isoformat(),
                            }
                        ),
                        file=log,
                        flush=True,
                    )
                    captured = io.StringIO()
                    with redirect_stdout(captured):
                        await benchmark(db, case, residency)
                    row = json.loads(captured.getvalue())
                    print(json.dumps(row, separators=(",", ":")), file=log, flush=True)
                    if decision_store.blocked(db):
                        raise RuntimeError("Generation uncertain; keep the reservation")
                response = await client.post(
                    "/api/generate", json={"model": MODEL, "keep_alive": 0}
                )
                response.raise_for_status()
                for _ in range(50):
                    if not (await client.get("/api/ps")).json()["models"]:
                        break
                    await asyncio.sleep(0.2)
                else:
                    raise RuntimeError("Unload unconfirmed")


if __name__ == "__main__":
    asyncio.run(run(Path(sys.argv[1]), Path(sys.argv[2])))
