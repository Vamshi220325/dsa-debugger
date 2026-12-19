"""Redis: a cache for per-problem artifacts, and a per-client rate limiter.

Both degrade gracefully: if Redis is down, the cache just misses and the rate
limiter lets requests through (fail-open), and the error is logged. Losing a
cache must never take the whole service down.
"""

from __future__ import annotations

import json
import logging
import time
import uuid

import redis

log = logging.getLogger(__name__)


class ArtifactCache:
    """Stores the validated spec, brute forces and generator for a problem.

    The key is a hash of the statement and samples, so the same problem pasted
    by different users hits the same entry. Entries expire after `ttl_s`;
    bumping the "v1" in the key invalidates everything after a prompt change.
    """

    def __init__(self, client: redis.Redis, ttl_s: int):
        self.r = client
        self.ttl_s = ttl_s
        self.hits = 0
        self.misses = 0

    def get(self, key: str) -> dict | None:
        try:
            raw = self.r.get(key)
        except redis.RedisError as exc:
            log.warning("cache get failed: %s", exc)
            return None
        if raw is None:
            self.misses += 1
            return None
        self.hits += 1
        return json.loads(raw)

    def set(self, key: str, value: dict) -> None:
        try:
            self.r.set(key, json.dumps(value), ex=self.ttl_s)
        except redis.RedisError as exc:
            log.warning("cache set failed: %s", exc)


# Sliding-window log, done atomically inside Redis with a Lua script:
# 1. drop timestamps older than the window, 2. count the rest,
# 3. if under the limit, record this request. Running all three as one
# script means two concurrent requests can never both take the last slot.
_SLIDING_WINDOW = """
local key, now, window, limit, member = KEYS[1], tonumber(ARGV[1]), tonumber(ARGV[2]), tonumber(ARGV[3]), ARGV[4]
redis.call('ZREMRANGEBYSCORE', key, 0, now - window)
local count = redis.call('ZCARD', key)
if count >= limit then
  local oldest = redis.call('ZRANGE', key, 0, 0, 'WITHSCORES')[2]
  return {0, count, tostring(tonumber(oldest) + window - now)}
end
redis.call('ZADD', key, now, member)
redis.call('PEXPIRE', key, window)
return {1, count + 1, '0'}
"""


class RateLimiter:
    def __init__(self, client: redis.Redis, limit: int, window_s: int = 3600):
        self.r = client
        self.limit = limit
        self.window_ms = window_s * 1000
        self.script = client.register_script(_SLIDING_WINDOW)

    def allow(self, client_id: str) -> tuple[bool, int, float]:
        """Returns (allowed, requests in window, seconds until a slot frees up)."""
        now_ms = int(time.time() * 1000)
        try:
            ok, count, retry_ms = self.script(
                keys=[f"ratelimit:{client_id}"],
                args=[now_ms, self.window_ms, self.limit, f"{now_ms}-{uuid.uuid4().hex[:8]}"],
            )
        except redis.RedisError as exc:
            log.warning("rate limiter unavailable, allowing request: %s", exc)
            return True, 0, 0.0
        return bool(ok), int(count), float(retry_ms) / 1000


def connect(url: str) -> redis.Redis:
    return redis.Redis.from_url(url, socket_timeout=2, socket_connect_timeout=2)
