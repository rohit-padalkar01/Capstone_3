import json
import logging

import pytest
import structlog

from app.logging_config import configure_logging, safe_device_id
from app.models import DeviceCreate
from app.repositories.device_repository import InMemoryDeviceRepository
from app.routes.devices import register_device
from app.services.device_service import (
    DeviceAlreadyExistsError,
    DeviceNotFoundError,
    DeviceService,
)


@pytest.fixture
def service_and_repository() -> tuple[DeviceService, InMemoryDeviceRepository]:
    repository = InMemoryDeviceRepository()
    return DeviceService(repository), repository


def make_device(device_id: str = "router-01", status: str = "online") -> DeviceCreate:
    return DeviceCreate(
        device_id=device_id,
        name="Main router",
        device_type="router",
        ip_address="192.168.1.10",
        status=status,
    )


def test_registration(service_and_repository) -> None:
    service, _ = service_and_repository

    device = service.register(make_device())

    assert device.device_id == "router-01"
    assert device.status == "online"
    assert service.get("router-01") == device
    assert service.list() == [device]


def test_registration_logs_only_safe_device_id(service_and_repository, caplog) -> None:
    service, _ = service_and_repository
    device_id = "token=secret\nforged log entry"

    configure_logging()
    app_logger = logging.getLogger("app")
    app_logger.addHandler(caplog.handler)
    try:
        service.register(make_device(device_id))
    finally:
        app_logger.removeHandler(caplog.handler)

    assert len(caplog.records) == 1
    event = json.loads(caplog.records[0].getMessage())
    assert event["event"] == "device_registered"
    assert event["level"] == "info"
    assert event["device_id"] == safe_device_id(device_id)
    assert "timestamp" in event
    assert device_id not in caplog.text
    assert "secret" not in caplog.text
    assert "Main router" not in caplog.text


def test_missing_device_does_not_log_in_service(service_and_repository, caplog) -> None:
    service, _ = service_and_repository
    device_id = "password=secret\nforged log entry"

    configure_logging()
    app_logger = logging.getLogger("app")
    app_logger.addHandler(caplog.handler)
    try:
        with pytest.raises(DeviceNotFoundError):
            service.get(device_id)
    finally:
        app_logger.removeHandler(caplog.handler)

    assert caplog.records == []


def test_empty_device_summary(service_and_repository) -> None:
    service, _ = service_and_repository

    summary = service.get_device_summary()

    assert summary.total_devices == 0
    assert summary.online_count == 0
    assert summary.offline_count == 0
    assert summary.device_types == []


def test_device_summary_counts_statuses_and_sorts_unique_device_types(service_and_repository) -> None:
    service, _ = service_and_repository
    service.register(make_device("router-01", "online"))
    service.register(
        DeviceCreate(
            device_id="switch-01",
            name="Core switch",
            device_type="switch",
            ip_address="192.168.1.11",
            status="offline",
        )
    )
    service.register(
        DeviceCreate(
            device_id="router-02",
            name="Backup router",
            device_type="router",
            ip_address="192.168.1.12",
            status="offline",
        )
    )

    summary = service.get_device_summary()

    assert summary.total_devices == 3
    assert summary.online_count == 1
    assert summary.offline_count == 2
    assert summary.device_types == ["router", "switch"]


def test_duplicate_registration_raises_device_already_exists(service_and_repository) -> None:
    service, _ = service_and_repository
    service.register(make_device())

    with pytest.raises(DeviceAlreadyExistsError):
        service.register(make_device())


def test_duplicate_registration_does_not_log_success(service_and_repository, caplog) -> None:
    service, _ = service_and_repository
    service.register(make_device())
    caplog.clear()

    configure_logging()
    app_logger = logging.getLogger("app")
    app_logger.addHandler(caplog.handler)
    try:
        with pytest.raises(DeviceAlreadyExistsError):
            service.register(make_device())
    finally:
        app_logger.removeHandler(caplog.handler)

    assert caplog.records == []


def test_get_missing_device_raises_device_not_found(service_and_repository) -> None:
    service, _ = service_and_repository

    with pytest.raises(DeviceNotFoundError):
        service.get("missing-device")


def test_updating_missing_device_raises_device_not_found(service_and_repository) -> None:
    service, _ = service_and_repository

    with pytest.raises(DeviceNotFoundError):
        service.update_status("missing-device", "offline")


def test_initial_offline_registration_does_not_create_alert(service_and_repository) -> None:
    service, repository = service_and_repository

    service.register(make_device(status="offline"))

    assert repository.list_alerts() == []


def test_online_to_offline_creates_one_alert(service_and_repository) -> None:
    service, repository = service_and_repository
    service.register(make_device())

    updated_device = service.update_status("router-01", "offline")

    alerts = repository.list_alerts()
    assert updated_device.status == "offline"
    assert len(alerts) == 1
    assert alerts[0].device_id == "router-01"
    assert "went offline" in alerts[0].message
    assert alerts[0].timestamp.utcoffset().total_seconds() == 0


def test_repeated_offline_update_does_not_create_another_alert(service_and_repository) -> None:
    service, repository = service_and_repository
    service.register(make_device())
    service.update_status("router-01", "offline")

    service.update_status("router-01", "offline")

    assert len(repository.list_alerts()) == 1


def test_workflow_logs_each_event_once_with_request_context(service_and_repository, caplog) -> None:
    service, repository = service_and_repository
    device_id = "token=secret\nforged log entry"
    configure_logging()
    app_logger = logging.getLogger("app")
    app_logger.addHandler(caplog.handler)
    structlog.contextvars.bind_contextvars(request_id="request-123")
    try:
        register_device(make_device(device_id), service)
        service.update_status(device_id, "offline")
        service.update_status(device_id, "offline")
        service.update_status(device_id, "online")
    finally:
        structlog.contextvars.clear_contextvars()
        app_logger.removeHandler(caplog.handler)

    events = [json.loads(record.getMessage()) for record in caplog.records]
    assert [event["event"] for event in events] == [
        "device_registration_requested",
        "device_registered",
        "device_status_changed",
        "offline_alert_created",
        "device_status_changed",
    ]
    assert all(event["device_id"] == safe_device_id(device_id) for event in events)
    assert all(event["request_id"] == "request-123" for event in events)
    assert "secret" not in caplog.text
    assert len(repository.list_alerts()) == 1


def test_alert_failure_does_not_log_alert_created(service_and_repository, caplog, monkeypatch) -> None:
    service, repository = service_and_repository
    service.register(make_device())
    caplog.clear()
    configure_logging()
    app_logger = logging.getLogger("app")
    app_logger.addHandler(caplog.handler)

    def fail_save(alert) -> None:
        raise RuntimeError("failed to save alert")

    monkeypatch.setattr(repository, "save_alert", fail_save)
    try:
        with pytest.raises(RuntimeError, match="failed to save alert"):
            service.update_status("router-01", "offline")
    finally:
        app_logger.removeHandler(caplog.handler)

    events = [json.loads(record.getMessage())["event"] for record in caplog.records]
    assert events == ["device_status_changed"]
