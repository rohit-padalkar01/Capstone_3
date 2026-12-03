import asyncio
from inspect import signature

import pytest
from sqlalchemy import create_engine, inspect

from app import main
from app.db import database
from app.db.models import AlertRow, DeviceRow
from app.dependencies import get_device_repository
from app.main import app


class SessionRecorder:
	def __init__(self) -> None:
		self.events: list[str] = []

	def commit(self) -> None:
		self.events.append("commit")

	def rollback(self) -> None:
		self.events.append("rollback")

	def close(self) -> None:
		self.events.append("close")


def test_get_session_commits_and_closes(monkeypatch) -> None:
	session = SessionRecorder()
	monkeypatch.setattr(database, "SessionLocal", lambda: session)
	dependency = database.get_session()

	assert next(dependency) is session
	with pytest.raises(StopIteration):
		next(dependency)

	assert session.events == ["commit", "close"]


def test_get_session_rolls_back_and_closes_on_exception(monkeypatch) -> None:
	session = SessionRecorder()
	monkeypatch.setattr(database, "SessionLocal", lambda: session)
	dependency = database.get_session()
	next(dependency)

	with pytest.raises(RuntimeError, match="request failed"):
		dependency.throw(RuntimeError("request failed"))

	assert session.events == ["rollback", "close"]


def test_database_models_register_expected_columns() -> None:
	assert list(DeviceRow.__table__.columns.keys()) == [
		"device_id",
		"name",
		"device_type",
		"ip_address",
		"status",
	]
	assert list(AlertRow.__table__.columns.keys()) == [
		"id",
		"device_id",
		"message",
		"timestamp",
	]


def test_startup_creates_tables_and_registers_function_scoped_session(
	monkeypatch, tmp_path
) -> None:
	test_engine = create_engine(f"sqlite:///{tmp_path / 'startup.db'}")
	monkeypatch.setattr(main, "engine", test_engine)

	async def run_lifespan() -> None:
		async with app.router.lifespan_context(app):
			pass

	asyncio.run(run_lifespan())

	assert set(inspect(test_engine).get_table_names()) == {"devices", "alerts"}
	session_dependency = signature(get_device_repository).parameters["session"].default
	assert session_dependency.dependency is database.get_session
	assert session_dependency.scope == "function"
	assert not hasattr(app.state, "device_repository")
	test_engine.dispose()

def test_seed_devices_is_idempotent(sqlite_engine) -> None:
    import sys
    from pathlib import Path

    from sqlalchemy.orm import sessionmaker

    sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))
    from seed_devices import SEED_DEVICES, seed_devices

    from app.db.models import DeviceRow

    factory = sessionmaker(bind=sqlite_engine)
    with factory() as session:
        session.add(
            DeviceRow(device_id="x", name="Other", device_type="server", ip_address="1.1.1.1", status="online")
        )
        session.commit()
        assert seed_devices(session) == (15, 0)
        assert seed_devices(session) == (0, 15)
        assert session.query(DeviceRow).count() == 16
        assert session.get(DeviceRow, "backup-server-03").status == "offline"
    assert len(SEED_DEVICES) == 15
