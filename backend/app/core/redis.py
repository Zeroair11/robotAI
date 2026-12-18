from __future__ import annotations

import logging
import time
from collections import defaultdict
from typing import Any

from redis.asyncio import Redis

from app.core.config import get_settings

logger = logging.getLogger(__name__)


class InMemoryRedis:
    """Async Redis-compatible in-memory fallback for isolated tests or degraded mode."""

    def __init__(self) -> None:
        self._kv: dict[str, tuple[str, float | None]] = {}
        self._zsets: dict[str, dict[str, float]] = defaultdict(dict)

    def _cleanup_kv(self, key: str) -> None:
        item = self._kv.get(key)
        if item and item[1] is not None and item[1] <= time.time():
            self._kv.pop(key, None)

    async def ping(self) -> bool:
        return True

    async def get(self, key: str) -> str | None:
        self._cleanup_kv(key)
        item = self._kv.get(key)
        return item[0] if item else None

    async def set(self, key: str, value: str, ex: int | None = None) -> bool:
        expires_at = (time.time() + ex) if ex is not None else None
        self._kv[key] = (str(value), expires_at)
        return True

    async def delete(self, *keys: str) -> int:
        deleted = 0
        for key in keys:
            if key in self._kv:
                del self._kv[key]
                deleted += 1
            if key in self._zsets:
                del self._zsets[key]
                deleted += 1
        return deleted

    async def incrby(self, key: str, amount: int = 1) -> int:
        self._cleanup_kv(key)
        current = int((await self.get(key)) or "0")
        new_val = current + amount
        exp = self._kv[key][1] if key in self._kv else None
        self._kv[key] = (str(new_val), exp)
        return new_val

    async def expire(self, key: str, seconds: int) -> bool:
        if key in self._kv:
            self._kv[key] = (self._kv[key][0], time.time() + seconds)
            return True
        return key in self._zsets

    async def zremrangebyscore(self, key: str, min_score: float, max_score: float) -> int:
        zset = self._zsets.get(key)
        if not zset:
            return 0
        to_remove = [m for m, s in zset.items() if min_score <= s <= max_score]
        for m in to_remove:
            del zset[m]
        return len(to_remove)

    async def zadd(self, key: str, mapping: dict[str, float]) -> int:
        zset = self._zsets[key]
        added = 0
        for member, score in mapping.items():
            if member not in zset:
                added += 1
            zset[member] = float(score)
        return added

    async def zcard(self, key: str) -> int:
        return len(self._zsets.get(key, {}))

    async def zrange(self, key: str, start: int, end: int, withscores: bool = False) -> list[Any]:
        zset = self._zsets.get(key, {})
        items = sorted(zset.items(), key=lambda kv: kv[1])
        slice_end = None if end == -1 else end + 1
        selected = items[start:slice_end]
        if withscores:
            return selected
        return [m for m, _ in selected]

    async def aclose(self) -> None:
        return None


_redis_client: Redis | InMemoryRedis | None = None


async def init_redis(redis_url: str | None = None, *, use_memory: bool = False) -> Redis | InMemoryRedis:
    global _redis_client
    if use_memory:
        _redis_client = InMemoryRedis()
        return _redis_client

    url = redis_url or get_settings().redis_url
    client = Redis.from_url(url, encoding="utf-8", decode_responses=True, socket_connect_timeout=3)
    try:
        await client.ping()
        _redis_client = client
        logger.info("Connected to Redis at %s", url)
    except Exception as exc:
        logger.warning("Redis unavailable (%s); falling back to InMemoryRedis", exc)
        await client.aclose()
        _redis_client = InMemoryRedis()
    return _redis_client


def get_redis() -> Redis | InMemoryRedis:
    global _redis_client
    if _redis_client is None:
        _redis_client = InMemoryRedis()
    return _redis_client


def set_redis_client(client: Redis | InMemoryRedis) -> None:
    global _redis_client
    _redis_client = client


async def close_redis() -> None:
    global _redis_client
    if _redis_client is not None:
        await _redis_client.aclose()
        _redis_client = None
