from datetime import timedelta

import redis

from app.config import get_settings
from app.core.redis_client import get_redis
from app.models import Incident, MonitorCheck, utcnow
from conftest import ApiClient, new_monitor


def add_check(db, monitor_id, minutes_ago, ok=True, latency=100, manual=False):
    when = utcnow() - timedelta(minutes=minutes_ago)
    db.add(
        MonitorCheck(
            monitor_id=monitor_id,
            scheduled_for=when,
            checked_at=when,
            status="success" if ok else "failure",
            latency_ms=latency,
            is_manual=manual,
        )
    )


def test_uptime_latency_p95_and_mttr(make_user, db):
    ann = make_user("ann@example.com")
    monitor = new_monitor(ann)["id"]
    for number in range(1, 20):  # 19 successes: latency 10, 20, ... 190
        add_check(db, monitor, number, latency=number * 10)
    add_check(db, monitor, 20, ok=False, latency=5000)  # 1 failure
    add_check(db, monitor, 21, latency=9999, manual=True)  # manual: not counted
    add_check(db, monitor, 60 * 30, latency=1)  # 30 hours old: outside 24h
    start = utcnow() - timedelta(hours=2)
    db.add(
        Incident(
            monitor_id=monitor,
            status="resolved",
            started_at=start,
            resolved_at=start + timedelta(minutes=5),
        )
    )
    db.commit()

    stats = ann.get(f"/monitors/{monitor}/analytics?window=24h").json()
    assert stats["total_checks"] == 20
    assert stats["uptime_pct"] == 95.0
    assert stats["avg_latency_ms"] == 100.0  # failed check latency is left out
    assert stats["p95_latency_ms"] == 181.0
    assert stats["mttr_seconds"] == 300.0 and stats["resolved_incidents"] == 1
    assert sum(point["checks"] for point in stats["series"]) == 20

    assert ann.get(f"/monitors/{monitor}/analytics?window=7d").json()["total_checks"] == 21
    assert ann.get(f"/monitors/{monitor}/analytics?window=1y").status_code == 422


def test_overview_with_no_data(make_user):
    ann = make_user("ann@example.com")
    overview = ann.get("/analytics/overview?window=30d").json()
    assert overview["uptime_pct"] is None and overview["series"] == []
    assert overview["monitors"]["total"] == 0


def test_check_history_pages(make_user, db):
    ann = make_user("ann@example.com")
    monitor = new_monitor(ann)["id"]
    for minutes in range(5):
        add_check(db, monitor, minutes, latency=minutes)
    db.commit()
    first = ann.get(f"/monitors/{monitor}/checks?limit=3").json()
    second = ann.get(f"/monitors/{monitor}/checks?limit=3&cursor={first['next_cursor']}").json()
    assert [c["latency_ms"] for c in first["items"] + second["items"]] == [0, 1, 2, 3, 4]
    assert second["next_cursor"] is None


def test_health_and_ready(db):
    client = ApiClient().http
    assert client.get("/health").json() == {"status": "ok"}
    assert client.get("/ready").status_code == 200


def test_ready_fails_when_redis_is_down_but_health_does_not(db, monkeypatch):
    def down():
        raise redis.ConnectionError

    monkeypatch.setattr(get_redis(), "ping", down)
    client = ApiClient().http
    assert client.get("/ready").status_code == 503
    assert client.get("/health").status_code == 200


def test_metrics_access(db, monkeypatch):
    client = ApiClient().http
    assert "pulseops_queue_depth 0" in client.get("/metrics").text
    settings = get_settings()
    monkeypatch.setattr(settings, "app_env", "production")
    assert client.get("/metrics").status_code == 404
    monkeypatch.setattr(settings, "metrics_token", "s3cret")
    assert client.get("/metrics").status_code == 401
    allowed = client.get("/metrics", headers={"Authorization": "Bearer s3cret"})
    assert allowed.status_code == 200


def test_security_headers(db):
    headers = ApiClient().http.get("/health").headers
    assert headers["x-frame-options"] == "DENY" and headers["x-request-id"]
    assert "default-src 'self'" in headers["content-security-policy"]
