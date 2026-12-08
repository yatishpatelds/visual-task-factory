"""Load test: many organisations running large evaluations at once.

Creates N organisations (as one owner account), gives each M connections to
the fake model and a task set of T tasks, starts every run at the same time,
and measures: how long builds and runs take, model requests per second, how
fast the API answers while under load, and whether every reply was recorded
exactly once. See loadtest/README.md.

  python loadtest/run.py --base http://127.0.0.1:18100 --orgs 10 --tasks 1000 --models 3
"""

from __future__ import annotations

import argparse
import http.cookiejar
import json
import math
import statistics
import threading
import time
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor


class Client:
    def __init__(self, base: str, token: str | None = None):
        self.base, self.token = base.rstrip("/"), token
        self.opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(http.cookiejar.CookieJar()))

    def call(self, method: str, path: str, body=None, timeout: float = 60):
        headers = {"content-type": "application/json", "x-vtf-csrf": "1"}
        if self.token:
            headers["authorization"] = f"Bearer {self.token}"
        req = urllib.request.Request(self.base + path, method=method, headers=headers,
                                     data=json.dumps(body).encode() if body is not None else None)
        try:
            with self.opener.open(req, timeout=timeout) as r:
                raw = r.read()
                return r.status, (json.loads(raw) if raw and r.headers.get_content_type() == "application/json" else raw)
        except urllib.error.HTTPError as e:
            return e.code, e.read()[:300]

    def ok(self, method: str, path: str, body=None):
        status, out = self.call(method, path, body)
        if status >= 300:
            raise SystemExit(f"{method} {path} -> {status}: {out}")
        return out


