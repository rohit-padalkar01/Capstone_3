from pathlib import Path
from tempfile import TemporaryDirectory

from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from app.db.database import Base
from app.db.models import DeviceRow


def main() -> None:
	with TemporaryDirectory(prefix="netpulse-crud-") as temporary_directory:
		database_path = Path(temporary_directory) / "crud-demo.db"
		engine = create_engine(
			f"sqlite:///{database_path}",
			connect_args={"check_same_thread": False},
		)
		Base.metadata.create_all(bind=engine)

		try:
			with Session(engine) as session:
				device = DeviceRow(
					device_id="crud-demo-router",
					name="CRUD demo router",
					device_type="router",
					ip_address="192.168.10.10",
					status="online",
				)
				session.add(device)
				session.commit()
				print(f"Create: registered {device.device_id} as {device.status}.")

				device = session.get(DeviceRow, "crud-demo-router")
				print(f"Read: found {device.device_id} with status {device.status}.")

				device.status = "offline"
				session.commit()
				print(f"Update: changed {device.device_id} to {device.status}.")

				session.delete(device)
				session.commit()
				print(f"Delete: removed {device.device_id} from the temporary database.")
		finally:
			engine.dispose()


if __name__ == "__main__":
	main()