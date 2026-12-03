from datetime import timezone

from sqlalchemy import Select, and_, case, func, or_, select
from sqlalchemy.orm import Session, aliased

from app.db.models import AlertRow, DeviceRow
from app.models import (
	AttentionDevice,
	DeviceAlertCount,
	DeviceAnalytics,
	DeviceTotals,
	DeviceTypeStatusCount,
	LatestDeviceAlert,
)

REPEATED_ALERT_THRESHOLD = 2
LATEST_ALERTS_LIMIT = 10


def totals_query() -> Select:
	# COUNT with conditional aggregation; SUM over no rows is NULL, so coalesce.
	return select(
		func.count(DeviceRow.device_id),
		func.coalesce(func.sum(case((DeviceRow.status == "online", 1), else_=0)), 0),
		func.coalesce(func.sum(case((DeviceRow.status == "offline", 1), else_=0)), 0),
	)


def type_status_query() -> Select:
	# GROUP BY on two columns with a deterministic ORDER BY.
	return (
		select(DeviceRow.device_type, DeviceRow.status, func.count(DeviceRow.device_id))
		.group_by(DeviceRow.device_type, DeviceRow.status)
		.order_by(DeviceRow.device_type, DeviceRow.status)
	)


def alert_counts_query() -> Select:
	# LEFT OUTER JOIN keeps devices that have no alerts (count 0).
	alert_count = func.count(AlertRow.id)
	return (
		select(DeviceRow.device_id, DeviceRow.name, alert_count)
		.select_from(DeviceRow)
		.outerjoin(AlertRow, AlertRow.device_id == DeviceRow.device_id)
		.group_by(DeviceRow.device_id, DeviceRow.name)
		.order_by(alert_count.desc(), DeviceRow.device_id)
	)


def repeated_alerts_query() -> Select:
	# INNER JOIN + GROUP BY + HAVING: only devices with repeated alerts.
	alert_count = func.count(AlertRow.id)
	return (
		select(DeviceRow.device_id, DeviceRow.name, alert_count)
		.join(AlertRow, AlertRow.device_id == DeviceRow.device_id)
		.group_by(DeviceRow.device_id, DeviceRow.name)
		.having(alert_count >= REPEATED_ALERT_THRESHOLD)
		.order_by(alert_count.desc(), DeviceRow.device_id)
	)


def attention_query() -> Select:
	# OR/AND conditions: offline devices, or devices with repeated alerts.
	alert_count = func.count(AlertRow.id)
	return (
		select(DeviceRow.device_id, DeviceRow.name, DeviceRow.status, alert_count)
		.select_from(DeviceRow)
		.outerjoin(AlertRow, AlertRow.device_id == DeviceRow.device_id)
		.group_by(DeviceRow.device_id, DeviceRow.name, DeviceRow.status)
		.having(
			or_(
				DeviceRow.status == "offline",
				and_(alert_count >= REPEATED_ALERT_THRESHOLD, DeviceRow.status == "online"),
			)
		)
		.order_by(alert_count.desc(), DeviceRow.device_id)
	)


def latest_alerts_query() -> Select:
	# Correlated subquery picks each device's newest alert (id breaks timestamp ties).
	newer = aliased(AlertRow)
	latest_id = (
		select(newer.id)
		.where(newer.device_id == AlertRow.device_id)
		.order_by(newer.timestamp.desc(), newer.id.desc())
		.limit(1)
		.correlate(AlertRow)
		.scalar_subquery()
	)
	return (
		select(AlertRow.device_id, DeviceRow.name, AlertRow.message, AlertRow.timestamp)
		.join(DeviceRow, DeviceRow.device_id == AlertRow.device_id)
		.where(AlertRow.id == latest_id)
		.order_by(AlertRow.timestamp.desc(), AlertRow.id.desc())
		.limit(LATEST_ALERTS_LIMIT)
	)


def total_alerts_query() -> Select:
	return select(func.count(AlertRow.id))


class SQLAlchemyAnalyticsRepository:
	def __init__(self, session: Session) -> None:
		self._session = session

	def get_device_analytics(self) -> DeviceAnalytics:
		total, online, offline = self._session.execute(totals_query()).one()
		return DeviceAnalytics(
			devices=DeviceTotals(total=total, online=online, offline=offline),
			by_type_and_status=[
				DeviceTypeStatusCount(device_type=t, status=s, count=c)
				for t, s, c in self._session.execute(type_status_query())
			],
			total_alerts=self._session.scalar(total_alerts_query()) or 0,
			alert_counts_per_device=[
				DeviceAlertCount(device_id=i, name=n, alert_count=c)
				for i, n, c in self._session.execute(alert_counts_query())
			],
			repeated_alert_devices=[
				DeviceAlertCount(device_id=i, name=n, alert_count=c)
				for i, n, c in self._session.execute(repeated_alerts_query())
			],
			attention_devices=[
				AttentionDevice(device_id=i, name=n, status=s, alert_count=c)
				for i, n, s, c in self._session.execute(attention_query())
			],
			latest_alerts=[
				LatestDeviceAlert(
					device_id=i,
					device_name=n,
					message=m,
					timestamp=ts.replace(tzinfo=timezone.utc)
					if ts.tzinfo is None
					else ts.astimezone(timezone.utc),
				)
				for i, n, m, ts in self._session.execute(latest_alerts_query())
			],
		)