def pct(values: list[float], p: float) -> float:
    if not values:
        return float("nan")
    s = sorted(values)
    return s[min(len(s) - 1, math.ceil(p / 100 * len(s)) - 1)]


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--base", default="http://127.0.0.1:18100")
    ap.add_argument("--email", default="load-owner@example.com")
    ap.add_argument("--password", default="load-test-password")
    ap.add_argument("--setup-token", default="", help="VTF_ADMIN_TOKEN, if the server has no account yet")
    ap.add_argument("--orgs", type=int, default=10)
    ap.add_argument("--tasks", type=int, default=1000, help="tasks per organisation (split over 3 families)")
    ap.add_argument("--models", type=int, default=3, help="connections per organisation")
    ap.add_argument("--endpoint", default="http://fake-model:9000")
    ap.add_argument("--out", default="loadtest/report.md")
    a = ap.parse_args()

    owner = Client(a.base + "/api/v1")
    if owner.ok("GET", "/auth/status")["needs_setup"]:
        owner.ok("POST", "/auth/setup", {"setup_token": a.setup_token, "email": a.email, "name": "Load Owner",
                                         "password": a.password, "org_name": "Load 0"})
    else:
        owner.ok("POST", "/auth/login", {"email": a.email, "password": a.password})

    per_family = math.ceil(a.tasks / 3)
    stamp = time.strftime("%H%M%S")
    orgs = []
    for i in range(a.orgs):
        org = owner.ok("POST", "/orgs", {"name": f"Load {stamp}-{i}"})
        owner.ok("POST", "/auth/switch-org", {"org_id": org["id"]})
        tok = owner.ok("POST", "/org/api-tokens", {"name": "load test", "role": "admin"})["token"]
        orgs.append({"id": org["id"], "c": Client(a.base + "/api/v1", tok)})
    print(f"{a.orgs} organisations, {per_family * 3} tasks x {a.models} models each")

    def prepare(o):
        c = o["c"]
        o["conns"] = [c.ok("POST", "/connections", {"name": f"fake {m}", "endpoint": a.endpoint, "model": f"fake-{m}",
                                                    "api_key": "fake-key-0000"})["id"] for m in range(a.models)]
        started = time.monotonic()
        ts = c.ok("POST", "/task-sets", {"name": "load", "families": ["charts", "documents", "diagrams"],
                                         "per_family": per_family})
        while (s := c.ok("GET", f"/task-sets/{ts['id']}"))["status"] == "building":
            time.sleep(2)
        if s["status"] != "ready":
            raise SystemExit(f"task set failed: {s.get('error')}")
        o["set"], o["build_seconds"] = s, time.monotonic() - started

    t_build = time.monotonic()
    with ThreadPoolExecutor(len(orgs)) as pool:
        list(pool.map(prepare, orgs))
    build_wall = time.monotonic() - t_build
    print(f"task sets built in {build_wall:.0f}s")

    t0 = time.monotonic()
    for o in orgs:
        o["run"] = o["c"].ok("POST", "/runs", {"task_set_id": o["set"]["id"], "connection_ids": o["conns"],
                                               "name": "load"})["id"]

    latencies: dict[str, list[float]] = {"GET /api/v1/runs": [], "GET /api/health/ready": [],
                                         "GET /api/results/summary": []}
    failures: dict[str, int] = dict.fromkeys(latencies, 0)
    stop = threading.Event()

    def probe():
        public = Client(a.base)
        while not stop.is_set():
            for name, fn in (("GET /api/v1/runs", lambda: orgs[0]["c"].call("GET", "/runs")),
                             ("GET /api/health/ready", lambda: public.call("GET", "/api/health/ready")),
                             ("GET /api/results/summary", lambda: public.call("GET", "/api/results/summary"))):
                s = time.monotonic()
                status, _ = fn()
                latencies[name].append(time.monotonic() - s)
                if status >= 500 and not (name.endswith("ready") and status == 503):
                    failures[name] += 1
            stop.wait(1.0)

    prober = threading.Thread(target=probe, daemon=True)
    prober.start()
    last = 0
    while True:
        runs = [o["c"].ok("GET", f"/runs/{o['run']}") for o in orgs]
        done, want = sum(r["done"] for r in runs), sum(r["total"] for r in runs)
        elapsed = time.monotonic() - t0
        if time.monotonic() - last > 15:
            print(f"  {elapsed:5.0f}s  {done}/{want} replies  ({done / elapsed:.1f}/s)  "
                  f"running: {sum(r['status'] == 'running' for r in runs)}, queued: {sum(r['status'] == 'queued' for r in runs)}")
            last = time.monotonic()
        if all(r["status"] not in ("queued", "running") for r in runs):
            break
        time.sleep(3)
    wall = time.monotonic() - t0
    stop.set()
    prober.join(5)

    firsts = [(r["started_at"], r["finished_at"]) for r in runs]
    lines = [
        f"# Load test, {time.strftime('%Y-%m-%d %H:%M')}", "",
        (f"- {a.orgs} organisations, each {per_family * 3} tasks x {a.models} models = "
        f"{per_family * 3 * a.models} model requests; {want} in all"),
        (f"- Task sets built (in parallel): {build_wall:.0f}s; slowest "
        f"{max(o['build_seconds'] for o in orgs):.0f}s"),
        f"- All runs finished in {wall:.0f}s: {want / wall:.1f} model requests/s overall",
        "- Runs: " + ", ".join(sorted({r['status'] for r in runs})) +
        f"; replies recorded {done}/{want}; failed requests (after retries) {sum(r['errors'] for r in runs)}",
        f"- Runs started between {min(f[0] for f in firsts)} and {max(f[0] for f in firsts)}", "",
        "| API call during the load | samples | median | p95 | p99 | max | 5xx |", "|---|---|---|---|---|---|---|",
    ]
    for name, vals in latencies.items():
        lines.append(f"| `{name}` | {len(vals)} | {statistics.median(vals) * 1000:.0f} ms | {pct(vals, 95) * 1000:.0f} ms | "
                     f"{pct(vals, 99) * 1000:.0f} ms | {max(vals) * 1000:.0f} ms | {failures[name]} |")
    lines += ["", "| Organisation | run | status | replies | failed | started | finished |", "|---|---|---|---|---|---|---|"]
    for o, r in zip(orgs, runs, strict=True):
        lines.append(f"| {o['id']} | {r['id']} | {r['status']} | {r['done']}/{r['total']} | {r['errors']} | "
                     f"{r['started_at']} | {r['finished_at']} |")
    report = "\n".join(lines) + "\n"
    with open(a.out, "w") as f:
        f.write(report)
    print(report)
    if done != want or any(r["status"] != "completed" for r in runs):
        raise SystemExit("NOT every run completed with every reply")


if __name__ == "__main__":
    main()
