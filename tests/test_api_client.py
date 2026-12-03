import io
import json
import logging
import re
from datetime import datetime

import pytest
import structlog
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

import app.main as main
from app.db.database import get_session
from app.db.models import AlertRow, DeviceRow
from app.repositories.sqlalchemy_device_repository import SQLAlchemyDeviceRepository


@pytest.fixture
def api_client(sqlite_engine, monkeypatch):
    session_factory = sessionmaker(bind=sqlite_engine, autoflush=False, autocommit=False)

    def override_get_session():
        session = session_factory()
        try:
            yield session
            session.commit()
        except BaseException:
            session.rollback()
            raise
        finally:
            session.close()

    monkeypatch.setattr(main, "engine", sqlite_engine)
    monkeypatch.setattr(logging.getLogger("app"), "handlers", [])
    monkeypatch.setattr(logging.getLogger("app"), "level", logging.NOTSET)
    monkeypatch.setattr(logging.getLogger("app"), "propagate", True)
    main.app.dependency_overrides[get_session] = override_get_session
    try:
        with TestClient(main.app) as client:
            stream = io.StringIO()
            logging.getLogger("app").handlers[0].setStream(stream)
            yield client, sqlite_engine, stream
    finally:
        main.app.dependency_overrides.clear()
        for handler in logging.getLogger("app").handlers:
            handler.close()


@pytest.mark.parametrize("incoming", [None, "client_123-ABC", "bad token=DEMO"])
def test_request_id_and_rendered_json(api_client, incoming) -> None:
    client, _, stream = api_client
    headers = {} if incoming is None else {"X-Request-ID": incoming}
    response = client.get("/health?token=DEMO-QUERY", headers=headers)

    assert response.status_code == 200
    assert response.json() == {"status": "ok"}
    request_id = response.headers["X-Request-ID"]
    if incoming == "client_123-ABC":
        assert request_id == incoming
    else:
        assert re.fullmatch(r"[0-9a-f]{32}", request_id)

    output = stream.getvalue()
    events = [json.loads(line) for line in output.splitlines()]
    assert len(events) == 1
    event = events[0]
    assert event["event"] == "request_completed"
    assert event["level"] == "info"
    assert event["request_id"] == request_id
    assert event["path"] == "/health"
    assert datetime.fromisoformat(event["timestamp"]).utcoffset().total_seconds() == 0
    assert "DEMO" not in output


def test_device_alert_persists_and_errors_keep_their_schemas(api_client) -> None:
    client, engine, _ = api_client
    device = {
        "device_id": "router-01",
        "name": "Main router",
        "device_type": "router",
        "ip_address": "192.168.1.10",
    }

    created = client.post("/devices", json=device)
    assert created.status_code == 201
    assert created.json() == {**device, "status": "online"}
    duplicate = client.post("/devices", json=device)
    assert duplicate.status_code == 409
    assert duplicate.json() == {"detail": "Device 'router-01' already exists"}
    missing = client.get("/devices/missing")
    assert missing.status_code == 404
    assert missing.json() == {"detail": "Device 'missing' was not found"}

    for _ in range(2):
        updated = client.patch("/devices/router-01/status", json={"status": "offline"})
        assert updated.status_code == 200
        assert updated.json() == {**device, "status": "offline"}

    alerts = client.get("/alerts")
    assert alerts.status_code == 200
    assert len(alerts.json()) == 1
    assert alerts.json()[0]["device_id"] == "router-01"
    assert alerts.json()[0]["message"] == "Device router-01 went offline."
    assert datetime.fromisoformat(alerts.json()[0]["timestamp"]).utcoffset().total_seconds() == 0
    with Session(engine) as session:
        rows = session.scalars(select(AlertRow)).all()
        assert len(rows) == 1
        assert rows[0].device_id == "router-01"
        assert session.scalar(select(DeviceRow).where(DeviceRow.device_id == "router-01")).status == "offline"


