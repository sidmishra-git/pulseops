import pytest
from sqlalchemy import select

from app.models import Incident, Monitor, utcnow
from conftest import new_monitor


@pytest.mark.parametrize(
    ("change", "status"),
    [
        ({"url": "http://127.0.0.1/"}, 400),
        ({"url": "http://169.254.169.254/latest/meta-data/"}, 400),
        ({"url": "ftp://example.com/file"}, 400),
        ({"url": "http://93.184.215.14:6379/"}, 400),
        ({"interval_sec": 5}, 400),
        ({"interval_sec": 30, "timeout_sec": 30}, 400),
        ({"method": "POST"}, 422),
        ({"expected_status": 999}, 422),
        ({"name": "  "}, 422),
    ],
)
def test_invalid_monitors_are_refused(make_user, change, status):
    ann = make_user("ann@example.com")
    body = {"organization_id": ann.org_id, "name": "x", "url": "https://93.184.215.14/", **change}
    assert ann.post("/monitors", json=body).status_code == status


def test_update_changes_only_what_you_send(make_user):
    ann = make_user("ann@example.com")
    monitor = new_monitor(ann)
    updated = ann.patch(f"/monitors/{monitor['id']}", json={"name": "Checkout"}).json()
    assert updated["name"] == "Checkout" and updated["url"] == monitor["url"]
    refused = ann.patch(f"/monitors/{monitor['id']}", json={"url": "http://10.0.0.1/"})
    assert refused.status_code == 400
    unknown = ann.patch(f"/monitors/{monitor['id']}", json={"organization_id": ann.org_id})
    assert unknown.status_code == 422  # a monitor cannot be moved to another workspace


def test_cursor_pagination_search_and_filter(make_user):
    ann = make_user("ann@example.com")
    for number in range(5):
        new_monitor(ann, name=f"api-{number}")

    seen, cursor = [], None
    while True:
        url = "/monitors?limit=2" + (f"&cursor={cursor}" if cursor else "")
        page = ann.get(url).json()
        seen += [m["name"] for m in page["items"]]
        cursor = page["next_cursor"]
        if not cursor:
            break
    assert seen == ["api-4", "api-3", "api-2", "api-1", "api-0"]

    assert [m["name"] for m in ann.get("/monitors?q=API-3").json()["items"]] == ["api-3"]
    assert ann.get("/monitors?q=%25").json()["items"] == []  # % is searched literally
    assert ann.get("/monitors?state=down").json()["items"] == []
    assert len(ann.get("/monitors?state=healthy").json()["items"]) == 5


def test_pausing_closes_the_incident_without_calling_it_fixed(make_user, db):
    ann = make_user("ann@example.com")
    monitor = new_monitor(ann)
    db.add(Incident(monitor_id=monitor["id"], started_at=utcnow(), status="open"))
    db.commit()
    paused = ann.patch(f"/monitors/{monitor['id']}", json={"enabled": False}).json()
    assert paused["enabled"] is False and paused["state"] == "healthy"
    assert db.scalar(select(Incident.status)) == "closed"
    assert len(ann.get("/monitors?state=paused").json()["items"]) == 1


def test_delete_archives_and_hides(make_user, db):
    ann = make_user("ann@example.com")
    monitor = new_monitor(ann)
    assert ann.delete(f"/monitors/{monitor['id']}").status_code == 204
    assert ann.get(f"/monitors/{monitor['id']}").status_code == 404
    assert ann.get("/monitors").json()["items"] == []
    assert db.scalar(select(Monitor.archived_at)) is not None


def test_check_now_only_queues_a_job(make_user, jobs):
    ann = make_user("ann@example.com")
    monitor = new_monitor(ann)
    assert ann.post(f"/monitors/{monitor['id']}/check").status_code == 202
    assert len(jobs.checks) == 1 and jobs.checks[0][2] is True  # manual


def test_changes_are_written_to_the_audit_log(make_user):
    ann = make_user("ann@example.com")
    monitor = new_monitor(ann)
    ann.delete(f"/monitors/{monitor['id']}")
    actions = [e["action"] for e in ann.get(f"/organizations/{ann.org_id}/audit-logs").json()]
    assert {"organization.created", "monitor.created", "monitor.deleted"} <= set(actions)
