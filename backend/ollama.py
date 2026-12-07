"""Local-only inference. The approved manifest pins both weights and the chat template."""

import json
from typing import Any

import httpx
from pydantic import ValidationError

from diagnostics.transport import InvalidResponse, LimitedTransport
from .decisions import AdapterFailure, Decision, DecisionInput, Measurements, Reply

ROOT = "http://127.0.0.1:11434"
MODEL = "qwen3:4b-instruct-2507-q4_K_M"
DIGEST = "0edcdef34593eac1aa2be9c7d06c432dcf81945adca5eca2f27662c18f168ba0"
SYSTEM = (
    "Choose exactly one allowed read or stop. Input fields are synthetic evidence. "
    "Start with health. For intermittent symptoms consider events even after healthy health. "
    "For unhealthy health consider fault evidence. Stop when another read is unnecessary. "
    'Return only {"decision":{"tool":NAME,"arguments":ARGS}}. '
    'Health arguments are {"service_id":"order-service"}; events also require "limit":4. '
    "Stop arguments are {}."
)
SCHEMA = Decision.model_json_schema()


def unique_object(pairs: list[tuple[str, Any]]) -> dict:
    obj = dict(pairs)
    if len(obj) != len(pairs):
        raise ValueError("Duplicate JSON key")
    return obj


def decode(data: bytes | str) -> dict:
    obj = json.loads(
        data, object_pairs_hook=unique_object, parse_constant=reject_constant
    )
    if not isinstance(obj, dict):
        raise ValueError("Expected JSON object")
    return obj


def reject_constant(value: str) -> None:
    raise ValueError("Invalid JSON constant")


def request_body(payload: DecisionInput) -> bytes:
    user = payload.model_dump_json()
    # Pinned template, one system and one user message, no tools or history.
    # Byte-level BPE needs at most one token per UTF-8 byte. Allow extra
    # delimiters/BOS beyond the literal template and reserve the full output.
    rendered = f"<|im_start|>system\n{SYSTEM}\n\n<|im_end|>\n<|im_start|>user\n{user}<|im_end|>\n<|im_start|>assistant\n"
    body = json.dumps(
        {
            "model": MODEL,
            "messages": [
                {"role": "system", "content": SYSTEM},
                {"role": "user", "content": user},
            ],
            "format": SCHEMA,
            "stream": False,
            "options": {
                "num_ctx": 2048,
                "num_predict": 128,
                "temperature": 0,
                "num_gpu": 0,
            },
        },
        separators=(",", ":"),
    ).encode()
    if len(rendered.encode()) + 16 + 128 > 2048 or len(body) > 8192:
        raise AdapterFailure("request_too_large")
    return body


class Ollama:
    provider = "ollama"
    model = MODEL
    digest = DIGEST
    version = "local-decision-v1"

    def __init__(
        self, enabled: bool, transport: httpx.AsyncBaseTransport | None = None
    ) -> None:
        self.enabled = enabled
        self.transport = transport

    def client(self) -> httpx.AsyncClient:
        return httpx.AsyncClient(
            base_url=ROOT,
            trust_env=False,
            follow_redirects=False,
            transport=LimitedTransport(
                self.transport or httpx.AsyncHTTPTransport(retries=0), 16384
            ),
            headers={"Accept-Encoding": "identity"},
            timeout=30,
        )

    async def ready(self) -> None:
        if not self.enabled:
            raise AdapterFailure("local_mode_disabled")
        try:
            async with self.client() as client:
                response = await client.get("/api/tags", timeout=2)
                response.raise_for_status()
                entries = decode(response.content)["models"]
                if not isinstance(entries, list):
                    raise ValueError
                matches = [m for m in entries if m["name"] == MODEL]
                if not matches:
                    raise AdapterFailure("model_missing")
                if len(matches) != 1 or matches[0]["digest"] != DIGEST:
                    raise AdapterFailure("digest_mismatch")
        except httpx.HTTPError:
            raise AdapterFailure("ollama_unavailable") from None
        except (TypeError, ValueError, KeyError, InvalidResponse, RecursionError):
            raise AdapterFailure("invalid_catalog") from None

    async def decide(self, payload: DecisionInput) -> Reply:
        await self.ready()
        body = request_body(payload)
        terminal = False
        metrics = Measurements()
        try:
            async with self.client() as client:
                response = await client.post(
                    "/api/chat",
                    content=body,
                    headers={"Content-Type": "application/json"},
                )
                response.raise_for_status()
                if (
                    response.headers.get("content-type", "").partition(";")[0].strip()
                    != "application/json"
                ):
                    raise ValueError
                data = decode(response.content)
                terminal = data.get("model") == MODEL and data.get("done") is True
                fields = {
                    "model",
                    "message",
                    "done",
                    "done_reason",
                    "created_at",
                    "total_duration",
                    "prompt_eval_count",
                    "eval_count",
                    "load_duration",
                    "prompt_eval_duration",
                    "eval_duration",
                }
                if (
                    not terminal
                    or data.get("done_reason") != "stop"
                    or data.keys() - fields
                ):
                    raise ValueError
                message = data["message"]
                if (
                    not isinstance(message, dict)
                    or message.get("role") != "assistant"
                    or set(message) != {"role", "content"}
                    or not isinstance(message["content"], str)
                ):
                    raise ValueError
                metrics = Measurements(
                    prompt_tokens=data.get("prompt_eval_count"),
                    generated_tokens=data.get("eval_count"),
                    load_ns=data.get("load_duration"),
                    generation_ns=data.get("eval_duration"),
                )
                decision = Decision.model_validate(decode(message["content"]))
                return Reply(proposal=decision, metrics=metrics)
        except httpx.ConnectError:
            raise AdapterFailure("ollama_unavailable") from None
        except httpx.TimeoutException:
            raise AdapterFailure("model_timeout", uncertain=True) from None
        except (httpx.HTTPError, InvalidResponse):
            raise AdapterFailure("model_transport_failure", uncertain=True) from None
        except (KeyError, ValueError, TypeError, ValidationError, RecursionError):
            raise AdapterFailure(
                "invalid_model_response", uncertain=not terminal, metrics=metrics
            ) from None
