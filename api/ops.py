"""Operations: readiness, metrics, error tracking, housekeeping, and deleting an
organisation's data.

Settings (environment, or the .env file the server reads):
  METRICS_TOKEN          bearer token for GET /api/metrics; without it the
                         endpoint is off (404)
  SENTRY_DSN             send unexpected errors to Sentry (or a compatible
                         service such as GlitchTip); off when empty
  SENTRY_ENVIRONMENT     e.g. production or staging (default production)
  RUN_RETENTION_DAYS     delete runs (and their replies) that finished more than
                         this many days ago; 0 keeps them (default 0)
  AUDIT_RETENTION_DAYS   delete audit events older than this; 0 keeps them
                         (default 365)

Housekeeping runs in the worker about once an hour; it also always removes
expired sign-ins, used or expired links after 30 days, and finished jobs after
7 days.
"""

from __future__ import annotations

import hmac
import logging
import os
import re
import threading
import time
from collections import defaultdict
from datetime import timedelta

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import JSONResponse, PlainTextResponse
from sqlalchemy import delete, func, select, text
from sqlalchemy.orm import Session

from api import mailer
from api.db import session, utcnow
from api.models import (
    ApiToken,
    AuditEvent,
    Connection,
    Invitation,
    Job,
    Membership,
    Organization,
    Run,
    RunResult,
    Schedule,
    SsoConfig,
    TaskSet,
    UsageDaily,
    User,
    UserSession,
    Webhook,
    WebhookDelivery,
    WorkerBeat,
)

log = logging.getLogger("vtf.ops")
router = APIRouter()

WORKER_ALIVE = timedelta(seconds=60)  # a worker beats every 10 s
STUCK_AFTER = timedelta(minutes=10)  # a job queued this long with no worker taking it


def _int(name: str, default: int) -> int:
    try:
        return max(0, int(mailer._setting(name, str(default)) or default))
    except ValueError:
        return default


# ---------------------------------------------------------------- readiness
def head_revision() -> str | None:
    try:
        from alembic.config import Config
        from alembic.script import ScriptDirectory

        from api.main import ROOT

        cfg = Config(str(ROOT / "alembic.ini"))
        cfg.set_main_option("script_location", str(ROOT / "api" / "migrations"))
        return ScriptDirectory.from_config(cfg).get_current_head()
    except Exception:  # noqa: BLE001  alembic or its files missing: not checked
        return None


def readiness() -> tuple[bool, dict]:
    out: dict = {"database": "down", "migrations": "unknown", "workers": 0, "queue": {}}
    try:
        with session() as s:
            s.execute(text("SELECT 1"))
            out["database"] = "ok"
            try:
                current = s.execute(text("SELECT version_num FROM alembic_version")).scalar()
            except Exception:  # noqa: BLE001  tables made without migrations (tests)
                s.rollback()
                current = None
            head = head_revision()
            out["migrations"] = ("unknown" if current is None or head is None
                                 else "ok" if current == head else f"behind ({current}, need {head})")
            now = utcnow()
            out["workers"] = s.scalar(select(func.count()).select_from(WorkerBeat)
                                      .where(WorkerBeat.seen_at > now - WORKER_ALIVE))
            queued, oldest = s.execute(select(func.count(Job.id), func.min(Job.created_at))
                                       .where(Job.status == "queued")).one()
            running = s.scalar(select(func.count(Job.id)).where(Job.status == "running"))
            out["queue"] = {"queued": queued, "running": running,
                            "oldest_queued_seconds": int((now - oldest).total_seconds()) if oldest else 0}
    except Exception as exc:  # noqa: BLE001  reported, not raised
        out["error"] = type(exc).__name__
        return False, out
    problems = []
    if out["migrations"].startswith("behind"):
        problems.append("the database needs migrating")
    if out["workers"] == 0:
        problems.append("no worker is running")
    if out["queue"]["oldest_queued_seconds"] > STUCK_AFTER.total_seconds():
        problems.append("jobs have waited over 10 minutes")
    out["problems"] = problems
    return not problems, out


@router.get("/api/health/ready")
def ready():
    """For uptime monitors: 200 when the database, migrations and at least one
    worker are fine and no job is stuck; 503 with the reasons otherwise."""
    ok, out = readiness()
    out["status"] = "ok" if ok else "unavailable"
    return JSONResponse(out, status_code=200 if ok else 503)


