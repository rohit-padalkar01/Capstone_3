from fastapi import Depends

from app.db.database import Session, get_session
from app.repositories.contracts import AnalyticsRepository, DeviceRepository
from app.repositories.sqlalchemy_analytics_repository import (
	SQLAlchemyAnalyticsRepository,
)
from app.repositories.sqlalchemy_device_repository import SQLAlchemyDeviceRepository
from app.services.analytics_service import AnalyticsService
from app.services.device_service import DeviceService


def get_device_repository(
	session: Session = Depends(get_session, scope="function"),
) -> DeviceRepository:
	return SQLAlchemyDeviceRepository(session)


def get_device_service(
	repository: DeviceRepository = Depends(get_device_repository),
) -> DeviceService:
	return DeviceService(repository)


def get_analytics_repository(
	session: Session = Depends(get_session, scope="function"),
) -> AnalyticsRepository:
	return SQLAlchemyAnalyticsRepository(session)


def get_analytics_service(
	repository: AnalyticsRepository = Depends(get_analytics_repository),
) -> AnalyticsService:
	return AnalyticsService(repository)
