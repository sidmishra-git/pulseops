"""Accounts, sessions, CSRF and password reset."""

from datetime import timedelta

from sqlalchemy import select, update

from app.models import AuditLog, AuthToken, User, UserSession, utcnow
from conftest import PASSWORD, ApiClient

REGISTRATION = {"email": "ann@example.com", "name": "Ann", "password": PASSWORD}


def test_register_stores_a_hash_and_rejects_duplicates(db, jobs):
    client = ApiClient()
    response = client.post("/auth/register", json=REGISTRATION)
    assert response.status_code == 201
    assert "password" not in response.text
    stored = db.scalar(select(User))
    assert stored.password_hash.startswith("$argon2id$") and not stored.is_verified

    duplicate = {**REGISTRATION, "email": "ANN@example.com"}
    assert client.post("/auth/register", json=duplicate).status_code == 409


def test_short_password_is_rejected(db, jobs):
    body = {**REGISTRATION, "password": "short"}
    assert ApiClient().post("/auth/register", json=body).status_code == 422


def test_login_gives_the_same_error_for_wrong_password_and_unknown_email(make_user):
    make_user("ann@example.com", workspace=False)
    client = ApiClient()
    wrong = client.login("ann@example.com", "wrong-password")
    unknown = client.login("nobody@example.com", "wrong-password")
    assert wrong.status_code == unknown.status_code == 401
    assert wrong.json() == unknown.json()


def test_session_cookie_is_httponly_and_token_is_stored_hashed(make_user, db):
    client = make_user("ann@example.com", workspace=False)
    response = client.login("ann@example.com")
    cookies = response.headers.get_list("set-cookie")
    session_cookie = next(c for c in cookies if c.startswith("pulseops_session="))
    assert "HttpOnly" in session_cookie and "SameSite=lax" in session_cookie
    token = client.http.cookies.get("pulseops_session")
    assert token not in [s.token_hash for s in db.scalars(select(UserSession))]


def test_protected_endpoints_need_login(db, jobs):
    for path in ("/users/me", "/monitors", "/incidents", "/organizations"):
        assert ApiClient().get(path).status_code == 401


def test_writes_need_the_csrf_token(make_user):
    client = make_user("ann@example.com", workspace=False)
    blocked = client.post("/organizations", json={"name": "x"}, headers={"X-CSRF-Token": ""})
    assert blocked.status_code == 403
    assert client.post("/organizations", json={"name": "x"}).status_code == 201


def test_logout_revokes_the_session_on_the_server(make_user):
    client = make_user("ann@example.com", workspace=False)
    stolen = dict(client.http.cookies)
    assert client.post("/auth/logout").status_code == 204
    client.http.cookies.update(stolen)  # even a copied cookie no longer works
    assert client.get("/users/me").status_code == 401


def test_refresh_replaces_the_token(make_user):
    client = make_user("ann@example.com", workspace=False)
    old = client.http.cookies.get("pulseops_session")
    assert client.post("/auth/refresh").status_code == 204
    assert client.http.cookies.get("pulseops_session") != old
    assert client.get("/users/me").status_code == 200
    client.http.cookies.clear()
    client.http.cookies.set("pulseops_session", old)
    assert client.get("/users/me").status_code == 401


def test_expired_session_is_refused(make_user, db):
    client = make_user("ann@example.com", workspace=False)
    db.execute(update(UserSession).values(expires_at=utcnow() - timedelta(seconds=1)))
    db.commit()
    assert client.get("/users/me").status_code == 401


def test_login_is_rate_limited(db, jobs):
    client = ApiClient()
    codes = [client.login("ann@example.com", "nope").status_code for _ in range(11)]
    assert codes[:10] == [401] * 10 and codes[10] == 429


def request_reset(client, email="ann@example.com"):
    return client.post("/auth/forgot-password", json={"email": email})


def reset(token, password="a-brand-new-password"):
    return ApiClient().post("/auth/reset-password", json={"token": token, "password": password})


def test_forgot_password_does_not_reveal_who_has_an_account(make_user, jobs):
    make_user("ann@example.com", workspace=False)
    jobs.emails.clear()
    known = request_reset(ApiClient())
    unknown = request_reset(ApiClient(), "nobody@example.com")
    assert known.status_code == unknown.status_code == 200
    assert known.json() == unknown.json()
    assert [to for to, *_ in jobs.emails] == ["ann@example.com"]


def test_reset_changes_password_and_ends_all_sessions(make_user, jobs, db):
    client = make_user("ann@example.com", workspace=False)
    request_reset(ApiClient())
    token = jobs.token_for("ann@example.com")
    assert token not in [t.token_hash for t in db.scalars(select(AuthToken))]

    assert reset(token).status_code == 200
    assert client.get("/users/me").status_code == 401  # old session revoked
    assert ApiClient().login("ann@example.com").status_code == 401  # old password
    assert ApiClient().login("ann@example.com", "a-brand-new-password").status_code == 200
    assert "user.password_reset" in [log.action for log in db.scalars(select(AuditLog))]


def test_reset_link_works_only_once(make_user, jobs):
    make_user("ann@example.com", workspace=False)
    request_reset(ApiClient())
    token = jobs.token_for("ann@example.com")
    assert reset(token).status_code == 200
    assert reset(token, "another-password").status_code == 400


def test_reset_link_expires(make_user, jobs, db):
    make_user("ann@example.com", workspace=False)
    request_reset(ApiClient())
    db.execute(update(AuthToken).values(expires_at=utcnow() - timedelta(seconds=1)))
    db.commit()
    assert reset(jobs.token_for("ann@example.com")).status_code == 400


def test_newer_reset_link_cancels_the_older_one(make_user, jobs):
    make_user("ann@example.com", workspace=False)
    request_reset(ApiClient())
    first = jobs.token_for("ann@example.com")
    request_reset(ApiClient())
    assert reset(first).status_code == 400
    assert reset(jobs.token_for("ann@example.com")).status_code == 200


def test_a_verification_token_cannot_reset_a_password(db, jobs):
    ApiClient().post("/auth/register", json=REGISTRATION)
    assert reset(jobs.token_for("ann@example.com")).status_code == 400
