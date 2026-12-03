import logging
from datetime import datetime, timezone

import pytest
from sqlalchemy import text
from sqlalchemy.orm import Session, sessionmaker
from fastapi.testclient import TestClient

import app.main as main
from app.db.database import get_session
from app.db.models import AlertRow, DeviceRow
from app.repositories import sqlalchemy_analytics_repository as queries
from app.repositories.sqlalchemy_analytics_repository import SQLAlchemyAnalyticsRepository


def device(device_id, kind, status):
    return DeviceRow(
        device_id=device_id, name=f"Name {device_id}", device_type=kind,
        ip_address="10.0.0.1", status=status,
    )


def alert(device_id, minute, message="down"):
    return AlertRow(
        device_id=device_id, message=f"{message} {minute}",
        timestamp=datetime(2026, 1, 1, 12, minute),
    )


@pytest.fixture
def seeded(sqlite_session: Session) -> Session:
    sqlite_session.add_all([
        device("r1", "router", "offline"),
        device("r2", "router", "online"),
        device("s1", "switch", "online"),
        device("s2", "switch", "online"),
        device("v1", "server", "offline"),
    ])
    sqlite_session.add_all([
        alert("r1", 1), alert("r1", 5), alert("r1", 3),
        alert("s1", 2), alert("s1", 4), alert("s1", 4, "tie"),
        alert("v1", 9),
        alert("ghost", 7),
    ])
    sqlite_session.commit()
    return sqlite_session


def test_grouped_totals(seeded) -> None:
    result = SQLAlchemyAnalyticsRepository(seeded).get_device_analytics()

    assert result.devices.model_dump() == {"total": 5, "online": 3, "offline": 2}
    assert [(g.device_type, g.status, g.count) for g in result.by_type_and_status] == [
        ("router", "offline", 1), ("router", "online", 1),
        ("server", "offline", 1), ("switch", "online", 2),
    ]
    assert result.total_alerts == 8


def test_left_join_keeps_devices_without_alerts(seeded) -> None:
    result = SQLAlchemyAnalyticsRepository(seeded).get_device_analytics()

    assert [(d.device_id, d.alert_count) for d in result.alert_counts_per_device] == [
        ("r1", 3), ("s1", 3), ("v1", 1), ("r2", 0), ("s2", 0),
    ]


def test_inner_join_having_repeated_alerts(seeded) -> None:
    result = SQLAlchemyAnalyticsRepository(seeded).get_device_analytics()

    assert [(d.device_id, d.alert_count) for d in result.repeated_alert_devices] == [
        ("r1", 3), ("s1", 3),
    ]


def test_attention_devices_use_or_and_conditions(seeded) -> None:
    result = SQLAlchemyAnalyticsRepository(seeded).get_device_analytics()

    assert [(d.device_id, d.status, d.alert_count) for d in result.attention_devices] == [
        ("r1", "offline", 3), ("s1", "online", 3), ("v1", "offline", 1),
    ]


def test_latest_alert_per_device_uses_id_to_break_timestamp_ties(seeded) -> None:
    result = SQLAlchemyAnalyticsRepository(seeded).get_device_analytics()

    assert [(a.device_id, a.message) for a in result.latest_alerts] == [
        ("v1", "down 9"), ("r1", "down 5"), ("s1", "tie 4"),
    ]
    assert result.latest_alerts[0].timestamp == datetime(2026, 1, 1, 12, 9, tzinfo=timezone.utc)
    assert all(a.device_id != "ghost" for a in result.latest_alerts)


def test_empty_database(sqlite_session) -> None:
    result = SQLAlchemyAnalyticsRepository(sqlite_session).get_device_analytics()

    assert result.model_dump(mode="json") == {
        "devices": {"total": 0, "online": 0, "offline": 0},
        "by_type_and_status": [],
        "total_alerts": 0,
        "alert_counts_per_device": [],
        "repeated_alert_devices": [],
        "attention_devices": [],
        "latest_alerts": [],
    }


def test_analytics_is_read_only(seeded) -> None:
    before = (seeded.query(DeviceRow).count(), seeded.query(AlertRow).count())
    SQLAlchemyAnalyticsRepository(seeded).get_device_analytics()
    assert not seeded.new and not seeded.dirty and not seeded.deleted
    assert (seeded.query(DeviceRow).count(), seeded.query(AlertRow).count()) == before


