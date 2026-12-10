"""Run the fixed M6A investigation matrix once against an idle, pinned local model."""

import asyncio
import io
import json
import os
from contextlib import redirect_stdout
from datetime import UTC, datetime
from pathlib import Path

import httpx
from local_model_benchmark import ALL_CASES, CASES, ISOLATION_HOLDOUTS, benchmark

from backend import decision_store
from backend.ollama import LLAMA, MODEL, FirstDecision, FollowupDecision, Ollama, decode


class MeasuredOllama(Ollama):
    """Observe bounded replies after the production transport reads them."""

    def __init__(self, model: str) -> None:
        super().__init__(True, model=model)
        self.outputs: list[dict] = []

    def client(self) -> httpx.AsyncClient:
        client = super().client()

        async def inspect(reply: httpx.Response) -> None:
            if reply.request.url.path != "/api/chat":
                return
            metrics = {"json_valid": False, "phase_schema_valid": False}
            self.outputs.append(metrics)
            try:
                obj = decode(decode(await reply.aread())["message"]["content"])
                metrics["json_valid"] = True
                body = decode(reply.request.content)
                phase = (
                    FirstDecision
                    if body["format"]["title"] == "FirstDecision"
                    else FollowupDecision
                )
                phase.model_validate(obj)
                metrics["phase_schema_valid"] = True
            except (ValueError, TypeError, KeyError):
                pass

        client.event_hooks["response"].append(inspect)
        return client


def schedule(compare: bool) -> list[tuple[str, str]]:
    if not compare:
        return [(case, MODEL) for case in (*CASES, *ISOLATION_HOLDOUTS)]
    return [
        (case, model)
        for i, case in enumerate(ALL_CASES)
        for model in ((MODEL, LLAMA) if i % 2 == 0 else (LLAMA, MODEL))
    ]


async def run(db: Path, output: Path, *, compare: bool = False) -> None:
    if (
        os.environ.get("OLLAMA_NO_CLOUD") != "1"
        or os.environ.get("OPSPILOT_LOCAL_MODEL") != "1"
    ):
        raise ValueError("Requires explicit local-only benchmark configuration")
    if db.exists():
        raise ValueError("Use a new dedicated benchmark database")
    for model in (MODEL, LLAMA) if compare else (MODEL,):
        await Ollama(True, model=model).ready()
    adapter = Ollama(True)
    async with adapter.client() as client:
        if (await client.get("/api/ps")).json()["models"]:
            raise RuntimeError("Requires an initially unloaded model")
        with output.open("x", encoding="utf-8", newline="\n") as log:
            for case, model in schedule(compare):
                measured = MeasuredOllama(model)
                for residency in ("cold", "warm"):
                    measured.outputs.clear()
                    print(
                        json.dumps(
                            {
                                "scenario": case,
                                "model": model,
                                "residency": residency,
                                "started": datetime.now(UTC).isoformat(),
                            }
                        ),
                        file=log,
                        flush=True,
                    )
                    captured = io.StringIO()
                    with redirect_stdout(captured):
                        await benchmark(db, case, residency, measured)
                    row = json.loads(captured.getvalue())
                    row["outputs"] = measured.outputs
                    row["finished"] = datetime.now(UTC).isoformat()
                    print(json.dumps(row, separators=(",", ":")), file=log, flush=True)
                    if decision_store.blocked(db):
                        raise RuntimeError("Generation uncertain; keep the reservation")
                response = await client.post(
                    "/api/generate", json={"model": model, "keep_alive": 0}
                )
                response.raise_for_status()
                for _ in range(50):
                    if not (await client.get("/api/ps")).json()["models"]:
                        break
                    await asyncio.sleep(0.2)
                else:
                    raise RuntimeError("Unload unconfirmed")


if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("database", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--compare", action="store_true")
    args = parser.parse_args()
    asyncio.run(run(args.database, args.output, compare=args.compare))
