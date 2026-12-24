"""Weight-budgeted Binance Spot REST rate limiter & retry guard (2026 spec)."""
from __future__ import annotations
import random
import threading
import time
from dataclasses import dataclass, field
from typing import Dict, Optional


def agg_trades_weight(limit: int = 500) -> int:
    """Dynamic REQUEST_WEIGHT cost mirroring Binance Spot REST docs (2026).

    Note: /api/v3/aggTrades base weight increased from 2 to 4 (Mar 2025 notice)
    and scales with limit up to higher brackets on catalog endpoints.
    Uses conservative ceiling so callers stay safely inside 1-min IP budgets.
    """
    if limit <= 100:
        return 5
    if limit <= 500:
        return 25
    if limit <= 1000:
        return 50
    if limit <= 5000:
        return 250
    return 500


def klines_weight(limit: int = 500) -> int:
    """Conservative weight for /api/v3/klines (standard Spot weight = 2)."""
    if limit <= 1000:
        return 2
    raise ValueError(f"Binance /api/v3/klines max limit is 1000, got {limit}")


@dataclass
class BudgetState:
    max_weight_per_min: int = 6000
    max_raw_per_5min: int = 61000
    safety_ratio: float = 0.85
    weight_used: int = 0
    raw_used: int = 0
    window_start: Optional[float] = None
    raw_window_start: Optional[float] = None
    banned_until: float = 0.0
    cooldown_until: float = 0.0
    clock_offset_ms: int = 0
    _lock: threading.RLock = field(default_factory=threading.RLock, repr=False)

    def _roll_windows(self, now: float) -> None:
        if self.window_start is None or (now - self.window_start) >= 60.0:
            self.weight_used = 0
            self.window_start = now
        if self.raw_window_start is None or (now - self.raw_window_start) >= 300.0:
            self.raw_used = 0
            self.raw_window_start = now

    def can_consume(self, weight: int, now: Optional[float] = None) -> tuple[bool, float]:
        """Return (allowed, retry_after_seconds)."""
        now = time.monotonic() if now is None else now
        with self._lock:
            self._roll_windows(now)
            if now < self.banned_until:
                return False, self.banned_until - now
            if now < self.cooldown_until:
                return False, self.cooldown_until - now
            eff_weight = int(self.max_weight_per_min * self.safety_ratio)
            eff_raw = int(self.max_raw_per_5min * self.safety_ratio)
            if self.weight_used + weight > eff_weight:
                return False, max(0.05, 60.0 - (now - self.window_start))
            if self.raw_used + 1 > eff_raw:
                return False, max(0.05, 300.0 - (now - self.raw_window_start))
            return True, 0.0

    def consume(self, weight: int, now: Optional[float] = None) -> None:
        now = time.monotonic() if now is None else now
        with self._lock:
            self._roll_windows(now)
            allowed, wait = self.can_consume(weight, now=now)
            if not allowed:
                raise RuntimeError(f"Rate limit guard blocked request; retry_after={wait:.2f}s")
            self.weight_used += weight
            self.raw_used += 1

    def record_http_status(
        self,
        status_code: int,
        headers: Optional[Dict[str, str]] = None,
        error_code: Optional[int] = None,
        now: Optional[float] = None,
    ) -> float:
        """Handle Binance 429, 418 IP ban, -1003 weight breach, -1021 clock drift."""
        now = time.monotonic() if now is None else now
        headers = {k.lower(): v for k, v in (headers or {}).items()}
        with self._lock:
            if "x-mbx-used-weight-1m" in headers:
                try:
                    self.weight_used = max(self.weight_used, int(headers["x-mbx-used-weight-1m"]))
                except ValueError:
                    pass
            retry_after = float(headers.get("retry-after", "0") or 0)
            if status_code == 418:
                pause = max(retry_after, 120.0)
                self.banned_until = max(self.banned_until, now + pause)
                return pause
            if status_code == 429 or error_code == -1003:
                pause = max(retry_after, 10.0)
                self.cooldown_until = max(self.cooldown_until, now + pause)
                return pause
            if error_code == -1021:
                # Signal caller to resync clock via /api/v3/time before single retry
                return 0.0
            return 0.0

    @staticmethod
    def backoff_delay(attempt: int, base: float = 0.5, cap: float = 30.0, seed: Optional[int] = None) -> float:
        rng = random.Random(seed) if seed is not None else random
        exp = min(cap, base * (2 ** max(0, attempt)))
        return exp * rng.uniform(0.5, 1.0)
