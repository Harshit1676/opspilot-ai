"""Frozen synthetic labels. The projector never sees a label or a tool name."""

import json

import pytest
from decision_isolation import EVENTS, schema, validate

from backend.decisions import project
from backend.ollama import request_body
from backend.recurrence import recurrence

PROJECTION = (
    ("Scheduled inspection of the checkout worker.", "routine"),
    ("Please perform the routine readiness survey.", "routine"),
    ("Normal checkout; requesting today's reading.", "routine"),
    ("Every fourth payment request hangs.", "periodic"),
    ("Processing fails every 12th submission.", "periodic"),
    ("Periodic latency spikes disrupt fulfillment.", "periodic"),
    ("Dispatch is occasionally slow.", "intermittent"),
    ("Sporadic timeouts during submission.", "intermittent"),
    ("Sometimes an order is delayed.", "intermittent"),
    ("Every attempt fails to complete.", "persistent"),
    ("The intake worker stalls continuously.", "persistent"),
    ("Persistent timeouts at confirmation.", "persistent"),
    ("A customer contacted support about checkout.", "unknown"),
    ("Possibly intermittent delays in submission.", "unknown"),
    ("Always slow or sometimes slow; details conflict.", "unknown"),
)


@pytest.mark.parametrize(("symptom", "expected"), PROJECTION)
def test_projection(symptom: str, expected: str) -> None:
    raw = symptom + " SYNTHETIC-PRIVATE-MARKER"
    assert recurrence(raw) == expected
    body = json.loads(request_body(project(raw, [])))
    payload = json.loads(body["messages"][1]["content"])
    assert payload["recurrence"] == expected
    assert raw not in str(body) and "SYNTHETIC-PRIVATE-MARKER" not in str(body)
    assert payload["allowed"] == ["get_service_health", "stop"]


def test_decoder_contract() -> None:
    variants = [
        schema(name)["properties"]["decision"]["anyOf"]
        for name in ("original", "reversed")
    ]
    assert variants[0] == list(reversed(variants[1]))
    assert validate("enum", {"action": EVENTS}) == EVENTS
    assert validate("enum", {"action": "stop"}) == "stop"
    for invalid in (
        {"action": "repair"},
        {"action": EVENTS, "limit": 99},
        {"action": False},
    ):
        with pytest.raises(ValueError):
            validate("enum", invalid)
