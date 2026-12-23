"""Idempotency, incidents and alert delivery."""

import threading
import uuid
from datetime import timedelta

import pytest
from sqlalchemy import func, select, update
from sqlalchemy.exc import IntegrityError

from app.core.email import EmailError
from app.models import AlertEvent, Incident, Monitor, MonitorCheck, utcnow
from app.modules.alerts import service as alerts
from app.modules.checks import service as checks
from app.modules.checks.http_check import CheckResult
from conftest import new_monitor

OK = CheckResult(ok=True, status_code=200, latency_ms=20)
FAIL = CheckResult(ok=False, status_code=503, latency_ms=20, error_type="unexpected_status")


class Target:
    """Replaces the real HTTP request: set .result to choose what the check returns."""

    result = FAIL


@pytest.fixture
def target(monkeypatch):
    fake = Target()
    monkeypatch.setattr(checks, "run_check", lambda *args: fake.result)
    return fake


@pytest.fixture
def monitor_id(make_user):
    return uuid.UUID(new_monitor(make_user("ann@example.com"))["id"])


START = utcnow() - timedelta(hours=1)


def slot(number):
    return START + timedelta(minutes=number)


def count(db, model):
    db.rollback()  # start a fresh transaction so we see what others committed
    return db.scalar(select(func.count()).select_from(model))


def state(db, monitor_id):
    db.rollback()
    return db.get(Monitor, monitor_id, populate_existing=True).state


def test_running_the_same_job_twice_changes_nothing(db, target, monitor_id):
    for _ in range(3):
        checks.execute_check(monitor_id, slot(0))
    assert count(db, MonitorCheck) == 1
    assert state(db, monitor_id) == "degraded"  # one failure, not three


def test_two_workers_at_the_same_moment_store_one_result(db, monitor_id, monkeypatch):
    both_checking = threading.Barrier(2, timeout=5)

    def slow_check(*args):
        both_checking.wait()  # both pass the "already done?" test before either saves
        return FAIL

    monkeypatch.setattr(checks, "run_check", slow_check)
    threads = [
        threading.Thread(target=checks.execute_check, args=(monitor_id, slot(0)))
        for _ in range(2)
    ]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(timeout=10)
    assert count(db, MonitorCheck) == 1
    assert state(db, monitor_id) == "degraded"


def test_outage_creates_one_incident_and_one_alert(db, target, monitor_id):
    queued = []
    for number in range(6):
        queued += checks.execute_check(monitor_id, slot(number))
    queued += checks.execute_check(monitor_id, slot(2))  # the job that opened it, again
    assert count(db, Incident) == 1 and len(queued) == 1
    incident = db.scalar(select(Incident))
    assert incident.status == "open" and incident.failure_count == 6
    assert incident.started_at == db.scalar(select(func.min(MonitorCheck.checked_at)))
    assert state(db, monitor_id) == "down"


def test_two_successes_resolve_the_incident(db, target, monitor_id):
    for number in range(3):
        checks.execute_check(monitor_id, slot(number))
    target.result = OK
    assert checks.execute_check(monitor_id, slot(3)) == []
    assert state(db, monitor_id) == "recovering"
    recovery_alerts = checks.execute_check(monitor_id, slot(4))
    assert state(db, monitor_id) == "healthy" and len(recovery_alerts) == 1
    incident = db.scalar(select(Incident))
    assert incident.status == "resolved" and incident.resolved_at
    assert db.get(AlertEvent, recovery_alerts[0]).event_type == "recovery"


def test_manual_and_late_results_do_not_move_the_state(db, target, monitor_id):
    checks.execute_check(monitor_id, slot(5))
    checks.execute_check(monitor_id, slot(6), manual=True)
    checks.execute_check(monitor_id, slot(1))  # an old job delivered late
    assert count(db, MonitorCheck) == 3
    assert db.get(Monitor, monitor_id, populate_existing=True).consecutive_failures == 1


def test_paused_monitor_is_not_checked(db, target, monitor_id):
    db.execute(update(Monitor).values(enabled=False))
    db.commit()
    checks.execute_check(monitor_id, slot(0))
    assert count(db, MonitorCheck) == 0


def test_database_refuses_a_second_open_incident(db, monitor_id):
    for _ in range(2):
        db.add(Incident(monitor_id=monitor_id, started_at=utcnow(), status="open"))
    with pytest.raises(IntegrityError):
        db.commit()


@pytest.fixture
def alert_id(db, target, monitor_id):
    queued = []
    for number in range(3):
        queued += checks.execute_check(monitor_id, slot(number))
    return queued[0]


def load(db, alert_id):
    db.rollback()
    return db.get(AlertEvent, alert_id, populate_existing=True)


def make_due(db):
    db.rollback()
    db.execute(update(AlertEvent).values(next_attempt_at=utcnow() - timedelta(seconds=1)))
    db.commit()


def test_alert_is_sent_once(db, alert_id, sent_emails):
    assert alerts.deliver_alert(alert_id) == "sent"
    assert alerts.deliver_alert(alert_id) == "skipped"
    assert sent_emails == [("ann@example.com", "[PulseOps] DOWN: Payment API")]
    assert load(db, alert_id).delivery_status == "sent"


def test_email_outage_is_retried_with_backoff_and_keeps_the_incident(db, alert_id, monkeypatch):
    def broken(*args):
        raise EmailError("provider returned HTTP 500")

    monkeypatch.setattr(alerts, "send_email", broken)
    delays = []
    for attempt in range(1, 6):
        outcome = alerts.deliver_alert(alert_id)
        alert = load(db, alert_id)
        assert alert.attempt_count == attempt
        if outcome == "retry":
            delays.append(round((alert.next_attempt_at - utcnow()).total_seconds() / 30))
            assert alerts.deliver_alert(alert_id) == "skipped"  # too early
            make_due(db)
    assert delays == [1, 2, 4, 8]  # 30 s, 60 s, 120 s, 240 s
    assert load(db, alert_id).delivery_status == "failed"
    assert count(db, Incident) == 1


def test_alert_abandoned_by_a_dead_worker_is_picked_up_again(db, alert_id, sent_emails):
    assert alerts._claim(alert_id) is not None  # claimed, then the worker "crashed"
    assert alerts.deliver_alert(alert_id) == "skipped"  # lease still held
    assert alerts.due_alert_ids(db) == []
    make_due(db)
    assert alerts.due_alert_ids(db) == [alert_id]
    assert alerts.deliver_alert(alert_id) == "sent"