def test_rendered_json_redacts_fake_token(api_client) -> None:
    _, _, stream = api_client
    structlog.get_logger("app.test").info(
        "redaction_demo", token="DEMO-DO-NOT-USE", device_id="RTRTEST"
    )
    output = stream.getvalue()
    event = json.loads(output)
    assert event["token"] == "***"
    assert event["device_id"] == "RTRTEST"
    assert "DEMO-DO-NOT-USE" not in output


def test_failed_alert_creation_rolls_back_status(api_client, monkeypatch) -> None:
    client, engine, _ = api_client
    response = client.post("/devices", json={
        "device_id": "router-01",
        "name": "Main router",
        "device_type": "router",
        "ip_address": "192.168.1.10",
    })
    assert response.status_code == 201

    def fail_save_alert(self, alert):
        raise RuntimeError("test failure")

    monkeypatch.setattr(SQLAlchemyDeviceRepository, "save_alert", fail_save_alert)
    with pytest.raises(RuntimeError, match="test failure"):
        client.patch("/devices/router-01/status", json={"status": "offline"})

    with Session(engine) as session:
        assert session.scalar(select(DeviceRow).where(DeviceRow.device_id == "router-01")).status == "online"
        assert session.scalars(select(AlertRow)).all() == []

def test_list_devices_filters_and_pagination(api_client, monkeypatch) -> None:
    import app.services.device_service as device_service

    monkeypatch.setattr(device_service, "DEFAULT_PAGE_SIZE", 2)
    client, _, _ = api_client
    for i, (kind, state) in enumerate(
        [("router", "online"), ("switch", "offline"), ("server", "online"), ("switch", "online")]
    ):
        client.post(
            "/devices",
            json={
                "device_id": f"d{4 - i}",
                "name": f"Node {i}",
                "device_type": kind,
                "ip_address": f"10.0.0.{i + 1}",
                "status": state,
            },
        )

    ids = lambda r: [d["device_id"] for d in r.json()]
    assert ids(client.get("/devices")) == ["d1", "d2", "d3", "d4"]
    assert ids(client.get("/devices?offset=1")) == ["d2", "d3"]
    assert ids(client.get("/devices?limit=1&offset=2")) == ["d3"]
    assert ids(client.get("/devices?device_type=switch&status=online")) == ["d1"]
    assert ids(client.get("/devices?search=node 3")) == ["d1"]
    assert ids(client.get("/devices?search=%20NODE%203%20")) == ["d1"]
    assert ids(client.get("/devices?search=")) == ["d1", "d2", "d3", "d4"]
    assert client.get("/devices?search=nomatch").json() == []
    assert client.get("/devices?status=bogus").status_code == 422
    for query in ("limit=0", "limit=101", "offset=-1"):
        assert client.get(f"/devices?{query}").status_code == 422


def test_register_device_validation_duplicates_and_persistence(api_client) -> None:
    client, engine, _ = api_client
    body = {
        "device_id": "  new-01 ",
        "name": " New device ",
        "device_type": "switch",
        "ip_address": "10.9.9.9",
    }
    created = client.post("/devices", json=body)
    assert created.status_code == 201
    assert created.json() == {
        "device_id": "new-01",
        "name": "New device",
        "device_type": "switch",
        "ip_address": "10.9.9.9",
        "status": "online",
    }
    assert client.get("/devices/new-01").json() == created.json()
    with Session(engine) as session:
        assert session.get(DeviceRow, "new-01").name == "New device"

    duplicate = client.post("/devices", json=body)
    assert duplicate.status_code == 409
    assert duplicate.json() == {"detail": "Device 'new-01' already exists"}

    for bad in (
        {**body, "device_id": "x", "name": "   "},
        {**body, "device_id": ""},
        {**body, "device_id": "x", "device_type": "printer"},
        {**body, "device_id": "x", "ip_address": "999.1.1.1"},
        {**body, "device_id": "x", "status": "unknown"},
        {"name": "only-name"},
    ):
        response = client.post("/devices", json=bad)
        assert response.status_code == 422
        assert response.json()["detail"]
        assert "X-Request-ID" in response.headers
    assert [d["device_id"] for d in client.get("/devices").json()] == ["new-01"]