def beat(name: str) -> None:
    with session() as s:
        row = s.get(WorkerBeat, name)
        if row is None:
            s.add(WorkerBeat(name=name))
        else:
            row.seen_at = utcnow()
        s.commit()


def forget_worker(name: str) -> None:
    with session() as s:
        s.execute(delete(WorkerBeat).where(WorkerBeat.name == name))
        s.commit()


# ------------------------------------------------------------------ metrics
BUCKETS = (0.05, 0.1, 0.25, 0.5, 1.0, 2.5, 5.0, 10.0)


class HttpMetrics:
    """Request counts and latency per route template, kept in this process."""

    def __init__(self):
        self.lock = threading.Lock()
        self.count: dict[tuple, int] = defaultdict(int)
        self.buckets: dict[tuple, list[int]] = defaultdict(lambda: [0] * (len(BUCKETS) + 1))
        self.sum: dict[tuple, float] = defaultdict(float)

    def observe(self, method: str, route: str, status: int, seconds: float) -> None:
        with self.lock:
            self.count[(method, route, str(status))] += 1
            key = (method, route)
            i = next((n for n, b in enumerate(BUCKETS) if seconds <= b), len(BUCKETS))
            self.buckets[key][i] += 1
            self.sum[key] += seconds


http_metrics = HttpMetrics()


async def metrics_middleware(request: Request, call_next):
    started = time.perf_counter()
    status = 500
    try:
        response = await call_next(request)
        status = response.status_code
        return response
    finally:
        route = request.scope.get("route")
        path = getattr(route, "path", None) or "unmatched"
        if path.startswith("/api"):
            http_metrics.observe(request.method, path, status, time.perf_counter() - started)


def _label(v) -> str:
    return str(v).replace("\\", "\\\\").replace('"', '\\"').replace("\n", " ")


def render_metrics() -> str:
    lines: list[str] = []

    def metric(name: str, kind: str, help_: str, samples: list[tuple[dict, float]]) -> None:
        lines.append(f"# HELP {name} {help_}")
        lines.append(f"# TYPE {name} {kind}")
        for labels, value in samples:
            lab = ",".join(f'{k}="{_label(v)}"' for k, v in labels.items())
            lines.append(f"{name}{{{lab}}} {value}" if lab else f"{name} {value}")

    with http_metrics.lock:
        counts = dict(http_metrics.count)
        buckets = {k: list(v) for k, v in http_metrics.buckets.items()}
        sums = dict(http_metrics.sum)
    metric("vtf_http_requests_total", "counter", "API requests by route and status",
           [({"method": m, "route": r, "status": s}, n) for (m, r, s), n in sorted(counts.items())])
    lines.append("# HELP vtf_http_request_seconds API request time by route")
    lines.append("# TYPE vtf_http_request_seconds histogram")
    for (m, r), bs in sorted(buckets.items()):
        lab = f'method="{_label(m)}",route="{_label(r)}"'
        running = 0
        for b, n in zip((*BUCKETS, "+Inf"), bs, strict=True):
            running += n
            lines.append(f'vtf_http_request_seconds_bucket{{{lab},le="{b}"}} {running}')
        lines.append(f"vtf_http_request_seconds_sum{{{lab}}} {round(sums[(m, r)], 6)}")
        lines.append(f"vtf_http_request_seconds_count{{{lab}}} {running}")

    ok, info = readiness()
    metric("vtf_up", "gauge", "1 when the readiness check passes", [({}, int(ok))])
    metric("vtf_database_up", "gauge", "1 when the database answers", [({}, int(info["database"] == "ok"))])
    if info["database"] == "ok":
        with session() as s:
            now = utcnow()
            metric("vtf_workers_alive", "gauge", "Worker processes seen in the last minute", [({}, info["workers"])])
            jobs = s.execute(select(Job.status, func.count(Job.id)).group_by(Job.status)).all()
            metric("vtf_jobs", "gauge", "Jobs by status", [({"status": st}, n) for st, n in jobs])
            metric("vtf_job_oldest_queued_seconds", "gauge", "Age of the oldest queued job",
                   [({}, info["queue"]["oldest_queued_seconds"])])
            runs = s.execute(select(Run.status, func.count(Run.id)).group_by(Run.status)).all()
            metric("vtf_runs", "gauge", "Runs by status", [({"status": st}, n) for st, n in runs])
            done, errors, tin, tout = s.execute(select(
                func.coalesce(func.sum(Run.done), 0), func.coalesce(func.sum(Run.errors), 0),
                func.coalesce(func.sum(Run.input_tokens), 0), func.coalesce(func.sum(Run.output_tokens), 0))).one()
            metric("vtf_model_replies_total", "counter", "Model replies recorded in runs", [({}, int(done))])
            metric("vtf_model_request_errors_total", "counter", "Model requests that failed after retries",
                   [({}, int(errors))])
            metric("vtf_model_tokens_total", "counter", "Tokens used by runs",
                   [({"direction": "input"}, int(tin)), ({"direction": "output"}, int(tout))])
            metric("vtf_organizations", "gauge", "Organisations", [({}, s.scalar(select(func.count(Organization.id))))])
            metric("vtf_users", "gauge", "Accounts", [({}, s.scalar(select(func.count(User.id))))])
            metric("vtf_sessions_active", "gauge", "Signed-in browsers",
                   [({}, s.scalar(select(func.count(UserSession.id)).where(UserSession.expires_at > now)))])
    return "\n".join(lines) + "\n"


