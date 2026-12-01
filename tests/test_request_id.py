import asyncio
import json
import logging
import re

import pytest
import structlog
from starlette.requests import Request
from starlette.responses import Response

from app.dependencies import get_device_service
from app.logging_config import configure_logging, safe_device_id
from app.main import app, request_id_middleware
from app.repositories.device_repository import InMemoryDeviceRepository
from app.services.device_service import DeviceService


def make_request(request_id: str | None = None) -> Request:
    headers = [] if request_id is None else [(b"x-request-id", request_id.encode("latin-1"))]
    return Request({"type": "http", "method": "GET", "path": "/", "headers": headers})


@pytest.mark.parametrize("request_id", ["a", "client_01-ABC", "x" * 64])
def test_valid_request_id_is_bound_and_returned(request_id: str) -> None:
    async def run() -> None:
        structlog.contextvars.bind_contextvars(stale="secret")

        async def call_next(request: Request) -> Response:
            assert structlog.contextvars.get_contextvars() == {"request_id": request_id}
            return Response(status_code=204)

        response = await request_id_middleware(make_request(request_id), call_next)
        assert response.status_code == 204
        assert response.headers["X-Request-ID"] == request_id
        assert structlog.contextvars.get_contextvars() == {}

    asyncio.run(run())


@pytest.mark.parametrize("request_id", [None, "", "x" * 65, "token=secret", "white space", "é"])
def test_unsafe_or_missing_request_id_is_replaced(request_id: str | None) -> None:
    async def run() -> None:
        observed_ids = []

        async def call_next(request: Request) -> Response:
            generated_id = structlog.contextvars.get_contextvars()["request_id"]
            assert re.fullmatch(r"[0-9a-f]{32}", generated_id)
            observed_ids.append(generated_id)
            return Response()

        response = await request_id_middleware(make_request(request_id), call_next)
        assert response.headers["X-Request-ID"] == observed_ids[0]
        assert structlog.contextvars.get_contextvars() == {}

    asyncio.run(run())


def test_context_is_cleared_when_request_raises() -> None:
    async def run() -> None:
        async def call_next(request: Request) -> Response:
            assert structlog.contextvars.get_contextvars() == {"request_id": "request-1"}
            raise RuntimeError("request failed")

        with pytest.raises(RuntimeError, match="request failed"):
            await request_id_middleware(make_request("request-1"), call_next)
        assert structlog.contextvars.get_contextvars() == {}

    asyncio.run(run())


def test_concurrent_requests_have_separate_contexts() -> None:
    async def run() -> None:
        async def one_request(request_id: str) -> None:
            async def call_next(request: Request) -> Response:
                await asyncio.sleep(0)
                assert structlog.contextvars.get_contextvars() == {"request_id": request_id}
                return Response()

            response = await request_id_middleware(make_request(request_id), call_next)
            assert response.headers["X-Request-ID"] == request_id
            assert structlog.contextvars.get_contextvars() == {}

        await asyncio.gather(one_request("first"), one_request("second"))

    asyncio.run(run())


async def send_request(method: str, path: str, client_id: str, body: bytes = b"", query: bytes = b"") -> list[dict]:
    messages = []
    response_finished = asyncio.Event()
    received = False

    async def receive() -> dict:
        nonlocal received
        if not received:
            received = True
            return {"type": "http.request", "body": body, "more_body": False}
        await response_finished.wait()
        return {"type": "http.disconnect"}

    async def send(message: dict) -> None:
        messages.append(message)
        if message["type"] == "http.response.body" and not message.get("more_body", False):
            response_finished.set()

    scope = {
        "type": "http",
        "asgi": {"version": "3.0"},
        "http_version": "1.1",
        "method": method,
        "scheme": "http",
        "path": path,
        "raw_path": path.encode("ascii"),
        "query_string": query,
        "headers": [(b"x-request-id", client_id.encode("ascii")), (b"content-type", b"application/json")],
        "server": ("test", 80),
        "client": ("test", 1234),
    }
    await asyncio.wait_for(app(scope, receive, send), timeout=5)
    return messages


@pytest.mark.parametrize("client_id", ["client-123", "token=secret"])
def test_request_id_reaches_device_log_and_404_response(client_id, monkeypatch, caplog) -> None:
    service = DeviceService(InMemoryDeviceRepository())
    monkeypatch.setitem(app.dependency_overrides, get_device_service, lambda: service)
    configure_logging()
    app_logger = logging.getLogger("app")
    app_logger.addHandler(caplog.handler)

    try:
        messages = asyncio.run(send_request("GET", "/devices/missing", client_id))
    finally:
        app_logger.removeHandler(caplog.handler)

    response = next(message for message in messages if message["type"] == "http.response.start")
    response_id = dict(response["headers"])[b"x-request-id"].decode("ascii")
    body = b"".join(message.get("body", b"") for message in messages)
    assert response["status"] == 404
    assert json.loads(body) == {"detail": "Device 'missing' was not found"}
    events = [json.loads(record.getMessage()) for record in caplog.records]
    assert [event["event"] for event in events] == ["device_request_failed", "request_completed"]
    event, completed = events
    assert event["level"] == "warning"
    assert event["error_type"] == "DeviceNotFoundError"
    assert event["device_id"] == safe_device_id("missing")
    assert event["request_id"] == response_id
    assert completed["request_id"] == response_id
    assert completed["status_code"] == 404
    assert completed["method"] == "GET"
    assert completed["path"] == "/devices/{device_id}"
    assert completed["duration_ms"] >= 0
    if client_id == "client-123":
        assert response_id == client_id
    else:
        assert re.fullmatch(r"[0-9a-f]{32}", response_id)
        assert client_id not in caplog.text


