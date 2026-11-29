"""In-memory sliding-window rate limiter (single process; resets on restart).

Memory and CPU are bounded no matter how many distinct keys a client can invent (e.g. IPv6 rotation):
- keys live in an OrderedDict kept in least-recently-used order, so expiry only inspects the old end;
- expired keys are dropped by a time-based sweep (at most once per `sweep_interval`), which pops from the
  old end and stops at the first live key, so the cost is amortised O(1) per call;
- a hard cap (`max_keys`) evicts the least recently used key when a new one arrives. Under a flood this can
  forget a real client's counter (fail-open for that client); the alternative, refusing new keys, would let
  an attacker lock everyone else out of the dashboard.
"""

from __future__ import annotations

import threading
import time
from collections import OrderedDict, deque
from collections.abc import Callable

DEFAULT_MAX_KEYS = 10_000


class RateLimiter:
    def __init__(
        self,
        limit: int,
        window_seconds: float,
        clock: Callable[[], float] = time.monotonic,
        max_keys: int = DEFAULT_MAX_KEYS,
        sweep_interval: float | None = None,
    ) -> None:
        self.limit = limit
        self.window = window_seconds
        self.max_keys = max(1, max_keys)
        self._sweep_interval = min(window_seconds, 30.0) if sweep_interval is None else sweep_interval
        self._clock = clock
        self._hits: OrderedDict[str, deque[float]] = OrderedDict()
        self._last_sweep = clock()
        self._lock = threading.Lock()

    def __len__(self) -> int:
        return len(self._hits)

    def allow(self, key: str) -> bool:
        """Record a hit and return False when the key is over the limit."""
        now = self._clock()
        with self._lock:
            if now - self._last_sweep >= self._sweep_interval or now < self._last_sweep:
                self._sweep(now)
            q = self._hits.get(key)
            if q is None:
                while len(self._hits) >= self.max_keys:
                    self._hits.popitem(last=False)  # least recently used
                q = self._hits[key] = deque()
            else:
                self._hits.move_to_end(key)
            while q and now - q[0] >= self.window:
                q.popleft()
            if len(q) >= self.limit:
                return False
            q.append(now)
            return True

    def _sweep(self, now: float) -> None:
        """Drop expired keys from the least recently used end; stops at the first live key."""
        self._last_sweep = now
        hits = self._hits
        while hits:
            oldest = next(iter(hits))
            q = hits[oldest]
            if q and now - q[-1] < self.window:
                break
            del hits[oldest]
