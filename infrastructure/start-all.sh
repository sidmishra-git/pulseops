#!/usr/bin/env bash
# Runs the API, one worker and the scheduler inside ONE container.
#
# Free hosting plans give you a single web service, so everything has to share it.
# docker-compose.yml runs them as separate containers, which is how you would do it
# on a paid plan: each part can then be restarted and scaled on its own.
set -euo pipefail

cd "${APP_DIR:-/app/backend}"

alembic upgrade head

# On exit, stop whatever is still running and give it a moment to finish.
trap 'kill $(jobs -p) 2>/dev/null || true; wait' EXIT
trap 'exit 143' TERM INT

# "threads" uses less memory than the default process pool.
celery -A app.worker.celery_app worker --pool=threads --concurrency=4 \
  --without-gossip --without-mingle --without-heartbeat --loglevel=info &
worker=$!
python -m app.scheduler.main &
scheduler=$!
uvicorn app.main:app --host 0.0.0.0 --port "${PORT:-8000}" \
  --proxy-headers --forwarded-allow-ips='*' &
api=$!

# If any one of the three stops, exit, so the host restarts the whole container.
while kill -0 "$worker" 2>/dev/null &&
  kill -0 "$scheduler" 2>/dev/null &&
  kill -0 "$api" 2>/dev/null; do
  sleep 2
done
echo "One of the processes stopped, shutting down." >&2
exit 1