def test_workflow_events_use_middleware_request_ids(monkeypatch, caplog) -> None:
    repository = InMemoryDeviceRepository()
    service = DeviceService(repository)
    monkeypatch.setitem(app.dependency_overrides, get_device_service, lambda: service)
    configure_logging()
    app_logger = logging.getLogger("app")
    app_logger.addHandler(caplog.handler)
    registration = json.dumps({
        "device_id": "router-01",
        "name": "Main router",
        "device_type": "router",
        "ip_address": "192.168.1.10",
    }).encode("utf-8")

    try:
        created = asyncio.run(send_request("POST", "/devices", "register-123", registration))
        updated = asyncio.run(send_request("PATCH", "/devices/router-01/status", "status-456", b'{"status":"offline"}'))
    finally:
        app_logger.removeHandler(caplog.handler)

    assert next(message["status"] for message in created if message["type"] == "http.response.start") == 201
    assert next(message["status"] for message in updated if message["type"] == "http.response.start") == 200
    events = [json.loads(record.getMessage()) for record in caplog.records]
    assert [(event["event"], event["request_id"]) for event in events] == [
        ("device_registration_requested", "register-123"),
        ("device_registered", "register-123"),
        ("request_completed", "register-123"),
        ("device_status_changed", "status-456"),
        ("offline_alert_created", "status-456"),
        ("request_completed", "status-456"),
    ]
    assert len(repository.list_alerts()) == 1


def test_duplicate_registration_logs_one_warning_and_preserves_response(monkeypatch, caplog) -> None:
    service = DeviceService(InMemoryDeviceRepository())
    monkeypatch.setitem(app.dependency_overrides, get_device_service, lambda: service)
    configure_logging()
    app_logger = logging.getLogger("app")
    app_logger.addHandler(caplog.handler)
    registration = json.dumps({
        "device_id": "router-01",
        "name": "password-secret",
        "device_type": "router",
        "ip_address": "192.168.1.10",
    }).encode("utf-8")
    try:
        asyncio.run(send_request("POST", "/devices", "first", registration))
        caplog.clear()
        messages = asyncio.run(send_request("POST", "/devices", "duplicate", registration, b"token=query-secret"))
    finally:
        app_logger.removeHandler(caplog.handler)

    response = next(message for message in messages if message["type"] == "http.response.start")
    body = b"".join(message.get("body", b"") for message in messages)
    assert response["status"] == 409
    assert json.loads(body) == {"detail": "Device 'router-01' already exists"}
    events = [json.loads(record.getMessage()) for record in caplog.records]
    warnings = [event for event in events if event["level"] == "warning"]
    assert len(warnings) == 1
    assert warnings[0]["error_type"] == "DeviceAlreadyExistsError"
    assert warnings[0]["device_id"] == safe_device_id("router-01")
    assert warnings[0]["request_id"] == "duplicate"
    completions = [event for event in events if event["event"] == "request_completed"]
    assert len(completions) == 1
    assert completions[0]["path"] == "/devices"
    assert completions[0]["status_code"] == 409
    assert "secret" not in caplog.text


def test_unmatched_path_is_logged_without_query(caplog) -> None:
    configure_logging()
    app_logger = logging.getLogger("app")
    app_logger.addHandler(caplog.handler)
    try:
        messages = asyncio.run(send_request("GET", "/no-route", "unmatched", query=b"token=query-secret"))
    finally:
        app_logger.removeHandler(caplog.handler)

    assert next(message["status"] for message in messages if message["type"] == "http.response.start") == 404
    events = [json.loads(record.getMessage()) for record in caplog.records]
    assert len(events) == 1
    assert events[0]["event"] == "request_completed"
    assert events[0]["path"] == "/no-route"
    assert "query-secret" not in caplog.text


def test_unexpected_error_is_reraised_with_sanitized_trace(monkeypatch, caplog) -> None:
    service = DeviceService(InMemoryDeviceRepository())

    def fail_lookup(device_id: str):
        raise RuntimeError("password=exception-secret postgresql://user:password@db")

    monkeypatch.setattr(service, "get_device", fail_lookup)
    monkeypatch.setitem(app.dependency_overrides, get_device_service, lambda: service)
    configure_logging()
    app_logger = logging.getLogger("app")
    app_logger.addHandler(caplog.handler)
    try:
        with pytest.raises(RuntimeError, match="exception-secret"):
            asyncio.run(send_request("GET", "/devices/router-01", "failure-id", query=b"token=query-secret"))
    finally:
        app_logger.removeHandler(caplog.handler)

    events = [json.loads(record.getMessage()) for record in caplog.records]
    assert [event["event"] for event in events] == ["request_failed", "request_completed"]
    error, completed = events
    assert error["level"] == "error"
    assert error["error_type"] == "RuntimeError"
    assert error["request_id"] == "failure-id"
    assert any(frame["function"] == "fail_lookup" for frame in error["stack_trace"])
    assert completed["status_code"] == 500
    assert completed["path"] == "/devices/{device_id}"
    assert completed["request_id"] == "failure-id"
    assert "secret" not in caplog.text
    assert "postgresql://" not in caplog.text