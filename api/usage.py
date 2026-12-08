"""Usage: what each organisation used, per day, for reports and billing.

Counted where the work is recorded, in the same transaction (meter()):
  model_requests, model_errors, input_tokens, output_tokens  per recorded reply
  tasks_checked, tasks_built                                  per task set built

Totals are kept when runs are deleted by retention, and removed with the
organisation. Billing is not built in: the monthly totals here (and the
operator export across organisations) are what an invoicing system or a
payment provider's usage records would be fed from.
"""

from __future__ import annotations

from datetime import UTC, date, datetime, timedelta
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import select
from sqlalchemy.dialects import postgresql, sqlite
from sqlalchemy.orm import Session

from api.auth import DB, Actor, Admin, current_actor
from api.controls import csv_response
from api.models import Organization, UsageDaily

METRICS = {
    "model_requests": "Model requests",
    "model_errors": "Failed model requests (included in requests)",
    "input_tokens": "Input tokens",
    "output_tokens": "Output tokens",
    "tasks_checked": "Tasks drawn and checked",
    "tasks_built": "Tasks kept in task sets",
}


def today() -> date:
    return datetime.now(UTC).date()


def meter(s: Session, org_id: int, amounts: dict[str, int], day: date | None = None) -> None:
    """Add to today's totals. Part of the caller's transaction: it commits."""
    rows = [{"org_id": org_id, "day": day or today(), "metric": m, "quantity": int(q)}
            for m, q in amounts.items() if q]
    if not rows:
        return
    insert = postgresql.insert if s.get_bind().dialect.name == "postgresql" else sqlite.insert
    stmt = insert(UsageDaily).values(rows)
    s.execute(stmt.on_conflict_do_update(index_elements=["org_id", "day", "metric"],
                                         set_={"quantity": UsageDaily.quantity + stmt.excluded.quantity}))


def _month(d: date) -> str:
    return f"{d.year:04d}-{d.month:02d}"


def _month_start(month: str) -> date:
    try:
        y, m = (int(x) for x in month.split("-"))
        return date(y, m, 1)
    except ValueError:
        raise HTTPException(422, "A month looks like 2026-12") from None


def _next_month(d: date) -> date:
    return date(d.year + d.month // 12, d.month % 12 + 1, 1)


def totals(db: Session, org_id: int | None, start: date, end: date, by: str) -> dict:
    """{period: {metric: quantity}} between start (included) and end (excluded)."""
    q = select(UsageDaily.org_id, UsageDaily.day, UsageDaily.metric, UsageDaily.quantity).where(
        UsageDaily.day >= start, UsageDaily.day < end)
    if org_id is not None:
        q = q.where(UsageDaily.org_id == org_id)
    out: dict = {}
    for oid, day, metric, qty in db.execute(q):
        key = {"month": _month(day), "day": day.isoformat(), "org": oid}[by]
        cell = out.setdefault(key, dict.fromkeys(METRICS, 0))
        cell[metric] = cell.get(metric, 0) + qty
    return out


router = APIRouter(prefix="/api/v1")


@router.get("/org/usage")
def org_usage(actor: Admin, db: DB, months: int = Query(12, ge=1, le=36), month: str | None = None):
    """Monthly totals for the last `months` months, and the days of `month`
    (default: this month)."""
    now = today()
    first = date(now.year, now.month, 1)
    start = first
    for _ in range(months - 1):
        start = date(start.year - (start.month == 1), (start.month - 2) % 12 + 1, 1)
    by_month = totals(db, actor.org_id, start, _next_month(first), "month")
    shown = _month_start(month) if month else first
    by_day = totals(db, actor.org_id, shown, _next_month(shown), "day")
    m = start
    rows = []
    while m <= first:
        rows.append({"month": _month(m), **by_month.get(_month(m), dict.fromkeys(METRICS, 0))})
        m = _next_month(m)
    return {"metrics": METRICS, "months": rows[::-1], "month": _month(shown),
            "days": [{"day": d, **v} for d, v in sorted(by_day.items())]}


@router.get("/org/usage.csv")
def org_usage_csv(actor: Admin, db: DB, since: date | None = None, until: date | None = None):
    """Daily totals, both days included (default: this month so far)."""
    start = since or date(today().year, today().month, 1)
    end = (until or today()) + timedelta(days=1)
    rows = totals(db, actor.org_id, start, end, "day")
    return csv_response(["day", *METRICS], [[d, *(v[m] for m in METRICS)] for d, v in sorted(rows.items())],
                        f"usage-{actor.org_id}-{start}-{end - timedelta(days=1)}.csv")


def _operator(actor: Annotated[Actor, Depends(current_actor)]) -> Actor:
    if actor.via != "admin":
        raise HTTPException(403, "This needs the server's admin token")
    return actor


Operator = Annotated[Actor, Depends(_operator)]


@router.get("/operator/usage.csv")
def operator_usage(db: DB, actor: Operator, month: str | None = None):
    """Every organisation's totals for one month (default: last month), for
    invoicing. Needs the admin token: it spans organisations."""
    if month:
        start = _month_start(month)
    else:
        first = date(today().year, today().month, 1)
        start = date(first.year - (first.month == 1), (first.month - 2) % 12 + 1, 1)
    rows = totals(db, None, start, _next_month(start), "org")
    names = dict(db.execute(select(Organization.id, Organization.name)).all())
    return csv_response(["month", "org_id", "organisation", *METRICS],
                        [[_month(start), oid, names.get(oid, "(deleted)"), *(v[m] for m in METRICS)]
                         for oid, v in sorted(rows.items())],
                        f"usage-all-{_month(start)}.csv")
