"""In-process realtime SSE event broker, TTL response cache, and rate limiter."""

from __future__ import annotations

import asyncio
import json
import threading
import time
from collections import defaultdict, deque
from dataclasses import dataclass, field
from typing import Any


@dataclass
class Subscriber:
    role: str
    user_id: int
    team_id: int | None
    queue: asyncio.Queue[str]
    loop: asyncio.AbstractEventLoop


class RealtimeEventBroker:
    """Thread-safe role-filtered pub/sub broker feeding Server-Sent Events."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._subs: list[Subscriber] = []

    def subscribe(
        self,
        *,
        role: str,
        user_id: int,
        team_id: int | None,
        loop: asyncio.AbstractEventLoop,
    ) -> Subscriber:
        sub = Subscriber(
            role=role,
            user_id=user_id,
            team_id=team_id,
            queue=asyncio.Queue(maxsize=100),
            loop=loop,
        )
        with self._lock:
            self._subs.append(sub)
        return sub

    def unsubscribe(self, sub: Subscriber) -> None:
        with self._lock:
            self._subs = [s for s in self._subs if s is not sub]

    def publish(
        self,
        event_type: str,
        payload: dict[str, Any],
        *,
        target_roles: set[str] | None = None,
        target_user_id: int | None = None,
        target_team_id: int | None = None,
    ) -> None:
        frame = json.dumps(
            {
                "type": event_type,
                "payload": payload,
                "ts": time.time(),
            }
        )
        with self._lock:
            subs = list(self._subs)
        for sub in subs:
            if target_roles is not None and sub.role not in target_roles:
                continue
            if target_user_id is not None and sub.user_id != target_user_id:
                continue
            if (
                target_team_id is not None
                and sub.role == "EMERGENCY_TEAM"
                and sub.team_id != target_team_id
            ):
                continue

            def _push(q: asyncio.Queue[str] = sub.queue, msg: str = frame) -> None:
                if q.full():
                    try:
                        q.get_nowait()
                    except asyncio.QueueEmpty:
                        pass
                try:
                    q.put_nowait(msg)
                except asyncio.QueueFull:
                    pass

            try:
                sub.loop.call_soon_threadsafe(_push)
            except RuntimeError:
                pass


@dataclass
class TTLCache:
    """Simple thread-safe TTL cache for read-heavy spatial endpoints."""

    ttl_seconds: float = 15.0
    _lock: threading.Lock = field(default_factory=threading.Lock)
    _store: dict[str, tuple[float, Any]] = field(default_factory=dict)

    def get(self, key: str) -> Any | None:
        now = time.monotonic()
        with self._lock:
            item = self._store.get(key)
            if item is None:
                return None
            exp, val = item
            if exp < now:
                self._store.pop(key, None)
                return None
            return val

    def set(self, key: str, value: Any, ttl_seconds: float | None = None) -> None:
        ttl = ttl_seconds if ttl_seconds is not None else self.ttl_seconds
        with self._lock:
            self._store[key] = (time.monotonic() + ttl, value)

    def clear(self, prefix: str | None = None) -> None:
        with self._lock:
            if prefix is None:
                self._store.clear()
            else:
                for k in [k for k in self._store if k.startswith(prefix)]:
                    self._store.pop(k, None)


class SlidingWindowLimiter:
    """Lightweight sliding-window rate limiter keyed by client IP + bucket."""

    def __init__(self, max_requests: int = 30, window_seconds: int = 60) -> None:
        self.max_requests = max_requests
        self.window_seconds = window_seconds
        self._lock = threading.Lock()
        self._buckets: dict[str, deque[float]] = defaultdict(deque)

    def allow(self, key: str) -> bool:
        now = time.monotonic()
        cutoff = now - self.window_seconds
        with self._lock:
            q = self._buckets[key]
            while q and q[0] < cutoff:
                q.popleft()
            if len(q) >= self.max_requests:
                return False
            q.append(now)
            return True


event_broker = RealtimeEventBroker()
response_cache = TTLCache(ttl_seconds=15.0)
auth_rate_limiter = SlidingWindowLimiter(max_requests=40, window_seconds=60)
