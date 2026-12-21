"""Abuse limits, kept in memory.

This is accurate because app.yaml runs exactly one instance. Counters restart
with the instance, which only makes the limits more lenient for a moment.
"""

import math
import threading
import time
from datetime import datetime, time as dtime, timedelta
from zoneinfo import ZoneInfo

# Firestore's free daily quota resets at midnight Pacific time.
QUOTA_TZ = ZoneInfo("America/Los_Angeles")


class Limited(Exception):
    def __init__(self, reason, message, retry_after):
        super().__init__(message)
        self.reason = reason  # "requests", "paused" or "new_lists"
        self.message = message
        self.retry_after = max(1, math.ceil(retry_after))


class Limiter:
    def __init__(self, reads_per_minute=120, writes_per_minute=30,
                 new_lists_per_day=20, daily_writes=15000, clock=time.time):
        self.per_minute = {"read": reads_per_minute, "write": writes_per_minute}
        self.new_lists_per_day = new_lists_per_day
        self.daily_writes = daily_writes
        self.clock = clock
        self._lock = threading.Lock()
        self._minutes = {}    # (kind, user id) -> (minute number, count)
        self._new_lists = {}  # user id -> lists created today
        self._writes = 0      # Firestore writes today, all users
        self._day = None

    def check_request(self, user_id, kind):
        """kind is "read" or "write"; raises Limited past the per-minute limit."""
        with self._lock:
            now = self._roll()
            minute = int(now // 60)
            key = (kind, user_id)
            start, count = self._minutes.get(key, (minute, 0))
            if start != minute:
                count = 0
            if count >= self.per_minute[kind]:
                raise Limited("requests", "Too many requests. Try again in a minute.", 60 - now % 60)
            self._minutes[key] = (minute, count + 1)

    def reserve_writes(self, n):
        """Counts n Firestore writes against the daily cap, or raises Limited."""
        with self._lock:
            now = self._roll()
            if self._writes + n > self.daily_writes:
                raise Limited("paused", "Changes are paused until tomorrow: the daily limit is reached.",
                              self._until_reset(now))
            self._writes += n

    def may_create_list(self, user_id):
        with self._lock:
            self._roll()
            return self._new_lists.get(user_id, 0) < self.new_lists_per_day

    def list_created(self, user_id):
        with self._lock:
            self._roll()
            self._new_lists[user_id] = self._new_lists.get(user_id, 0) + 1

    def new_list_refused(self):
        return Limited("new_lists", "Too many new lists today. Try again tomorrow.",
                       self._until_reset(self.clock()))

    def _roll(self):
        """Resets daily counters at midnight Pacific and drops old minutes."""
        now = self.clock()
        day = datetime.fromtimestamp(now, QUOTA_TZ).date()
        if day != self._day:
            self._day = day
            self._new_lists.clear()
            self._writes = 0
        if len(self._minutes) > 10000:
            minute = int(now // 60)
            self._minutes = {k: v for k, v in self._minutes.items() if v[0] == minute}
        return now

    @staticmethod
    def _until_reset(now):
        today = datetime.fromtimestamp(now, QUOTA_TZ).date()
        midnight = datetime.combine(today + timedelta(days=1), dtime(), QUOTA_TZ)
        return midnight.timestamp() - now
