import structlog

from app.models import DeviceAnalytics
from app.repositories.contracts import AnalyticsRepository


logger = structlog.get_logger(__name__)


class AnalyticsService:
	def __init__(self, repository: AnalyticsRepository) -> None:
		self._repository = repository

	def get_device_analytics(self) -> DeviceAnalytics:
		analytics = self._repository.get_device_analytics()
		logger.info(
			"device_analytics_generated",
			total_devices=analytics.devices.total,
			total_alerts=analytics.total_alerts,
		)
		return analytics
