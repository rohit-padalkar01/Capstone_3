from fastapi import APIRouter, Depends

from app.dependencies import get_analytics_service
from app.models import DeviceAnalytics
from app.services.analytics_service import AnalyticsService


router = APIRouter(prefix="/analytics", tags=["analytics"])


@router.get("/devices", response_model=DeviceAnalytics)
def get_device_analytics(
	service: AnalyticsService = Depends(get_analytics_service),
) -> DeviceAnalytics:
	return service.get_device_analytics()
