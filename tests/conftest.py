"""Shared test setup.

Tests use a REAL PostgreSQL and Redis, because the things worth testing (row locks,
unique constraints, percentiles) do not exist in a fake. Background jobs and the
outside world are replaced, so tests are fast and give the same result every time.

To be safe, tests always use a database whose name ends in "_test" and Redis
database number 15. Both are wiped between tests.
"""

import os
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlsplit, urlunsplit

import pytest
from sqlalchemy import create_engine, text
from sqlalchemy.engine import make_url

DEFAULT_DATABASE = "postgresql+psycopg://pulseops:pulseops@localhost:5432/pulseops"

database_url = make_url(os.environ.get("DATABASE_URL", DEFAULT_DATABASE))
if not str(database_url.database).endswith("_test"):
    database_url = database_url.set(database=f"{database_url.database}_test")
redis_parts = urlsplit(os.environ.get("REDIS_URL", "redis://localhost:6379/0"))

# These must be set before the application is imported.
os.environ.update(
    APP_ENV="test",
    DATABASE_URL=database_url.render_as_string(hide_password=False),
    REDIS_URL=urlunsplit(redis_parts._replace(path="/15")),
    EMAIL_BACKEND="console",
    PUBLIC_BASE_URL="http://testserver",
    MIN_INTERVAL_SECONDS="30",
    ALLOWED_PRIVATE_HOSTS=" ",
    LOG_LEVEL="WARNING",
)

from app.config import Settings, get_settings  # noqa: E402

Settings.model_config["env_file"] = None  # a developer's .env must not affect tests

from alembic import command  # noqa: E402
from alembic.config import Config  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from app.core.redis_client import get_redis  # noqa: E402
from app.database import SessionLocal, engine  # noqa: E402
from app.main import app  # noqa: E402
from app.models import Base  # noqa: E402
from app.modules.alerts import service as alerts  # noqa: E402
from app.modules.checks.service import execute_check  # noqa: E402
from app.worker import queue  # noqa: E402

PASSWORD = "correct-horse-battery"
ALEMBIC_INI = Path(__file__).resolve().parents[1] / "backend" / "alembic.ini"


@pytest.fixture(scope="session")
def database():
    """Create the test database once and build its tables with the real migrations."""
    admin = create_engine(database_url.set(database="postgres"), isolation_level="AUTOCOMMIT")
    with admin.connect() as connection:
        exists = connection.scalar(
            text("SELECT 1 FROM pg_database WHERE datname = :name"),
            {"name": database_url.database},
        )
        if not exists:
            connection.execute(text(f'CREATE DATABASE "{database_url.database}"'))
    admin.dispose()
    with engine.begin() as connection:
        connection.execute(text("DROP SCHEMA public CASCADE"))
        connection.execute(text("CREATE SCHEMA public"))
    command.upgrade(Config(str(ALEMBIC_INI)), "head")


class FakeQueue:
    """Records jobs instead of sending them to Celery. Tests decide when they run."""

    def __init__(self):
        self.checks = []
        self.alerts = []
        self.emails = []

    def publish_check(self, monitor_id, scheduled_for, *, manual=False, expires_in=300):
        self.checks.append((monitor_id, scheduled_for, manual))

    def publish_alert(self, alert_id):
        self.alerts.append(alert_id)

    def publish_email(self, to, subject, body):
        self.emails.append((to, subject, body))

    def publish_heartbeat(self):
        pass

    def run_checks(self):
        """Do what a worker would do with every queued check."""
        jobs, self.checks = self.checks, []
        for monitor_id, slot, manual in jobs:
            for alert_id in execute_check(monitor_id, slot, manual=manual):
                self.publish_alert(alert_id)

    def run_alerts(self):
        jobs, self.alerts = self.alerts, []
        return [alerts.deliver_alert(alert_id) for alert_id in jobs]

    def token_for(self, email):
        """Read the token out of the newest email sent to this address."""
        body = next(body for to, _, body in reversed(self.emails) if to == email)
        return body.split("#token=")[1].split()[0]


@pytest.fixture
def jobs(monkeypatch):
    fake = FakeQueue()
    for name in ("publish_check", "publish_alert", "publish_email", "publish_heartbeat"):
        monkeypatch.setattr(queue, name, getattr(fake, name))
    return fake


