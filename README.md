# PulseOps

API monitoring and incident management. Add the address of a website or API, and PulseOps
checks it on a schedule. After 3 failures in a row it opens an incident and emails you.
After 2 successes in a row it closes the incident and emails you again.

## What it does

- Accounts with email verification, password reset and server-side sessions.
- Workspaces with three roles: owner, admin and viewer (read only).
- Monitors: create, edit, pause, delete, search, and "check now".
- Background workers run the checks, so a slow website never slows down the dashboard.
- Incidents with a timeline, and email alerts that are retried if sending fails.
- Charts for the last 24 hours, 7 days and 30 days: uptime, average latency, p95 latency
  and mean time to recovery.
- Protection against SSRF (using the server to reach private network addresses).

## How it fits together

```text
Browser (React)
    |  HTTPS
    v
FastAPI  -------------------------> PostgreSQL  (all permanent data)
    |  "check now", emails              ^
    v                                   |
  Redis  <---- Scheduler (every 2 s: which monitors are due?)
    |
    v
Celery worker ----HTTP check----> the website being monitored
    |
    +----> email provider
```

## Run it

You need [Docker Desktop](https://www.docker.com/products/docker-desktop/).

```bash
docker compose up --build
```

| Address | What it is |
|---------|------------|
| http://localhost:8000 | The app |
| http://localhost:8000/docs | Interactive API documentation |
| http://localhost:8025 | Every email the app sends (a local test inbox) |
| http://localhost:9000/control | A fake API you can break on purpose |

Run the tests:

```bash
docker compose run --rm --build tests
```

## Built with

| Part | Tool |
|------|------|
| Web page | React, TypeScript, Vite, Recharts |
| API | Python, FastAPI, Pydantic |
| Database | PostgreSQL, SQLAlchemy, Alembic |
| Background jobs | Celery, Redis |
| Tests and checks | pytest, Ruff, mypy, ESLint |
| Delivery | Docker, GitHub Actions, Render |
| Observability | JSON logs, `/metrics`, OpenTelemetry, optional Sentry |

## Folders

```text
backend/app/       Python code. modules/ has one folder per feature.
backend/migrations Database changes, in order.
frontend/src/      React code.
tests/             unit, integration, end-to-end and load tests.
infrastructure/    Dockerfile, start script, demo target.
docs/              Guides and notes.
```

## Documentation

- [Start here](START_HERE.md)
- [Setup, Git and free deployment](docs/SETUP_AND_DEPLOY.md)
- [Study notes](docs/STUDY_NOTES.md)
- [Architecture and database](docs/ARCHITECTURE.md)
- [API](docs/API.md)
- [Security](docs/SECURITY.md)
- [Testing, failure cases and benchmarks](docs/TESTING.md)
- [Demo script](docs/DEMO_SCRIPT.md)

## Known limits

- One checking region. A network problem near the server looks like an outage.
- Uptime is **check-based** (successful checks divided by all checks). It is not exact time.
- Email delivery is "at least once", so in rare cases an email can arrive twice.
- Email is the only alert type. There are no public status pages.
- The free deployment runs the API, worker and scheduler in one small server.
