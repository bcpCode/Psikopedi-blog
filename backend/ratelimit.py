"""Sliding-window rate limits stored in Redis.

Kept in Redis, so a limit holds across every worker process and instance.
Each key is a sorted set of event timestamps; events older than the window
drop out. Keys are keyed hashes (crypto.rate_limit_key), never raw e-mail
addresses or IPs, and expire with their window.

If Redis is unreachable the limiter raises, and the request fails (503)
instead of running unlimited: auth endpoints fail closed.
"""

import time
import uuid

import redis

from .crypto import rate_limit_key

PREFIX = "psikopedi:rl:"

# Atomically drop expired events, and either record a new one or report how
# long until the oldest one leaves the window.
_HIT = """
local key, now, window, limit, member = KEYS[1], tonumber(ARGV[1]), tonumber(ARGV[2]), tonumber(ARGV[3]), ARGV[4]
redis.call('ZREMRANGEBYSCORE', key, '-inf', now - window)
if redis.call('ZCARD', key) >= limit then
  local oldest = tonumber(redis.call('ZRANGE', key, 0, 0, 'WITHSCORES')[2])
  return math.max(1, math.ceil(oldest + window - now))
end
redis.call('ZADD', key, now, member)
redis.call('EXPIRE', key, math.ceil(window))
return 0
"""

_PEEK = """
local key, now, window, limit = KEYS[1], tonumber(ARGV[1]), tonumber(ARGV[2]), tonumber(ARGV[3])
redis.call('ZREMRANGEBYSCORE', key, '-inf', now - window)
if redis.call('ZCARD', key) >= limit then
  local oldest = tonumber(redis.call('ZRANGE', key, 0, 0, 'WITHSCORES')[2])
  return math.max(1, math.ceil(oldest + window - now))
end
return 0
"""


class RateLimiter:
    def __init__(self, client: redis.Redis, secret_key: str, clock=time.time):
        self.redis = client
        self._secret = secret_key
        self._clock = clock
        self._hit = client.register_script(_HIT)
        self._peek = client.register_script(_PEEK)

    def _key(self, scope: str, value: str) -> str:
        return f"{PREFIX}{scope}:{rate_limit_key(self._secret, value)}"

    def hit(self, scope: str, value: str, limit: int, window: int) -> int:
        """Count one event. Returns 0 if allowed, else seconds until the next one is."""
        return int(self._hit(keys=[self._key(scope, value)], args=[self._clock(), window, limit, uuid.uuid4().hex]))

    def blocked_for(self, scope: str, value: str, limit: int, window: int) -> int:
        """Seconds until `value` may try again (0 if not blocked), without counting an event."""
        return int(self._peek(keys=[self._key(scope, value)], args=[self._clock(), window, limit]))

    def record(self, scope: str, value: str, window: int) -> None:
        """Count one failure regardless of the limit (used after a failed attempt)."""
        key = self._key(scope, value)
        pipe = self.redis.pipeline()
        pipe.zadd(key, {uuid.uuid4().hex: self._clock()})
        pipe.expire(key, window)
        pipe.execute()

    def reset(self, scope: str, value: str) -> None:
        self.redis.delete(self._key(scope, value))
