from datetime import UTC, datetime
from pathlib import Path
from secrets import token_urlsafe
from uuid import UUID, uuid4

import pytest
from fastapi import HTTPException
from fastapi.testclient import TestClient
from httpx import Response

from backend.api import repository
from backend.config import Settings
from backend.main import create_app

URL = "/api/v1/incidents"
BODY = {"title": "Order stalled", "symptom": "Checkout timed out", "service_id": "order-service"}


@pytest.fixture
def settings(tmp_path: Path) -> Settings:
    return Settings(token_urlsafe(), tmp_path / "test.sqlite3", "http://127.0.0.1:8000")


def client_for(settings: Settings) -> TestClient:
    return TestClient(create_app(settings), headers={"Authorization": f"Bearer {settings.token}"})


def assert_error(response: Response, status: int, code: str) -> None:
    assert response.status_code == status
    error = response.json()["error"]
    assert set(error) == {"code", "message", "fields"}
    assert error["code"] == code and error["message"]
    assert isinstance(error["fields"], list)


def test_creation_and_retrieval(settings: Settings) -> None:
    with client_for(settings) as client:
        response = client.post(URL, json={**BODY, "title": " Order stalled ", "symptom": " Checkout timed out "})
        assert response.status_code == 201
        record = response.json()
        assert set(record) == {*BODY, "status", "incident_id", "created_at", "updated_at"}
        assert all(record[k] == v for k, v in BODY.items())
        assert record["status"] == "open"
        assert UUID(record["incident_id"]).version == 4
        assert record["created_at"] == record["updated_at"]
        assert record["created_at"].endswith("Z")
        assert datetime.fromisoformat(record["created_at"]).tzinfo == UTC
        another = client.post(URL, json=BODY)
        assert another.status_code == 201 and another.json()["incident_id"] != record["incident_id"]
        retrieved = client.get(URL + "/" + record["incident_id"])
        assert retrieved.status_code == 200 and retrieved.json() == record


@pytest.mark.parametrize("field", list(BODY))
@pytest.mark.parametrize("value", ["", " \t ", None, 1, True, [], {}])
def test_invalid_values(settings: Settings, field: str, value: object) -> None:
    with client_for(settings) as client:
        response = client.post(URL, json={**BODY, field: value})
        assert_error(response, 422, "validation_error")
        assert response.json()["error"]["fields"] == [field]


@pytest.mark.parametrize("field,limit", [("title", 120), ("symptom", 2000)])
def test_lengths_before_trim(settings: Settings, field: str, limit: int) -> None:
    with client_for(settings) as client:
        assert client.post(URL, json={**BODY, field: "a" * limit}).status_code == 201
        assert_error(client.post(URL, json={**BODY, field: " " + "a" * limit}), 422, "validation_error")


def test_invalid_bodies(settings: Settings) -> None:
    with client_for(settings) as client:
        for body in [{**BODY, settings.token: 42}, {"title": "alone"}, []]:
            response = client.post(URL, json=body)
            assert_error(response, 422, "validation_error")
            assert settings.token not in response.text


@pytest.mark.parametrize("payload", [b"{", b"\xff"], ids=["invalid-syntax", "invalid-encoding"])
def test_invalid_json(settings: Settings, payload: bytes) -> None:
    with client_for(settings) as client:
        response = client.post(URL, content=payload, headers={"Content-Type": "application/json"})
        assert_error(response, 422, "validation_error")


def test_unrelated_bad_request_keeps_status(settings: Settings) -> None:
    app = create_app(settings)

    def bad_request() -> None:
        raise HTTPException(400, detail="Internal diagnostic detail")

    app.dependency_overrides[repository] = bad_request
    with TestClient(app, headers={"Authorization": f"Bearer {settings.token}"}) as client:
        response = client.post(URL, json=BODY)
        assert_error(response, 400, "http_error")
        assert "Internal diagnostic detail" not in response.text


@pytest.mark.parametrize("service", ["other", "ORDER-SERVICE", "order-service "])
def test_unknown_service(settings: Settings, service: str) -> None:
    with client_for(settings) as client:
        assert_error(client.post(URL, json={**BODY, "service_id": service}), 422, "validation_error")


def test_lookup_errors(settings: Settings) -> None:
    with client_for(settings) as client:
        missing = uuid4()
        assert_error(client.get(f"{URL}/{missing}"), 404, "incident_not_found")
        for invalid in ["oops", missing.hex, "{" + str(missing) + "}"]:
            assert_error(client.get(f"{URL}/{invalid}"), 422, "validation_error")


def test_access_control(settings: Settings) -> None:
    with TestClient(create_app(settings)) as client:
        health = client.get("/health")
        assert health.status_code == 200 and health.json() == {"status": "ok"}
        valid = {"Authorization": f"Bearer {settings.token}"}
        for method, path in [("POST", URL), ("GET", URL + "/invalid")]:
            for headers in [{}, {"Authorization": f"Bearer {token_urlsafe()}"}]:
                assert_error(client.request(method, path, headers=headers, content=b"{"), 401, "unauthenticated")
            denied = client.request(method, path, headers={**valid, "Origin": "http://example.invalid"})
            assert_error(denied, 403, "forbidden")
            assert "access-control-allow-origin" not in denied.headers
            assert settings.token not in denied.text
        assert client.post(URL, headers={**valid, "Origin": settings.origin}, json=BODY).status_code == 201


def test_missing_configuration(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    monkeypatch.delenv("OPSPILOT_OPERATOR_TOKEN", raising=False)
    monkeypatch.setenv("OPSPILOT_DB_PATH", str(tmp_path / "unset.db"))
    with TestClient(create_app()) as client:
        assert client.get("/health").status_code == 200
        assert_error(client.post(URL, headers={"Authorization": f"Bearer {token_urlsafe()}"}, json=BODY),
                     401, "unauthenticated")


def test_persistence_and_isolation(settings: Settings) -> None:
    # SQL-looking text must round-trip literally across two separate app lifetimes.
    title = "test'); DROP TABLE incidents; --"
    with client_for(settings) as client:
        response = client.post(URL, json={**BODY, "title": title})
        assert response.status_code == 201
        record = response.json()
    path = f"{URL}/{record['incident_id']}"
    with client_for(settings) as reopened:
        assert reopened.get(path).json() == record and record["title"] == title
    separate = Settings(settings.token, settings.db_path.with_name("separate.db"), settings.origin)
    with client_for(separate) as isolated:
        assert_error(isolated.get(path), 404, "incident_not_found")


def test_storage_failure_is_sanitized(settings: Settings) -> None:
    with TestClient(create_app(settings), raise_server_exceptions=False) as client:
        # Simulate loss of the initialized file while the server is running.
        settings.db_path.unlink()
        response = client.post(URL, json=BODY, headers={"Authorization": f"Bearer {settings.token}"})
        assert_error(response, 500, "internal_error")
        assert str(settings.db_path) not in response.text
        assert "sqlite" not in response.text and settings.token not in response.text
