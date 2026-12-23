"""The demo from the blueprint, from sign-up to recovery, using real HTTP checks.

A payment API starts returning 503. After three failed checks an incident opens and an
email goes out. After two successful checks it is resolved.
"""

from sqlalchemy import update

from app.models import Monitor, utcnow
from app.scheduler.main import claim_and_publish
from conftest import new_monitor


def test_outage_and_recovery(make_user, jobs, stub, sent_emails, db):
    ann = make_user("ann@example.com")
    monitor = new_monitor(ann, url=f"{stub.url}/payments")

    def one_minute_passes():
        db.execute(update(Monitor).values(next_run_at=utcnow()))
        db.commit()
        claim_and_publish()
        jobs.run_checks()
        jobs.run_alerts()
        return ann.get(f"/monitors/{monitor['id']}").json()["state"]

    assert one_minute_passes() == "healthy"

    stub.status = 503
    assert [one_minute_passes() for _ in range(4)] == ["degraded", "degraded", "down", "down"]
    assert sent_emails == [("ann@example.com", "[PulseOps] DOWN: Payment API")]

    stub.status = 200
    assert [one_minute_passes() for _ in range(2)] == ["recovering", "healthy"]
    assert [subject for _, subject in sent_emails] == [
        "[PulseOps] DOWN: Payment API",
        "[PulseOps] RECOVERED: Payment API",
    ]

    [incident] = ann.get("/incidents").json()["items"]
    detail = ann.get(f"/incidents/{incident['id']}").json()
    assert detail["status"] == "resolved" and detail["failure_count"] == 4
    assert [a["delivery_status"] for a in detail["alerts"]] == ["sent", "sent"]
    assert len(detail["checks"]) == 6  # four failures and two successes

    overview = ann.get("/analytics/overview?window=24h").json()
    assert overview["total_checks"] == 7 and overview["resolved_incidents"] == 1
