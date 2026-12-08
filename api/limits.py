"""Per-organisation limits, so one client cannot crowd out the others or run up
a large bill by mistake.

Settings (environment, or the .env file the server reads); 0 turns a limit off:
  ORG_MAX_ACTIVE_RUNS       runs queued or running at once (default 3)
  ORG_MAX_REQUESTS_PER_DAY  model requests in runs started in the last 24 hours
                            (tasks x models; default 20000)
  ORG_MAX_SETS_PER_DAY      task sets created in the last 24 hours (default 50)
  ORG_API_PER_MINUTE        signed-in API calls per minute (default 600)

The per-minute count is kept in the API process's memory; the others are read
from the database, so they hold across restarts and several API processes.
"""

from __future__ import annotations

import os
import threading
import time
from collections import defaultdict, deque
from datetime import timedelta

from fastapi import HTTPException
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from api.db import utcnow
from api.models import Run, TaskSet

DEFAULTS = {
    "ORG_MAX_ACTIVE_RUNS": 3,
    "ORG_MAX_REQUESTS_PER_DAY": 20000,
    "ORG_MAX_SETS_PER_DAY": 50,
    "ORG_API_PER_MINUTE": 600,
    "ORG_MAX_SCHEDULES": 20,
    "ORG_MAX_WEBHOOKS": 10,
}
ACTIVE = ("queued", "running")


def setting(name: str) -> int:
    raw = os.environ.get(name)
    if raw is None:
        from api.main import settings  # the .env file the API reads

        raw = settings().get(name)
    try:
        return max(0, int(raw)) if raw not in (None, "") else DEFAULTS[name]
    except ValueError:
        return DEFAULTS[name]


class Limiter:
    """At most `limit` events per key in any rolling window."""

    def __init__(self, window: float = 3600.0):
        self.window, self.hits, self.lock = window, defaultdict(deque), threading.Lock()

    def take(self, key: str, n: int, limit: int) -> tuple[bool, int]:
        now = time.monotonic()
        with self.lock:
            q = self.hits[key]
            while q and now - q[0] > self.window:
                q.popleft()
            if len(q) + n > limit:
                return False, max(0, limit - len(q))
            q.extend([now] * n)
            return True, limit - len(q)

    def retry_after(self, key: str) -> int:
        with self.lock:
            q = self.hits.get(key)
            return max(1, int(self.window - (time.monotonic() - q[0])) + 1) if q else 1


api_calls = Limiter(window=60.0)


def too_many(message: str, retry_after: int | None = None) -> HTTPException:
    headers = {"Retry-After": str(retry_after)} if retry_after else None
    return HTTPException(429, message, headers=headers)


def check_api_call(org_id: int) -> None:
    limit = setting("ORG_API_PER_MINUTE")
    if limit and not api_calls.take(f"org:{org_id}", 1, limit)[0]:
        raise too_many(f"Your organisation made more than {limit} API calls in a minute; slow down and retry",
                       api_calls.retry_after(f"org:{org_id}"))


def check_new_run(db: Session, org_id: int, requests: int) -> None:
    active_limit = setting("ORG_MAX_ACTIVE_RUNS")
    if active_limit:
        active = db.scalar(select(func.count(Run.id)).where(Run.org_id == org_id, Run.status.in_(ACTIVE)))
        if active >= active_limit:
            raise too_many(f"Your organisation already has {active} runs queued or running (the limit is "
                           f"{active_limit}); wait for one to finish or cancel one")
    day_limit = setting("ORG_MAX_REQUESTS_PER_DAY")
    if day_limit:
        used = db.scalar(select(func.coalesce(func.sum(Run.total), 0)).where(
            Run.org_id == org_id, Run.created_at > utcnow() - timedelta(days=1)))
        if requests and used + requests > day_limit:
            raise too_many(f"This run needs {requests} model requests, and your organisation has "
                           f"{max(0, day_limit - used)} left of its {day_limit} for the last 24 hours; "
                           "choose a smaller set or fewer models, or wait")


def check_new_set(db: Session, org_id: int) -> None:
    limit = setting("ORG_MAX_SETS_PER_DAY")
    if limit:
        made = db.scalar(select(func.count(TaskSet.id)).where(
            TaskSet.org_id == org_id, TaskSet.created_at > utcnow() - timedelta(days=1)))
        if made >= limit:
            raise too_many(f"Your organisation created {made} task sets in the last 24 hours (the limit is {limit})")
