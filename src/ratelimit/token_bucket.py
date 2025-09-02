from __future__ import annotations
import time
import threading
from dataclasses import dataclass, field
from typing import Tuple, Dict

@dataclass
class TokenBucket:
    capacity: float
    refill_per_sec: float
    tokens: float = field(init=False)
    last_refill: float = field(default_factory=time.time)
    lock: threading.Lock = field(default_factory=threading.Lock, repr=False, compare=False)

    def __post_init__(self) -> None:
        self.tokens = float(self.capacity)

    def _refill(self, now: float) -> None:
        elapsed = max(0.0, now - self.last_refill)
        if elapsed > 0.0:
            self.tokens = min(self.capacity, self.tokens + elapsed * self.refill_per_sec)
            self.last_refill = now

    def try_consume(self, cost: float = 1.0) -> Tuple[bool, float]:
        if cost <= 0:
            return True, self.tokens
        with self.lock:
            now = time.time()
            self._refill(now)
            if self.tokens >= cost:
                self.tokens -= cost
                return True, self.tokens
            return False, self.tokens

@dataclass
class BucketStore:
    capacity: float
    refill_per_sec: float
    _buckets: Dict[str, TokenBucket] = field(default_factory=dict)
    lock: threading.Lock = field(default_factory=threading.Lock, repr=False, compare=False)

    def get_bucket(self, user_id: str) -> TokenBucket:
        with self.lock:
            b = self._buckets.get(user_id)
            if b is None:
                b = TokenBucket(capacity=self.capacity, refill_per_sec=self.refill_per_sec)
                self._buckets[user_id] = b
            return b

    def allow(self, user_id: str, cost: float = 1.0) -> bool:
        return self.get_bucket(user_id).try_consume(cost)[0]