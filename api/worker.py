"""The background worker: claims jobs from the database and carries them out.

Run with:  python -m api.worker
Health:    python -m api.worker check   (exit 0 if a worker on this host beat lately)

Several workers can run at once: on PostgreSQL each claim locks its job row
(FOR UPDATE SKIP LOCKED). Each worker also carries out up to WORKER_JOBS jobs
at the same time (default 3): a run spends most of its time waiting for model
replies, so one process can serve several organisations' runs at once. A running job sends a heartbeat; a job whose
heartbeat stops (its worker died) is claimed again and resumes.
"""

from __future__ import annotations

import logging
import os
import signal
import threading
import time
from datetime import timedelta

from sqlalchemy import and_, or_, select

from api import ops, runner
from api.db import is_postgres, session, utcnow
from api.models import Job

log = logging.getLogger("vtf.worker")

POLL_SECONDS = 2.0
HEARTBEAT_SECONDS = 15.0
STALE_AFTER = timedelta(seconds=90)
MAX_ATTEMPTS = 3
JOBS = max(1, int(os.environ.get("WORKER_JOBS", "3")))
_claiming = threading.Lock()  # one claim at a time in this process (SQLite has no row locks)
BEAT_SECONDS = 10.0
HOUSEKEEPING_SECONDS = 3600.0
AUTOMATION_SECONDS = 15.0  # how often due schedules start and webhooks are sent


def claim() -> Job | None:
    with session() as s:
        q = (select(Job)
             .where(or_(Job.status == "queued",
                        and_(Job.status == "running", Job.heartbeat_at < utcnow() - STALE_AFTER)))
             .order_by(Job.id).limit(1))
        if is_postgres():
            q = q.with_for_update(skip_locked=True)
        job = s.scalars(q).first()
        if job is None:
            return None
        job.status, job.attempts, job.heartbeat_at = "running", job.attempts + 1, utcnow()
        s.commit()
        return job


def _heartbeat(job_id: int, finished: threading.Event) -> None:
    while not finished.wait(HEARTBEAT_SECONDS):
        with session() as s:
            job = s.get(Job, job_id)
            if job is not None and job.status == "running":
                job.heartbeat_at = utcnow()
                s.commit()


def _finish(job_id: int, status: str, error: str | None = None) -> None:
    with session() as s:
        job = s.get(Job, job_id)
        job.status, job.error = status, error
        s.commit()


def run_job(job: Job) -> None:
    finished = threading.Event()
    beat = threading.Thread(target=_heartbeat, args=(job.id, finished), daemon=True)
    beat.start()
    try:
        if job.kind == "build_set":
            runner.build_set(job.target_id)
        elif job.kind == "run":
            runner.execute_run(job.target_id)
        else:
            raise runner.JobFailed(f"unknown job kind {job.kind!r}")
        _finish(job.id, "done")
        log.info("job %s (%s %s) done", job.id, job.kind, job.target_id)
    except runner.JobFailed as exc:
        _finish(job.id, "failed", str(exc))
        runner.mark_failed(job, str(exc))
        log.warning("job %s failed: %s", job.id, exc)
    except Exception as exc:  # logged and retried, never crashes the worker
        message = f"{type(exc).__name__}: {exc}"
        log.exception("job %s attempt %s: %s", job.id, job.attempts, message)
        if job.attempts >= MAX_ATTEMPTS:
            _finish(job.id, "failed", message)
            runner.mark_failed(job, message)
        else:
            _finish(job.id, "queued", message)
    finally:
        finished.set()


def run_once() -> bool:
    """Carry out one job if there is one. Returns whether there was."""
    with _claiming:
        job = claim()
    if job is None:
        return False
    run_job(job)
    return True


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    stopping = threading.Event()
    for sig in (signal.SIGTERM, signal.SIGINT):
        signal.signal(sig, lambda *_: stopping.set())
    ops.init_error_tracking("worker")
    name = ops.worker_name()
    log.info("worker %s started", name)
    last_housekeeping = 0.0
    beating = threading.Event()

    def automate() -> None:  # schedules and webhook deliveries, apart from the job slots
        from api import automation
        while not stopping.wait(AUTOMATION_SECONDS):
            try:
                automation.tick()
            except Exception:
                log.exception("schedules or webhooks failed")

    def beat_forever() -> None:  # beats while a long job runs, too
        while not beating.wait(BEAT_SECONDS):
            try:
                ops.beat(name)
            except Exception:  # noqa: BLE001  the database may be restarting
                log.warning("could not record the worker heartbeat")

    def slot() -> None:  # one of JOBS loops, each carrying out one job at a time
        while not stopping.is_set():
            try:
                if not run_once():
                    stopping.wait(POLL_SECONDS)
            except Exception:  # e.g. the database restarting: wait and try again
                log.exception("worker loop error")
                stopping.wait(POLL_SECONDS)

    ops.beat(name)
    threading.Thread(target=beat_forever, daemon=True).start()
    for _ in range(JOBS):
        threading.Thread(target=slot, daemon=True).start()
    threading.Thread(target=automate, daemon=True).start()
    log.info("carrying out up to %d jobs at once", JOBS)
    while not stopping.is_set():
        if time.monotonic() - last_housekeeping > HOUSEKEEPING_SECONDS:
            last_housekeeping = time.monotonic()
            try:
                ops.housekeeping()
            except Exception:
                log.exception("housekeeping failed")
        stopping.wait(POLL_SECONDS)
    # Jobs still going stop with the process; their heartbeats stop, so another
    # worker picks them up and carries on where they left off.
    beating.set()
    try:
        ops.forget_worker(name)
    except Exception:  # noqa: BLE001  it is forgotten after a day anyway
        log.warning("could not remove the worker heartbeat")
    log.info("worker stopped")


def healthy(host: str | None = None, within: timedelta = timedelta(seconds=60)) -> bool:
    """Whether a worker process on this host recorded a heartbeat lately: the
    container health check. A stuck or crashed worker stops beating."""
    from api.models import WorkerBeat
    prefix = f"{host or os.uname().nodename}:"  # as ops.worker_name() names it
    with session() as s:
        return s.scalar(select(WorkerBeat.name).where(
            WorkerBeat.name.startswith(prefix, autoescape=True), WorkerBeat.seen_at > utcnow() - within).limit(1)) is not None


if __name__ == "__main__":
    import sys
    if sys.argv[1:] == ["check"]:
        sys.exit(0 if healthy() else 1)
    main()
