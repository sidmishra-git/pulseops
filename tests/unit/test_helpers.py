"""Small pure helpers: passwords, tokens, cursors, scheduling and settings."""

from datetime import UTC, datetime, timedelta

import pytest

from app.config import Settings
from app.core import security
from app.core.errors import BadRequest
from app.core.pagination import decode_cursor, encode_cursor
from app.scheduler.main import next_slot


def test_password_hash_is_salted_and_verifiable():
    first, second = security.hash_password("secret123"), security.hash_password("secret123")
    assert first != second and first.startswith("$argon2id$")
    assert security.verify_password("secret123", first)
    assert not security.verify_password("wrong", first)
    assert not security.verify_password("secret123", None)  # unknown user


def test_tokens_are_random_and_only_the_hash_is_stable():
    assert security.new_token() != security.new_token()
    assert security.hash_token("abc") == security.hash_token("abc")
    assert len(security.hash_token("abc")) == 64


def test_cursor_round_trip():
    now = datetime.now(UTC)
    assert decode_cursor(encode_cursor(now, 42)) == (now, "42")


@pytest.mark.parametrize("bad", ["", "abc", "!!!!", "bm90LWEtY3Vyc29y"])
def test_bad_cursor(bad):
    with pytest.raises(BadRequest):
        decode_cursor(bad)


def test_next_slot_keeps_rhythm_and_skips_after_an_outage():
    now = datetime(2026, 1, 1, 12, 0, tzinfo=UTC)
    on_time = now - timedelta(seconds=1)
    assert next_slot(on_time, 60, now) == on_time + timedelta(seconds=60)
    very_late = now - timedelta(hours=3)  # scheduler was down: do not run 180 old checks
    assert next_slot(very_late, 60, now) == now + timedelta(seconds=60)


def test_settings_normalise_hosting_provider_urls():
    settings = Settings(
        database_url="postgres://u:p@host/db", redis_url="rediss://:p@host:6379"
    )
    assert settings.database_url == "postgresql+psycopg://u:p@host/db"
    assert settings.redis_url.endswith("?ssl_cert_reqs=required")
