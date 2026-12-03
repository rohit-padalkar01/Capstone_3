"""Idempotently seed the 15 demo devices into the NetPulse SQLite database.

Run from the Capstone_3 directory: python scripts/seed_devices.py
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from sqlalchemy import select  # noqa: E402
from sqlalchemy.orm import Session  # noqa: E402

from app.db.database import Base, SessionLocal, engine  # noqa: E402
from app.db.models import DeviceRow  # noqa: E402
from app.models import DeviceCreate  # noqa: E402
from app.repositories.sqlalchemy_device_repository import (  # noqa: E402
	SQLAlchemyDeviceRepository,
)
from app.services.device_service import DeviceService  # noqa: E402

# (name, device_type, ip_address, status); device_id is derived from the name.
SEED_DEVICES = [
	("Cisco-Core-Router-01", "router", "192.168.60.11", "online"),
	("Branch-Router-02", "router", "192.168.60.12", "offline"),
	("Office-Router-03", "router", "192.168.60.13", "online"),
	("Edge-Router-04", "router", "192.168.60.14", "online"),
	("Lab-Router-05", "router", "192.168.60.15", "offline"),
	("Cisco-Edge-Switch-01", "switch", "10.20.60.21", "online"),
	("Floor-Switch-02", "switch", "10.20.60.22", "online"),
	("Branch-Switch-03", "switch", "10.20.60.23", "offline"),
	("Lab-Switch-04", "switch", "10.20.60.24", "online"),
	("Access-Switch-05", "switch", "10.20.60.25", "online"),
	("App-Server-01", "server", "172.16.60.31", "online"),
	("Database-Server-02", "server", "172.16.60.32", "online"),
	("Backup-Server-03", "server", "172.16.60.33", "offline"),
	("File-Server-04", "server", "172.16.60.34", "online"),
	("Monitoring-Server-05", "server", "172.16.60.35", "online"),
]


def seed_devices(session: Session) -> tuple[int, int]:
	"""Insert missing demo devices; return (inserted, skipped)."""
	service = DeviceService(SQLAlchemyDeviceRepository(session))
	inserted = skipped = 0
	for name, device_type, ip_address, status in SEED_DEVICES:
		device_id = name.lower()
		exists = session.scalar(
			select(DeviceRow.device_id).where(
				(DeviceRow.device_id == device_id)
				| (DeviceRow.name == name)
				| (DeviceRow.ip_address == ip_address)
			)
		)
		if exists is not None:
			skipped += 1
			continue
		service.register(
			DeviceCreate(
				device_id=device_id,
				name=name,
				device_type=device_type,
				ip_address=ip_address,
				status=status,
			)
		)
		session.flush()
		inserted += 1
	session.commit()
	return inserted, skipped


def main() -> None:
	Base.metadata.create_all(engine)
	with SessionLocal() as session:
		inserted, skipped = seed_devices(session)
	print(f"Seed complete: inserted={inserted}, skipped={skipped}")


if __name__ == "__main__":
	main()
