"""Database connection.

`engine` keeps a small pool of open connections. A `Session` is one unit of work:
you read and change objects, then call commit() to save all changes together.
"""

from collections.abc import Iterator

from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker

from app.config import get_settings

settings = get_settings()

engine = create_engine(
    settings.database_url,
    pool_pre_ping=True,  # replace connections the server has closed
    pool_size=settings.db_pool_size,
    max_overflow=settings.db_max_overflow,
    # Connection poolers on free database hosts do not work well with prepared statements.
    connect_args={"prepare_threshold": None},
)

SessionLocal = sessionmaker(engine, expire_on_commit=False)


def get_db() -> Iterator[Session]:
    """FastAPI dependency: one session per request, always closed afterwards."""
    with SessionLocal() as db:
        yield db
