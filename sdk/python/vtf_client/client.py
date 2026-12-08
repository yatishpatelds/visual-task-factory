"""A small client for the Visual Task Factory REST API. Standard library only."""

from __future__ import annotations

import json
import time
import urllib.error
import urllib.request
from collections.abc import Callable, Iterator
from typing import Any

# send(method, url, body bytes or None, headers) -> (status, response bytes)
Transport = Callable[[str, str, "bytes | None", dict], "tuple[int, bytes]"]

ACTIVE = ("queued", "running")


class VTFError(Exception):
    """The API refused a request: status is the HTTP status, detail its message."""

    def __init__(self, status: int, detail: str):
        super().__init__(f"{status}: {detail}")
        self.status, self.detail = status, detail


def _urllib(method: str, url: str, body: bytes | None, headers: dict) -> tuple[int, bytes]:
    req = urllib.request.Request(url, data=body, method=method, headers=headers)
    try:
        with urllib.request.urlopen(req, timeout=60) as r:
            return r.status, r.read()
    except urllib.error.HTTPError as e:
        return e.code, e.read()


class Client:
    """client = Client("https://vtf.example.com", token="vtf_...")

    base_url is the server's address; /api/v1 is added if missing."""

    def __init__(self, base_url: str, token: str, transport: Transport | None = None,
                 sleep: Callable[[float], None] = time.sleep, retries: int = 3):
        base = base_url.rstrip("/")
        self.base = base if base.endswith("/api/v1") else base + "/api/v1"
        self.token, self.send, self.sleep, self.retries = token, transport or _urllib, sleep, retries

    # ------------------------------------------------------------- plumbing
    def request(self, method: str, path: str, body: Any = None) -> Any:
        headers = {"Authorization": f"Bearer {self.token}", "Accept": "application/json",
                   "User-Agent": "vtf-client"}
        data = None
        if body is not None:
            data, headers["Content-Type"] = json.dumps(body).encode(), "application/json"
        for attempt in range(self.retries + 1):
            try:
                status, raw = self.send(method, self.base + path, data, headers)
            except OSError as e:  # network trouble: try again, then give up
                if attempt == self.retries:
                    raise VTFError(0, f"cannot reach {self.base}: {e}") from e
                self.sleep(2 * (attempt + 1))
                continue
            if status in (429, 502, 503, 504) and attempt < self.retries:
                self.sleep(min(30, 5 * (attempt + 1)))
                continue
            if status >= 400:
                try:
                    detail = json.loads(raw).get("detail", raw.decode(errors="replace"))
                except (ValueError, AttributeError):
                    detail = raw.decode(errors="replace")[:300]
                raise VTFError(status, detail if isinstance(detail, str) else json.dumps(detail))
            if path.endswith(".csv"):
                return raw.decode()
            return json.loads(raw) if raw else None
        raise AssertionError("unreachable")

    def get(self, path: str) -> Any:
        return self.request("GET", path)

    def post(self, path: str, body: Any = None) -> Any:
        return self.request("POST", path, {} if body is None else body)

    # -------------------------------------------------------------- objects
    def connections(self) -> list[dict]:
        return self.get("/connections")

    def connection_id(self, ref: str | int) -> int:
        """A connection's ID from its ID or its exact name."""
        return _find(self.connections(), ref, "connection")

    def task_sets(self) -> list[dict]:
        return self.get("/task-sets")

    def task_set_id(self, ref: str | int) -> int:
        return _find(self.task_sets(), ref, "task set")

    def create_task_set(self, name: str, families: list[str], per_family: int, wait: bool = True,
                        poll: float = 5.0, **options: Any) -> dict:
        """options: kinds, set_seed, profile, sweep. With wait, returns once built (or raises)."""
        ts = self.post("/task-sets", {"name": name, "families": families, "per_family": per_family, **options})
        while wait and ts["status"] == "building":
            self.sleep(poll)
            ts = self.get(f"/task-sets/{ts['id']}")
        if ts["status"] == "failed":
            raise VTFError(409, f"task set {ts['id']} failed: {ts.get('error')}")
        return ts

    def estimate(self, task_set: int, connections: list[int], repeats: int = 1) -> dict:
        return self.post("/runs/estimate", {"task_set_id": task_set, "connection_ids": connections, "repeats": repeats})

    def start_run(self, task_set: int, connections: list[int], name: str = "", **options: Any) -> dict:
        """options: repeats, temperature, max_input_tokens."""
        return self.post("/runs", {"task_set_id": task_set, "connection_ids": connections, "name": name, **options})

    def run(self, run_id: int) -> dict:
        return self.get(f"/runs/{run_id}")

    def wait(self, run_id: int, poll: float = 10.0, timeout: float = 6 * 3600,
             progress: Callable[[dict], None] | None = None) -> dict:
        """Until the run stops (completed, cancelled, budget_stopped or failed)."""
        waited = 0.0
        run = self.run(run_id)
        while run["status"] in ACTIVE:
            if waited >= timeout:
                raise TimeoutError(f"run {run_id} still {run['status']} after {timeout:.0f}s")
            if progress:
                progress(run)
            self.sleep(poll)
            waited += poll
            run = self.run(run_id)
        return run

    def retry_errors(self, run_id: int) -> dict:
        return self.post(f"/runs/{run_id}/retry-errors")

    def cancel(self, run_id: int) -> dict:
        return self.post(f"/runs/{run_id}/cancel")

    def summary(self, run_id: int) -> dict:
        return self.get(f"/runs/{run_id}/summary")

    def results(self, run_id: int, **filters: str) -> Iterator[dict]:
        """Every reply, page by page. filters: model, family, outcome (correct, wrong, error)."""
        offset = 0
        while True:
            q = "&".join([f"offset={offset}", "limit=200", *(f"{k}={v}" for k, v in filters.items() if v)])
            page = self.get(f"/runs/{run_id}/results?{q}")
            yield from page["items"]
            offset += len(page["items"])
            if not page["items"] or offset >= page["total"]:
                return

    def export_csv(self, run_id: int) -> str:
        return self.get(f"/runs/{run_id}/export.csv")


def _find(objects: list[dict], ref: str | int, what: str) -> int:
    if isinstance(ref, int) or str(ref).isdigit():
        if any(o["id"] == int(ref) for o in objects):
            return int(ref)
        raise VTFError(404, f"no {what} with ID {ref}")
    named = [o for o in objects if o.get("name") == ref]
    if len(named) != 1:
        raise VTFError(404 if not named else 409,
                       f"{'no' if not named else 'more than one'} {what} named {ref!r}: use its ID")
    return named[0]["id"]