@router.get("/api/metrics", include_in_schema=False)
def metrics(request: Request):
    token = mailer._setting("METRICS_TOKEN")
    if not token:
        raise HTTPException(404, "Metrics are off: set METRICS_TOKEN")
    given = request.headers.get("authorization", "").removeprefix("Bearer ").strip()
    if not hmac.compare_digest(given.encode(), token.encode()):
        raise HTTPException(401, "Missing or wrong metrics token")
    return PlainTextResponse(render_metrics(), media_type="text/plain; version=0.0.4")


# ----------------------------------------------------------- error tracking
SECRET_NAMES = ("VTF_SECRET_KEY", "VTF_PREVIOUS_SECRET_KEYS", "VTF_ADMIN_TOKEN", "POSTGRES_PASSWORD",
                "SMTP_PASSWORD", "METRICS_TOKEN", "REASONING_API_KEY", "NON_REASONING_API_KEY")
_KEYLIKE = re.compile(r"\b(sk-[A-Za-z0-9_-]{8,}|vtf_[A-Za-z0-9_-]{8,})")


def scrub(event: dict, _hint=None) -> dict:
    """Remove cookies, auth headers, request bodies and anything key-like
    before an error leaves the server."""
    req = event.get("request") or {}
    req.pop("cookies", None)
    req.pop("data", None)
    headers = req.get("headers") or {}
    for h in list(headers):
        if h.lower() in ("authorization", "cookie", "x-vtf-csrf"):
            headers[h] = "[removed]"
    secrets_ = [v for n in SECRET_NAMES if len(v := mailer._setting(n)) >= 6]

    def clean(value):
        if isinstance(value, str):
            for sec in secrets_:
                value = value.replace(sec, "[removed]")
            return _KEYLIKE.sub("[removed]", value)
        if isinstance(value, dict):
            return {k: clean(v) for k, v in value.items()}
        if isinstance(value, list):
            return [clean(v) for v in value]
        return value

    return clean(event)


def init_error_tracking(component: str) -> bool:
    dsn = mailer._setting("SENTRY_DSN")
    if not dsn:
        return False
    try:
        import sentry_sdk
    except ImportError:
        log.warning("SENTRY_DSN is set but sentry-sdk is not installed")
        return False
    sentry_sdk.init(dsn=dsn, send_default_pii=False, before_send=scrub, traces_sample_rate=0.0,
                    environment=mailer._setting("SENTRY_ENVIRONMENT") or "production",
                    server_name=component, include_local_variables=False)
    log.info("error tracking on (%s)", component)
    return True


# ------------------------------------------------------------- housekeeping
def _delete_runs(s: Session, run_ids: list[int]) -> None:
    if not run_ids:
        return
    s.execute(delete(RunResult).where(RunResult.run_id.in_(run_ids)))
    s.execute(delete(Job).where(Job.kind == "run", Job.target_id.in_(run_ids)))
    s.execute(delete(Run).where(Run.id.in_(run_ids)))


