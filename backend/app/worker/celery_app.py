"""Celery configuration. Start a worker with:

    celery -A app.worker.celery_app worker --loglevel=info
"""

from celery import Celery
from celery.signals import setup_logging as celery_setup_logging
from celery.signals import worker_init, worker_process_init
from opentelemetry.instrumentation.celery import CeleryInstrumentor

from app.config import get_settings
from app.core.logging import setup_logging
from app.core.telemetry import setup_telemetry
from app.database import engine

settings = get_settings()

celery_app = Celery("pulseops", broker=settings.redis_url, include=["app.worker.tasks"])

celery_app.conf.update(
    # Acknowledge a job only AFTER it finished. If the worker dies halfway, Redis
    # hands the job to another worker. That is "at least once" delivery, which is why
    # every task must be safe to run twice.
    task_acks_late=True,
    task_reject_on_worker_lost=True,
    worker_prefetch_multiplier=1,  # do not grab jobs you are not working on yet
    task_ignore_result=True,  # results live in PostgreSQL, not in Redis
    task_time_limit=60,
    task_soft_time_limit=45,
    broker_connection_retry_on_startup=True,
    broker_transport_options={
        "visibility_timeout": 300,  # redeliver an unacknowledged job after 5 minutes
        "socket_timeout": 10,
        "socket_connect_timeout": 3,
    },
    task_publish_retry_policy={"max_retries": 2, "interval_start": 0, "interval_step": 0.5},
    timezone="UTC",
)


@celery_setup_logging.connect
def _configure_logging(**_):
    setup_logging("pulseops-worker")


@worker_process_init.connect
def _reset_connections(**_):
    # A forked worker process must not share the parent's database connections.
    engine.dispose(close=False)


@worker_init.connect
def _start_telemetry(**_):
    # Only runs in a worker process, never when the API merely publishes a job.
    setup_telemetry("pulseops-worker")
    CeleryInstrumentor().instrument()
