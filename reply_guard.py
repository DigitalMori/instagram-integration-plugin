"""Limits on the automatic replies (SRP: no HTTP, no Instagram API).

Meta redelivers webhook events and anybody can comment or message the account as often as they like, so an
auto-reply needs three limits or the account is flooded (and Instagram restricts accounts that spam):

- an event is answered at most once (redelivery),
- a person gets at most one automatic reply per hour,
- the account sends at most ``MAX_REPLIES_PER_HOUR`` automatic replies per hour, whoever writes.
"""

import hashlib
import threading
import time
from collections import OrderedDict
from typing import Callable, Dict, Optional, Protocol

SENDER_WINDOW_SECONDS = 3600
EVENT_TTL_SECONDS = 7 * 86400
MAX_REPLIES_PER_HOUR = 100
MAX_REMEMBERED_EVENTS = 10_000


class IReplyGuard(Protocol):
    def claim_event(self, key: str) -> bool:
        """True the first time this event is seen."""

    def allow_reply(self, sender: str) -> bool:
        """True when ``sender`` (may be empty) and the account are both within their hourly allowance; consumes it."""


def _short(prefix: str, value: str) -> str:
    return f"{prefix}:{hashlib.sha256(value.encode('utf-8')).hexdigest()[:40]}"


class SharedReplyGuard:
    """Counts in the core's shared single-use store: the limits hold across worker processes and restarts."""

    def __init__(self, store: Optional[object] = None, clock: Callable[[], float] = time.time,
                 max_per_hour: int = MAX_REPLIES_PER_HOUR) -> None:
        if store is None:
            from app.core.security import token_revocation_service

            store = token_revocation_service
        self._store, self._clock, self._max = store, clock, max_per_hour

    def claim_event(self, key: str) -> bool:
        return bool(self._store.claim(_short("ig-event", key), expires_at=self._clock() + EVENT_TTL_SECONDS))

    def allow_reply(self, sender: str) -> bool:
        now = self._clock()
        if sender and not self._store.claim(_short("ig-sender", sender), expires_at=now + SENDER_WINDOW_SECONDS):
            return False
        hour = int(now // 3600)
        for slot in range(self._max):
            if self._store.claim(f"ig-slot:{hour}:{slot}", expires_at=(hour + 1) * 3600 + 60):
                return True
        return False


class MemoryReplyGuard:
    """Same rules in process memory (tests, single-process use)."""

    def __init__(self, clock: Callable[[], float] = time.time, max_per_hour: int = MAX_REPLIES_PER_HOUR) -> None:
        self._clock, self._max = clock, max_per_hour
        self._events: "OrderedDict[str, None]" = OrderedDict()
        self._senders: Dict[str, float] = {}
        self._hour, self._count = -1, 0
        self._lock = threading.Lock()

    def claim_event(self, key: str) -> bool:
        with self._lock:
            if key in self._events:
                return False
            self._events[key] = None
            if len(self._events) > MAX_REMEMBERED_EVENTS:
                self._events.popitem(last=False)
            return True

    def allow_reply(self, sender: str) -> bool:
        now = self._clock()
        with self._lock:
            if sender and now - self._senders.get(sender, -SENDER_WINDOW_SECONDS) < SENDER_WINDOW_SECONDS:
                return False
            hour = int(now // 3600)
            if hour != self._hour:
                self._hour, self._count = hour, 0
            if self._count >= self._max:
                return False
            self._count += 1
            if sender:
                self._senders[sender] = now
            return True
