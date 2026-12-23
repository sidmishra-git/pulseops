"""Cursor pagination.

Instead of "page 3", the client sends back a cursor that means "everything older than
the last row you gave me". New rows arriving between two requests cannot shift the pages,
and the database can jump straight to the right place using an index.
"""

import base64
from datetime import datetime

from app.core.errors import BadRequest


def encode_cursor(time: datetime, row_id: object) -> str:
    raw = f"{time.isoformat()}|{row_id}"
    return base64.urlsafe_b64encode(raw.encode()).decode()


def decode_cursor(cursor: str) -> tuple[datetime, str]:
    try:
        raw = base64.urlsafe_b64decode(cursor.encode()).decode()
        time_text, row_id = raw.split("|", 1)
        time = datetime.fromisoformat(time_text)
        if time.tzinfo is None or not row_id:
            raise ValueError
    except (ValueError, UnicodeDecodeError) as exc:
        raise BadRequest("Invalid cursor") from exc
    return time, row_id
