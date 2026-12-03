"""Seed or remove clearly marked DEMO alerts in the NetPulse SQLite database.

Run from the Capstone_3 directory:
    python scripts/seed_demo_alerts.py            # insert missing demo alerts
    python scripts/seed_demo_alerts.py --cleanup  # delete only demo alerts

Demo alerts are identified by the "[DEMO] " message prefix. Seeding is idempotent
(an alert is skipped when the same device_id + message already exists) and never
touches devices or non-demo alerts. A backup of the database file is written to
backups/ before any run that changes data.
"""
import argparse
import sqlite3
import sys
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from sqlalchemy import delete, select  # noqa: E402
from sqlalchemy.engine import make_url  # noqa: E402
from sqlalchemy.orm import Session  # noqa: E402

from app.db.database import Base, SessionLocal, engine  # noqa: E402
from app.db.models import AlertRow, DeviceRow  # noqa: E402

DEMO_PREFIX = "[DEMO] "

# (device_id, message, naive-UTC timestamp, matching how the app stores alerts)
DEMO_ALERTS = [
	("app-server-01", "High CPU usage", datetime(2026, 12, 3, 6, 0, 0)),
	("app-server-01", "Disk space low", datetime(2026, 12, 3, 6, 20, 0)),
	("app-server-01", "Service restarted", datetime(2026, 12, 3, 6, 40, 0)),
	("lab-router-05", "Interface flapping", datetime(2026, 12, 3, 5, 30, 0)),
	("lab-router-05", "Link down", datetime(2026, 12, 3, 6, 10, 0)),
	("branch-switch-03", "Port security violation", datetime(2026, 12, 3, 5, 50, 0)),
	("database-server-02", "Replication lag", datetime(2026, 12, 3, 6, 30, 0)),
]


def backup_database(db_file: Path, backup_dir: Path) -> Path:
	backup_dir.mkdir(parents=True, exist_ok=True)
	stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")
	target = backup_dir / f"{db_file.stem}-{stamp}{db_file.suffix}"
	source = sqlite3.connect(db_file)
	dest = sqlite3.connect(target)
	try:
		source.backup(dest)
	finally:
		dest.close()
		source.close()
	return target


def seed_demo_alerts(session: Session) -> tuple[int, int, int]:
	"""Insert missing demo alerts; return (inserted, skipped, missing_device)."""
	known_devices = set(session.scalars(select(DeviceRow.device_id)))
	inserted = skipped = missing = 0
	for device_id, message, timestamp in DEMO_ALERTS:
		if device_id not in known_devices:
			missing += 1
			continue
		full_message = DEMO_PREFIX + message
		exists = session.scalar(
			select(AlertRow.id).where(
				AlertRow.device_id == device_id, AlertRow.message == full_message
			)
		)
		if exists is not None:
			skipped += 1
			continue
		session.add(AlertRow(device_id=device_id, message=full_message, timestamp=timestamp))
		inserted += 1
	session.commit()
	return inserted, skipped, missing


def cleanup_demo_alerts(session: Session) -> int:
	"""Delete only alerts carrying the demo prefix; return the number removed."""
	result = session.execute(
		delete(AlertRow).where(AlertRow.message.startswith(DEMO_PREFIX, autoescape=True))
	)
	session.commit()
	return result.rowcount


def main() -> None:
	parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
	parser.add_argument("--cleanup", action="store_true", help="remove demo alerts only")
	args = parser.parse_args()

	Base.metadata.create_all(engine)
	db_path = make_url(str(engine.url)).database
	if db_path:
		backup = backup_database(Path(db_path), Path(__file__).resolve().parent.parent / "backups")
		print(f"Backup written: {backup}")

	with SessionLocal() as session:
		if args.cleanup:
			print(f"Cleanup complete: removed={cleanup_demo_alerts(session)}")
			return
		inserted, skipped, missing = seed_demo_alerts(session)
		ids = list(
			session.scalars(
				select(AlertRow.id)
				.where(AlertRow.message.startswith(DEMO_PREFIX, autoescape=True))
				.order_by(AlertRow.id)
			)
		)
	print(f"Seed complete: inserted={inserted}, skipped={skipped}, missing_device={missing}")
	print(f"Demo alert IDs: {ids}")


if __name__ == "__main__":
	main()
