import json
import logging
from datetime import datetime

import structlog

from app.logging_config import configure_logging


def test_logging_configuration_is_idempotent_and_preserves_uvicorn(monkeypatch) -> None:
    app_logger = logging.getLogger("app")
    root_logger = logging.getLogger()
    uvicorn_logger = logging.getLogger("uvicorn")
    uvicorn_handler = logging.NullHandler()
    monkeypatch.setattr(app_logger, "handlers", [])
    monkeypatch.setattr(app_logger, "level", logging.NOTSET)
    monkeypatch.setattr(app_logger, "propagate", True)
    monkeypatch.setattr(root_logger, "handlers", [])
    monkeypatch.setattr(uvicorn_logger, "handlers", [uvicorn_handler])

    configure_logging()
    handler = app_logger.handlers[0]
    configure_logging()

    assert app_logger.level == logging.INFO
    assert app_logger.handlers == [handler]
    assert app_logger.propagate is False
    assert uvicorn_logger.handlers == [uvicorn_handler]
    assert root_logger.handlers == []
    handler.close()


def test_logging_configuration_keeps_existing_root_handler(monkeypatch, capsys) -> None:
    app_logger = logging.getLogger("app")
    root_logger = logging.getLogger()
    root_handler = logging.NullHandler()
    monkeypatch.setattr(app_logger, "handlers", [])
    monkeypatch.setattr(app_logger, "level", logging.NOTSET)
    monkeypatch.setattr(app_logger, "propagate", True)
    monkeypatch.setattr(root_logger, "handlers", [root_handler])

    configure_logging()
    configure_logging()
    structlog.contextvars.bind_contextvars(request_id="request-01")
    try:
        structlog.get_logger("app.test").info("device_registered", device_id="abc123")
    finally:
        structlog.contextvars.clear_contextvars()

    assert app_logger.level == logging.INFO
    assert len(app_logger.handlers) == 1
    assert app_logger.propagate is False
    assert root_logger.handlers == [root_handler]
    lines = capsys.readouterr().err.splitlines()
    assert len(lines) == 1
    event = json.loads(lines[0])
    assert event["event"] == "device_registered"
    assert event["level"] == "info"
    assert event["device_id"] == "abc123"
    assert event["request_id"] == "request-01"
    assert datetime.fromisoformat(event["timestamp"]).utcoffset().total_seconds() == 0
    app_logger.handlers[0].close()


def test_json_logging_redacts_sensitive_fields(monkeypatch, capsys) -> None:
    app_logger = logging.getLogger("app")
    monkeypatch.setattr(app_logger, "handlers", [])
    monkeypatch.setattr(app_logger, "level", logging.NOTSET)
    monkeypatch.setattr(app_logger, "propagate", True)
    configure_logging()
    try:
        structlog.get_logger("app.test").info(
            "redaction_demo",
            token="DEMO-DO-NOT-USE",
            device_id="RTRTEST",
            PASSWORD="fake-password",
            Api_Key="fake-api-key",
            Authorization="fake-authorization",
            SeCrEt="fake-secret",
            token_hint="safe-value",
        )
        lines = capsys.readouterr().err.splitlines()
        assert len(lines) == 1
        event = json.loads(lines[0])
        assert event["device_id"] == "RTRTEST"
        assert event["token_hint"] == "safe-value"
        for key in ("token", "PASSWORD", "Api_Key", "Authorization", "SeCrEt"):
            assert event[key] == "***"
        assert "DEMO-DO-NOT-USE" not in lines[0]
    finally:
        app_logger.handlers[0].close()