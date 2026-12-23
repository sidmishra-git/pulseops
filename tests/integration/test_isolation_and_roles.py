"""One organization must never see or change another one's data. Plus the role rules."""

import pytest
from sqlalchemy import select

from app.models import Incident, NotificationChannel, utcnow
from conftest import ApiClient, new_monitor


@pytest.fixture
def two_tenants(make_user, db):
    ann = make_user("ann@example.com")
    bob = make_user("bob@example.com")
    monitor = new_monitor(ann)
    incident = Incident(monitor_id=monitor["id"], started_at=utcnow(), status="open")
    db.add(incident)
    db.commit()
    return ann, bob, monitor["id"], str(incident.id)


@pytest.mark.parametrize(
    ("method", "path"),
    [
        ("GET", "/monitors/{monitor}"),
        ("PATCH", "/monitors/{monitor}"),
        ("DELETE", "/monitors/{monitor}"),
        ("POST", "/monitors/{monitor}/check"),
        ("GET", "/monitors/{monitor}/checks"),
        ("GET", "/monitors/{monitor}/analytics"),
        ("GET", "/incidents/{incident}"),
        ("GET", "/monitors?organization_id={org}"),
        ("GET", "/incidents?organization_id={org}"),
        ("GET", "/analytics/overview?organization_id={org}"),
        ("GET", "/notification-channels?organization_id={org}"),
        ("GET", "/organizations/{org}/members"),
        ("GET", "/organizations/{org}/audit-logs"),
    ],
)
def test_outsiders_get_not_found(two_tenants, method, path):
    ann, bob, monitor, incident = two_tenants
    url = path.format(monitor=monitor, incident=incident, org=ann.org_id)
    body = {"name": "stolen"} if method == "PATCH" else None
    assert bob.request(method, url, json=body).status_code == 404


def test_outsiders_cannot_write_into_another_workspace(two_tenants, db):
    ann, bob, *_ = two_tenants
    create = {"organization_id": ann.org_id, "name": "x", "url": "https://93.184.215.14/"}
    assert bob.post("/monitors", json=create).status_code == 404
    channel = {"organization_id": ann.org_id, "destination": "bob@example.com"}
    assert bob.post("/notification-channels", json=channel).status_code == 404
    member = {"email": "bob@example.com", "role": "owner"}
    assert bob.post(f"/organizations/{ann.org_id}/members", json=member).status_code == 404
    ann_channel = db.scalar(
        select(NotificationChannel.id).where(NotificationChannel.destination == ann.email)
    )
    assert bob.delete(f"/notification-channels/{ann_channel}").status_code == 404


def test_lists_only_contain_your_own_data(two_tenants):
    ann, bob, *_ = two_tenants
    assert len(ann.get("/monitors").json()["items"]) == 1
    assert bob.get("/monitors").json()["items"] == []
    assert bob.get("/incidents").json()["items"] == []
    assert bob.get("/analytics/overview").json()["monitors"]["total"] == 0


def add_member(owner, member, role):
    body = {"email": member.email, "role": role}
    return owner.post(f"/organizations/{owner.org_id}/members", json=body)


def test_viewers_can_read_but_not_change(two_tenants, make_user):
    ann, _, monitor, incident = two_tenants
    carl = make_user("carl@example.com", workspace=False)
    assert add_member(ann, carl, "viewer").status_code == 201

    for path in (f"/monitors/{monitor}", f"/monitors/{monitor}/checks", f"/incidents/{incident}"):
        assert carl.get(path).status_code == 200
    assert carl.patch(f"/monitors/{monitor}", json={"name": "x"}).status_code == 403
    assert carl.delete(f"/monitors/{monitor}").status_code == 403
    assert carl.post(f"/monitors/{monitor}/check").status_code == 403
    create = {"organization_id": ann.org_id, "name": "x", "url": "https://93.184.215.14/"}
    assert carl.post("/monitors", json=create).status_code == 403
    assert add_member(ann, carl, "admin").status_code == 409
    assert carl.get(f"/organizations/{ann.org_id}/audit-logs").status_code == 403


def test_admins_manage_monitors_but_not_owners(two_tenants, make_user):
    ann, bob, monitor, _ = two_tenants
    assert add_member(ann, bob, "admin").status_code == 201
    assert bob.patch(f"/monitors/{monitor}", json={"name": "Renamed"}).status_code == 200
    members = f"/organizations/{ann.org_id}/members"
    assert bob.patch(f"{members}/{ann.user_id}", json={"role": "viewer"}).status_code == 403
    assert bob.patch(f"{members}/{bob.user_id}", json={"role": "owner"}).status_code == 403
    assert bob.delete(f"{members}/{ann.user_id}").status_code == 403


def test_the_last_owner_cannot_leave(two_tenants):
    ann, *_ = two_tenants
    member = f"/organizations/{ann.org_id}/members/{ann.user_id}"
    assert ann.delete(member).status_code == 400
    assert ann.patch(member, json={"role": "viewer"}).status_code == 400


def test_removed_member_loses_access_immediately(two_tenants):
    ann, bob, monitor, _ = two_tenants
    add_member(ann, bob, "viewer")
    assert bob.get(f"/monitors/{monitor}").status_code == 200
    ann.delete(f"/organizations/{ann.org_id}/members/{bob.user_id}")
    assert bob.get(f"/monitors/{monitor}").status_code == 404


def test_new_alert_addresses_must_be_confirmed(make_user, jobs):
    ann = make_user("ann@example.com")
    body = {"organization_id": ann.org_id, "destination": "team@example.com"}
    created = ann.post("/notification-channels", json=body)
    assert created.status_code == 201 and created.json()["verified"] is False
    token = jobs.token_for("team@example.com")
    confirm = ApiClient().post("/notification-channels/verify", json={"token": token})
    assert confirm.status_code == 200
    listed = ann.get(f"/notification-channels?organization_id={ann.org_id}").json()
    assert all(c["verified"] for c in listed) and len(listed) == 2
