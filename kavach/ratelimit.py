"""Rate limiting: stops one visitor from using up the LLM quota.

Why
---
When Kavach is public, every message is paid for by the owner's LLM API key.
Without a limit, one script could send thousands of messages, use up the free
quota (or run up a bill) and leave the site broken for everyone else. So each
visitor, recognised by IP address, may send a few messages per minute and per
day. After that Kavach answers 429 "please wait" until the window has passed.

How (a sliding window)
----------------------
For each IP address Kavach keeps the times of its messages from the last 24
hours. A new message is allowed only if fewer than `per_minute` of those are
from the last 60 seconds and fewer than `per_day` from the last 24 hours.

Limits
------
The counts live in the memory of one running server. On Vercel several copies
may run at once, each counting on its own, and a restart forgets everything:
this is a speed bump, not a wall. Vercel's firewall (one free rate-limit rule)
counts across all copies and is the stronger layer. Also, people sharing one
network (a college Wi-Fi) share one IP address, and so one limit.
"""
import time
from collections import deque

MINUTE = 60
DAY = 24 * 60 * 60


class RateLimiter:
    def __init__(self, per_minute: int, per_day: int, clock=time.monotonic):
        self.per_minute = per_minute  # 0 means no limit
        self.per_day = per_day        # 0 means no limit
        self._clock = clock           # replaceable, so tests need not wait
        self._hits: dict[str, deque[float]] = {}
        self._checks = 0

    def check(self, key: str) -> float | None:
        """Record a message from `key` (an IP address) if it is allowed.

        Returns None when allowed, otherwise how many seconds to wait.
        """
        now = self._clock()
        self._forget_quiet_visitors(now)

        hits = self._hits.setdefault(key, deque())
        while hits and now - hits[0] >= DAY:  # older than a day: no longer counts
            hits.popleft()

        if self.per_day and len(hits) >= self.per_day:
            return hits[0] + DAY - now  # wait until the oldest message is a day old

        last_minute = [t for t in hits if now - t < MINUTE]
        if self.per_minute and len(last_minute) >= self.per_minute:
            return last_minute[0] + MINUTE - now

        hits.append(now)
        return None

    def _forget_quiet_visitors(self, now: float) -> None:
        """Every 1000 checks, drop visitors silent for a day, so memory stays small."""
        self._checks += 1
        if self._checks % 1000:
            return
        for key in [k for k, hits in self._hits.items() if not hits or now - hits[-1] >= DAY]:
            del self._hits[key]
