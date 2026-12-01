import pytest
from sqlalchemy.orm import Session

from app.models import DeviceCreate, DeviceStatus, DeviceType
from app.repositories.sqlalchemy_device_repository import SQLAlchemyDeviceRepository
from app.services.device_service import (
	DeviceAlreadyExistsError,
	DeviceNotFoundError,
	DeviceService,
)


def make_device(
	device_id: str,
	device_type: DeviceType = "router",
	status: DeviceStatus = "online",
) -> DeviceCreate:
	return DeviceCreate(
		device_id=device_id,
		name=f"{device_id} device",
		device_type=device_type,
		ip_address="192.168.10.10",
		status=status,
	)


def test_service_create_read_update_and_summary(sqlite_session) -> None:
	service = DeviceService(SQLAlchemyDeviceRepository(sqlite_session))
	router = service.register(make_device("router-01"))
	switch = service.register(make_device("switch-01", "switch", "offline"))

	assert service.get_device("router-01") == router
	assert {device.device_id for device in service.list()} == {"router-01", "switch-01"}
	assert service.update_status("switch-01", "online").status == "online"

	summary = service.get_device_summary()
	assert summary.total_devices == 2
	assert summary.online_count == 2
	assert summary.offline_count == 0
	assert summary.device_types == ["router", "switch"]


def test_duplicate_registration_and_missing_device_errors(sqlite_session) -> None:
	service = DeviceService(SQLAlchemyDeviceRepository(sqlite_session))
	service.register(make_device("router-01"))

	with pytest.raises(DeviceAlreadyExistsError):
		service.register(make_device("router-01"))
	with pytest.raises(DeviceNotFoundError):
		service.get_device("missing-device")
	with pytest.raises(DeviceNotFoundError):
		service.update_status("missing-device", "offline")


def test_online_to_offline_creates_only_one_alert(sqlite_session) -> None:
	repository = SQLAlchemyDeviceRepository(sqlite_session)
	service = DeviceService(repository)
	service.register(make_device("router-01"))

	assert service.update_status("router-01", "offline").status == "offline"
	assert service.update_status("router-01", "offline").status == "offline"

	alerts = repository.list_alerts()
	assert len(alerts) == 1
	assert alerts[0].device_id == "router-01"
	assert "went offline" in alerts[0].message
	assert alerts[0].timestamp.utcoffset().total_seconds() == 0


def test_device_and_alert_persist_across_sessions(sqlite_session, sqlite_engine) -> None:
	service = DeviceService(SQLAlchemyDeviceRepository(sqlite_session))
	service.register(make_device("router-01"))
	service.update_status("router-01", "offline")
	sqlite_session.commit()

	with Session(sqlite_engine) as verification_session:
		verification_repository = SQLAlchemyDeviceRepository(verification_session)
		persisted_device = verification_repository.get_device("router-01")
		persisted_alerts = verification_repository.list_alerts()

	assert persisted_device is not None
	assert persisted_device.status == "offline"
	assert len(persisted_alerts) == 1
	assert persisted_alerts[0].device_id == "router-01"