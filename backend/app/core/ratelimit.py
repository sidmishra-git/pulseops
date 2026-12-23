"""A simple "fixed window" rate limit: count attempts in Redis and expire the counter."""

import logging

import redis

from app.core.errors import TooManyRequests
from app.core.redis_client import get_redis

logger = logging.getLogger(__name__)


def limit(key: str, max_hits: int, window_seconds: int) -> None:
    full_key = f"pulseops:ratelimit:{key}"
    try:
        pipe = get_redis().pipeline()
        pipe.incr(full_key)
        pipe.expire(full_key, window_seconds, nx=True)  # start the window on the first hit
        hits = pipe.execute()[0]
    except redis.RedisError:
        # Choice: if Redis is down, people can still log in. See the notes for the tradeoff.
        logger.warning("rate limit skipped because Redis is unavailable")
        return
    if hits > max_hits:
        raise TooManyRequests("Too many attempts. Please wait a few minutes and try again.")