@pytest.fixture
def db(database):
    tables = ", ".join(f'"{table.name}"' for table in Base.metadata.sorted_tables)
    with engine.begin() as connection:
        connection.execute(text(f"TRUNCATE {tables} RESTART IDENTITY CASCADE"))
    get_redis().flushdb()
    with SessionLocal() as session:
        yield session


@pytest.fixture
def sent_emails(monkeypatch):
    """Capture alert emails instead of sending them."""
    outbox = []
    def capture(to, subject, body):
        outbox.append((to, subject))

    monkeypatch.setattr(alerts, "send_email", capture)
    return outbox


class ApiClient:
    """One browser: keeps cookies and sends the CSRF header like the frontend does."""

    def __init__(self):
        self.http = TestClient(app)

    def request(self, method, path, **kwargs):
        headers = {"X-CSRF-Token": self.http.cookies.get("pulseops_csrf") or ""}
        headers.update(kwargs.pop("headers", {}))
        return self.http.request(method, f"/api/v1{path}", headers=headers, **kwargs)

    def get(self, path, **kwargs):
        return self.request("GET", path, **kwargs)

    def post(self, path, **kwargs):
        return self.request("POST", path, **kwargs)

    def patch(self, path, **kwargs):
        return self.request("PATCH", path, **kwargs)

    def delete(self, path, **kwargs):
        return self.request("DELETE", path, **kwargs)

    def login(self, email, password=PASSWORD):
        return self.post("/auth/login", json={"email": email, "password": password})


@pytest.fixture
def make_user(db, jobs):
    """make_user("a@example.com") returns a logged-in ApiClient with a workspace."""

    def make(email, *, verified=True, workspace=True):
        client = ApiClient()
        body = {"email": email, "name": email.split("@")[0], "password": PASSWORD}
        assert client.post("/auth/register", json=body).status_code == 201
        if verified:
            token = jobs.token_for(email)
            assert client.post("/auth/verify-email", json={"token": token}).status_code == 200
        response = client.login(email)
        assert response.status_code == 200
        client.user_id = response.json()["id"]
        client.email = email
        if workspace:
            created = client.post("/organizations", json={"name": f"{body['name']} team"})
            assert created.status_code == 201
            client.org_id = created.json()["id"]
        return client

    return make


def new_monitor(client, **overrides):
    """A monitor pointing at a public IP address, so no DNS lookup is needed."""
    body = {
        "organization_id": client.org_id,
        "name": "Payment API",
        "url": "https://93.184.215.14/health",
        "interval_sec": 60,
        "timeout_sec": 5,
        **overrides,
    }
    response = client.post("/monitors", json=body)
    assert response.status_code == 201, response.text
    return response.json()


class StubServer:
    """A small local web server that behaves however a test needs."""

    def __init__(self):
        stub = self
        self.status = 200
        self.requests = []

        class Handler(BaseHTTPRequestHandler):
            def do_GET(self):
                stub.requests.append((self.command, self.path, self.headers["Host"]))
                routes = {
                    "/ok": (200, None),
                    "/missing": (404, None),
                    "/redirect": (302, "/ok"),
                    "/loop": (302, "/loop"),
                    "/to-private": (302, "http://10.0.0.1/"),
                    "/to-metadata": (301, "http://169.254.169.254/latest/meta-data/"),
                }
                if self.path == "/slow":
                    time.sleep(1.5)
                if self.path == "/huge":
                    self.send_response(200)
                    self.send_header("Content-Length", str(10**9))  # promises 1 GB
                    self.end_headers()
                    return
                status, location = routes.get(self.path, (stub.status, None))
                self.send_response(status)
                if location:
                    self.send_header("Location", location)
                self.send_header("Content-Length", "0")
                self.end_headers()

            do_HEAD = do_GET

            def log_message(self, *args):
                pass

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.port = self.server.server_address[1]
        self.url = f"http://127.0.0.1:{self.port}"
        threading.Thread(target=self.server.serve_forever, daemon=True).start()


@pytest.fixture
def stub(monkeypatch):
    server = StubServer()
    # Only for tests: let checks reach this one local server despite SSRF protection.
    monkeypatch.setattr(get_settings(), "allowed_private_hosts", "127.0.0.1,stub.test")
    yield server
    server.server.shutdown()
    server.server.server_close()
