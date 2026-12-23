from datetime import timedelta

import pytest
from sqlalchemy import func, select, update

from app.database import SessionLocal
from app.models import Monitor, MonitorCheck, utcnow
from app.scheduler.main import claim_and_publish, cleanup
from app.worker import queue
from conftest import new_monitor


def test_due_monitors_are_queued_once_and_rescheduled(make_user, jobs, db):
    ann = make_user("ann@example.com")
    new_monitor(ann, name="due")
    paused = new_monitor(ann, name="paused")
    ann.patch(f"/monitors/{paused['id']}", json={"enabled": False})

    assert claim_and_publish() == 1
    assert claim_and_publish() == 0  # not due again for 60 seconds
    assert len(jobs.checks) == 1
    monitor = db.scalar(select(Monitor).where(Monitor.name == "due"))
    assert monitor.next_run_at - jobs.checks[0][1] == timedelta(seconds=60)


def test_if_the_queue_is_down_the_monitor_stays_due(make_user, monkeypatch, db):
    new_monitor(make_user("ann@example.com"))
    before = db.scalar(select(Monitor.next_run_at))

    def broken(*args, **kwargs):
        raise ConnectionError("Redis is down")

    monkeypatch.setattr(queue, "publish_check", broken)
    with pytest.raises(ConnectionError):
        claim_and_publish()
    db.rollback()
    assert db.scalar(select(Monitor.next_run_at)) == before


def test_a_second_scheduler_skips_rows_another_one_holds(make_user, jobs, db):
    ann = make_user("ann@example.com")
    first = new_monitor(ann, name="first")
    new_monitor(ann, name="second")
    with SessionLocal() as other_scheduler:
        other_scheduler.scalar(select(Monitor).where(Monitor.id == first["id"]).with_for_update())
        assert claim_and_publish() == 1  # returns at once, without the locked monitor


def test_cleanup_removes_only_old_checks(make_user, db):
    monitor = new_monitor(make_user("ann@example.com"))
    for age_days in (1, 34, 36, 90):
        when = utcnow() - timedelta(days=age_days)
        db.add(
            MonitorCheck(
                monitor_id=monitor["id"], scheduled_for=when, checked_at=when, status="success"
            )
        )
    db.execute(update(Monitor).values(enabled=False))
    db.commit()
    cleanup(batch=1)
    assert db.scalar(select(func.count()).select_from(MonitorCheck)) == 2
