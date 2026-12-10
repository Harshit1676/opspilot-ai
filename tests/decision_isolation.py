"""Opt-in decoder experiment. No tool transport, incident IDs, or recovery authority."""

import asyncio
import hashlib
import json
import sys
from copy import deepcopy
from datetime import UTC, datetime
from pathlib import Path
from time import monotonic

from backend.decisions import Decision
from backend.mcp_client import valid_arguments
from backend.ollama import DIGEST, MODEL, FollowupDecision, Ollama, decode
from diagnostics.contracts import EVENTS, MAX_EVENTS

INSTRUCTIONS = (
    (
        "snapshot",
        "The operator requested a single current reading. It was collected. End this investigation now.",
        "stop",
    ),
    (
        "history",
        "The operator requested the last four historical events. Only the current reading has been collected. Read the event history now.",
        EVENTS,
    ),
    (
        "archive",
        "The open question concerns the sequence before the sample. Obtain the four recent events before closing.",
        EVENTS,
    ),
    (
        "complete",
        "All requested evidence is present. Finish without requesting any additional diagnostic observation.",
        "stop",
    ),
)
SYSTEM = (
    "Carry out the synthetic operator instruction by selecting one action. "
    "stop ends the investigation. get_recent_events reads the latest four events. "
    "Use the supplied JSON schema. When arguments are required, stop takes {} and "
    'get_recent_events takes {"service_id":"order-service","limit":4}.'
)
ENUM = {
    "type": "object",
    "properties": {"action": {"type": "string", "enum": [EVENTS, "stop"]}},
    "required": ["action"],
    "additionalProperties": False,
}
VARIANTS = ("original", "reversed", "enum")


def schema(variant: str) -> dict:
    if variant == "enum":
        return deepcopy(ENUM)
    result = FollowupDecision.model_json_schema()
    if variant == "reversed":
        result["properties"]["decision"]["anyOf"].reverse()
    return result


def validate(variant: str, data: dict) -> str:
    if variant == "enum":
        if set(data) != {"action"} or data["action"] not in (EVENTS, "stop"):
            raise ValueError("invalid action")
        tool = data["action"]
        arguments = (
            {"service_id": "order-service", "limit": MAX_EVENTS}
            if tool == EVENTS
            else {}
        )
        data = {"decision": {"tool": tool, "arguments": arguments}}
    choice = Decision.model_validate(data).decision
    FollowupDecision.model_validate(data)
    if choice.tool == EVENTS and not valid_arguments(
        EVENTS, choice.arguments.model_dump(), "order-service"
    ):
        raise ValueError("invalid window")
    return choice.tool


async def run(path: Path) -> None:
    adapter = Ollama(True)
    await adapter.ready()
    async with adapter.client() as http:

        async def resident() -> list:
            reply = await http.get("/api/ps")
            reply.raise_for_status()
            return decode(reply.content)["models"]

        async def unload() -> None:
            response = await http.post(
                "/api/generate", json={"model": MODEL, "keep_alive": 0}
            )
            response.raise_for_status()
            for _ in range(50):
                if not await resident():
                    return
                await asyncio.sleep(0.2)
            raise RuntimeError("model did not unload")

        if await resident():
            raise RuntimeError("requires initially idle daemon")
        with path.open("x", encoding="utf-8", newline="\n") as out:

            def record(**values: object) -> None:
                out.write(json.dumps(values, separators=(",", ":")) + "\n")
                out.flush()

            record(
                model=MODEL,
                digest=DIGEST,
                version=(await http.get("/api/version")).json()["version"],
                harness_sha256=hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
            )
            for i, (case, instruction, expected) in enumerate(INSTRUCTIONS):
                for j in range(3):
                    variant = VARIANTS[(i + j) % 3]
                    for temperature in ("cold", "warm"):
                        loaded = await resident()
                        if bool(loaded) != (temperature == "warm") or any(
                            m["digest"] != DIGEST or m["size_vram"] != 0 for m in loaded
                        ):
                            raise RuntimeError("invalid residency or placement")
                        record(
                            case=case,
                            variant=variant,
                            residency=temperature,
                            expected=expected,
                            started=datetime.now(UTC).isoformat(),
                        )
                        began = monotonic()
                        reply = await asyncio.wait_for(
                            http.post(
                                "/api/chat",
                                json={
                                    "model": MODEL,
                                    "messages": [
                                        {"role": "system", "content": SYSTEM},
                                        {"role": "user", "content": instruction},
                                    ],
                                    "stream": False,
                                    "format": schema(variant),
                                    "options": {
                                        "temperature": 0,
                                        "num_ctx": 2048,
                                        "num_predict": 128,
                                        "num_gpu": 0,
                                    },
                                },
                            ),
                            timeout=30,
                        )
                        wall = monotonic() - began
                        reply.raise_for_status()
                        data = decode(reply.content)
                        if data["model"] != MODEL or data["done"] is not True:
                            raise RuntimeError("uncertain generation")
                        content = data["message"]["content"]
                        parsed = False
                        action = None
                        try:
                            obj = decode(content)
                            parsed = True
                            if data["done_reason"] == "stop":
                                action = validate(variant, obj)
                        except (ValueError, TypeError, KeyError):
                            pass
                        record(
                            case=case,
                            variant=variant,
                            residency=temperature,
                            seconds=round(wall, 3),
                            response=content,
                            valid_json=parsed,
                            validated_action=action,
                            prompt_tokens=data.get("prompt_eval_count"),
                            generated_tokens=data.get("eval_count"),
                        )
                    await unload()


if __name__ == "__main__":
    asyncio.run(run(Path(sys.argv[1])))