def housekeeping() -> dict[str, int]:
    """Remove data past its time. Returns how many rows of each kind went."""
    now = utcnow()
    done: dict[str, int] = {}
    with session() as s:
        done["sessions"] = s.execute(delete(UserSession).where(UserSession.expires_at < now)).rowcount
        done["links"] = s.execute(delete(Invitation).where(
            Invitation.expires_at < now - timedelta(days=30))).rowcount
        done["jobs"] = s.execute(delete(Job).where(
            Job.status.in_(("done", "failed")), Job.created_at < now - timedelta(days=7))).rowcount
        done["worker_beats"] = s.execute(delete(WorkerBeat).where(
            WorkerBeat.seen_at < now - timedelta(days=1))).rowcount
        days = _int("RUN_RETENTION_DAYS", 0)
        done["runs"] = 0
        if days:
            old = s.execute(select(Run.id, Run.org_id).where(
                Run.finished_at.is_not(None), Run.finished_at < now - timedelta(days=days),
                Run.status.not_in(("queued", "running")))).all()
            _delete_runs(s, [r for r, _ in old])
            per_org: dict[int, int] = defaultdict(int)
            for _, org in old:
                per_org[org] += 1
            for org, n in per_org.items():
                s.add(AuditEvent(org_id=org, actor="system", action="data.runs_expired",
                                 target=f"{n} runs finished over {days} days ago"))
            done["runs"] = len(old)
        from api import automation
        done["webhook_deliveries"] = automation.housekeeping(s, now)
        days = _int("AUDIT_RETENTION_DAYS", 365)
        done["audit_events"] = s.execute(delete(AuditEvent).where(
            AuditEvent.created_at < now - timedelta(days=days))).rowcount if days else 0
        s.commit()
    if any(done.values()):
        log.info("housekeeping removed %s", {k: v for k, v in done.items() if v})
    return done


# -------------------------------------------------- deleting an organisation
def purge_org(s: Session, org_id: int) -> dict[str, int]:
    """Delete everything an organisation owns, and the accounts that belong to
    no other organisation. The caller commits."""
    run_ids = list(s.scalars(select(Run.id).where(Run.org_id == org_id)))
    set_ids = list(s.scalars(select(TaskSet.id).where(TaskSet.org_id == org_id)))
    member_ids = list(s.scalars(select(Membership.user_id).where(Membership.org_id == org_id)))
    out = {"runs": len(run_ids), "task_sets": len(set_ids)}
    _delete_runs(s, run_ids)
    out["schedules"] = s.execute(delete(Schedule).where(Schedule.org_id == org_id)).rowcount  # before their sets
    s.execute(delete(Job).where(Job.kind == "build_set", Job.target_id.in_(set_ids)))
    s.execute(delete(TaskSet).where(TaskSet.org_id == org_id))
    out["connections"] = s.execute(delete(Connection).where(Connection.org_id == org_id)).rowcount
    s.execute(delete(ApiToken).where(ApiToken.org_id == org_id))
    hooks = list(s.scalars(select(Webhook.id).where(Webhook.org_id == org_id)))
    if hooks:
        s.execute(delete(WebhookDelivery).where(WebhookDelivery.webhook_id.in_(hooks)))
    out["webhooks"] = s.execute(delete(Webhook).where(Webhook.org_id == org_id)).rowcount

    s.execute(delete(SsoConfig).where(SsoConfig.org_id == org_id))
    s.execute(delete(UsageDaily).where(UsageDaily.org_id == org_id))
    s.execute(delete(UserSession).where(UserSession.sso_org_id == org_id))  # these reach this organisation only
    s.execute(delete(Invitation).where(Invitation.org_id == org_id))
    s.execute(delete(AuditEvent).where(AuditEvent.org_id == org_id))
    s.execute(delete(Membership).where(Membership.org_id == org_id))
    s.flush()
    # People in other organisations too stay signed in, moved to one of those.
    for sess in s.scalars(select(UserSession).where(UserSession.org_id == org_id)):
        other = s.scalar(select(Membership.org_id).where(Membership.user_id == sess.user_id).order_by(Membership.id))
        if other is None:
            s.delete(sess)
        else:
            sess.org_id = other
    alone = [u for u in member_ids
             if not s.scalar(select(func.count()).select_from(Membership).where(Membership.user_id == u))]
    if alone:
        s.execute(delete(UserSession).where(UserSession.user_id.in_(alone)))
        s.execute(delete(User).where(User.id.in_(alone)))
    out["accounts"] = len(alone)
    s.execute(delete(Organization).where(Organization.id == org_id))
    return out


def worker_name() -> str:
    return f"{os.uname().nodename}:{os.getpid()}"
