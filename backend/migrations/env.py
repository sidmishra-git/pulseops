"""Tells Alembic which database to use and what the tables should look like."""

from alembic import context
from sqlalchemy import create_engine, pool, text

from app.config import get_settings
from app.models import Base

target_metadata = Base.metadata


def run_migrations() -> None:
    engine = create_engine(
        get_settings().database_url,
        poolclass=pool.NullPool,
        connect_args={"prepare_threshold": None},
    )
    with engine.connect() as connection:
        context.configure(
            connection=connection, target_metadata=target_metadata, compare_type=True
        )
        with context.begin_transaction():
            # If two containers start at once, only one migrates; the other waits.
            connection.execute(text("SELECT pg_advisory_xact_lock(727274)"))
            context.run_migrations()


run_migrations()
