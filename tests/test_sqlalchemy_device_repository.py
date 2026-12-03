from datetime import datetime, timezone

import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from app.db import database
from app.db.models import AlertRow, DeviceRow
from app.models import AlertResponse, DeviceResponse, StatusUpdate
from app.repositories.sqlalchemy_device_repository import SQLAlchemyDeviceRepository
from app.services.device_service import DeviceService

def test_repository_methods_match_contract_without_committing(
	sqlite_session, monkeypatch
) -> None:
	repository = SQLAlchemyDeviceRepository(sqlite_session)
	monkeypatch.setattr(
		sqlite_session,
		"commit",
		lambda: pytest.fail("repository methods must not commit"),
	)
	device = DeviceResponse(
		device_id="router-01",
		name="Main router",
		device_type="router",
		ip_address="192.168.1.10",
		status="online",
	)

	assert repository.add_device(device) == device
	assert repository.get_device("router-01") == device
	assert repository.list_devices() == [device]
	assert repository.get_device("missing-device") is None

	offline_device = device.model_copy(update={"status": "offline"})
	assert repository.update_status("router-01", StatusUpdate(status="offline")) == offline_device
	assert repository.update_status("router-01", "online") == device
	assert repository.update_status("missing-device", "offline") is None

	alert = AlertResponse(
		device_id="router-01",
		message="Device router-01 went offline.",
		timestamp=datetime(2026, 12, 1, tzinfo=timezone.utc),
	)
	assert repository.save_alert(alert) == alert
	assert repository.list_alerts() == [alert]


def test_status_and_alert_changes_rollback_together_through_session_dependency(
	sqlite_engine, monkeypatch
) -> None:
	monkeypatch.setattr(
		database,
		"SessionLocal",
		sessionmaker(bind=sqlite_engine, autoflush=False, autocommit=False),
	)

	with Session(sqlite_engine) as setup_session:
		setup_session.add(
			DeviceRow(
				device_id="router-01",
				name="Main router",
				device_type="router",
				ip_address="192.168.1.10",
				status="online",
			)
		)
		setup_session.commit()

	session_dependency = database.get_session()
	session = next(session_dependency)
	repository = SQLAlchemyDeviceRepository(session)
	service = DeviceService(repository)

	assert service.update_status("router-01", "offline").status == "offline"
	session.flush()
	assert len(repository.list_alerts()) == 1

	with pytest.raises(RuntimeError, match="abort request transaction"):
		session_dependency.throw(RuntimeError("abort request transaction"))

	with Session(sqlite_engine) as verification_session:
		stored_device = verification_session.get(DeviceRow, "router-01")
		stored_alerts = verification_session.scalars(select(AlertRow)).all()

	assert stored_device is not None
	assert stored_device.status == "online"
	assert stored_alerts == []

def test_add_duplicate_device_raises_already_exists(sqlite_session) -> None:
    from app.services.device_service import DeviceAlreadyExistsError

    repository = SQLAlchemyDeviceRepository(sqlite_session)
    device = DeviceResponse(
        device_id="dup", name="Dup", device_type="router", ip_address="10.0.0.1", status="online"
    )
    repository.add_device(device)

    with pytest.raises(DeviceAlreadyExistsError):
        repository.add_device(device)
    assert len(repository.list_devices()) == 1