@pytest.mark.parametrize(
    "build", [queries.alert_counts_query, queries.repeated_alerts_query, queries.latest_alerts_query]
)
def test_alert_queries_search_the_alert_index(seeded, build) -> None:
    sql = str(build().compile(seeded.get_bind(), compile_kwargs={"literal_binds": True}))
    plan = " ".join(row[3] for row in seeded.execute(text("EXPLAIN QUERY PLAN " + sql)))

    assert "ix_alerts_device_id_timestamp" in plan


def test_analytics_endpoint(sqlite_engine, monkeypatch) -> None:
    factory = sessionmaker(bind=sqlite_engine, autoflush=False, autocommit=False)
    with factory() as session:
        session.add_all([device("r1", "router", "offline"), device("s1", "switch", "online"), alert("r1", 1), alert("r1", 2)])
        session.commit()

    def override():
        session = factory()
        try:
            yield session
            session.commit()
        finally:
            session.close()

    monkeypatch.setattr(main, "engine", sqlite_engine)
    monkeypatch.setattr(logging.getLogger("app"), "handlers", [])
    main.app.dependency_overrides[get_session] = override
    try:
        with TestClient(main.app) as client:
            response = client.get("/analytics/devices", headers={"X-Request-ID": "trace-1"})
            body = response.json()
            assert response.status_code == 200
            assert response.headers["X-Request-ID"] == "trace-1"
            assert body["devices"] == {"total": 2, "online": 1, "offline": 1}
            assert body["total_alerts"] == 2
            assert body["repeated_alert_devices"] == [
                {"device_id": "r1", "name": "Name r1", "alert_count": 2}
            ]
            assert body["latest_alerts"][0]["message"] == "down 2"
            assert body["latest_alerts"][0]["timestamp"].startswith("2026-01-01T12:02:00")
            assert client.get("/devices").status_code == 200
            assert client.post("/analytics/devices").status_code == 405
    finally:
        main.app.dependency_overrides.clear()
        for handler in logging.getLogger("app").handlers:
            handler.close()


def _demo_module():
	import sys
	from pathlib import Path

	sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))
	import seed_demo_alerts

	return seed_demo_alerts


def test_demo_alert_seed_is_idempotent_reversible_and_isolated(sqlite_session, tmp_path) -> None:
	from app.db.models import AlertRow, DeviceRow
	from app.repositories.sqlalchemy_analytics_repository import SQLAlchemyAnalyticsRepository

	demo = _demo_module()
	for device_id in ("app-server-01", "lab-router-05", "branch-switch-03", "database-server-02"):
		sqlite_session.add(
			DeviceRow(device_id=device_id, name=device_id, device_type="server", ip_address="1.1.1.1", status="online")
		)
	sqlite_session.add(AlertRow(device_id="app-server-01", message="real alert", timestamp=datetime(2026, 1, 1)))
	sqlite_session.commit()

	assert demo.seed_demo_alerts(sqlite_session) == (len(demo.DEMO_ALERTS), 0, 0)
	assert demo.seed_demo_alerts(sqlite_session) == (0, len(demo.DEMO_ALERTS), 0)
	assert sqlite_session.query(AlertRow).count() == len(demo.DEMO_ALERTS) + 1

	analytics = SQLAlchemyAnalyticsRepository(sqlite_session).get_device_analytics()
	assert analytics.total_alerts == len(demo.DEMO_ALERTS) + 1
	assert {d.device_id: d.alert_count for d in analytics.repeated_alert_devices} == {
		"app-server-01": 4,
		"lab-router-05": 2,
	}
	assert analytics.latest_alerts[0].message.startswith(demo.DEMO_PREFIX)

	assert demo.cleanup_demo_alerts(sqlite_session) == len(demo.DEMO_ALERTS)
	assert [a.message for a in sqlite_session.query(AlertRow)] == ["real alert"]
	assert sqlite_session.query(DeviceRow).count() == 4


def test_demo_alert_seed_skips_unknown_devices_and_backup_copies_data(sqlite_session, tmp_path) -> None:
	import sqlite3

	from app.db.models import AlertRow

	demo = _demo_module()
	assert demo.seed_demo_alerts(sqlite_session) == (0, 0, len(demo.DEMO_ALERTS))
	assert sqlite_session.query(AlertRow).count() == 0

	db_file = tmp_path / "src.db"
	conn = sqlite3.connect(db_file)
	conn.execute("create table t (x integer)")
	conn.execute("insert into t values (7)")
	conn.commit()
	conn.close()
	backup = demo.backup_database(db_file, tmp_path / "backups")
	assert backup.parent == tmp_path / "backups"
	assert sqlite3.connect(backup).execute("select x from t").fetchone() == (7,)
