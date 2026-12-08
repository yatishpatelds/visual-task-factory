"""vtf-client: run an evaluation from a script or CI and pass or fail it.

  vtf-client run --task-set "Nightly" --connection "Production model" \\
      --min-accuracy 0.9 --baseline previous --max-drop 0.03
  vtf-client check 41 --min-accuracy 0.9          # judge a run that exists
  vtf-client connections | task-sets              # list, to find IDs

The server and token come from --url / --token or VTF_URL / VTF_TOKEN.
Exit status: 0 passed, 1 a check failed, 2 the request could not be made.
In GitHub Actions the report is added to the job summary, and run-id,
accuracy, passed and report are set as step outputs.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import time

from vtf_client.client import Client, VTFError
from vtf_client.gate import Report, evaluate, paired_outcomes


def _log(msg: str) -> None:
    print(msg, file=sys.stderr, flush=True)


def baseline_for(client: Client, run: dict, ref: str) -> dict | None:
    """ref: a run ID, or "previous": the latest completed run before this one
    on the same task set with the same connections."""
    if ref.isdigit():
        return client.run(int(ref))
    if ref != "previous":
        raise VTFError(422, f"--baseline must be a run ID or 'previous', not {ref!r}")
    conns = sorted(c["id"] for c in run["connections"])
    for r in client.get("/runs"):  # newest first
        if (r["id"] < run["id"] and r["status"] == "completed" and r["task_set_id"] == run["task_set_id"]
                and sorted(c["id"] for c in r["connections"]) == conns):
            return r
    return None


def judge(client: Client, run: dict, a: argparse.Namespace) -> Report:
    summary = client.summary(run["id"])
    base_run = base_summary = paired = None
    if a.baseline:
        base_run = baseline_for(client, run, a.baseline)
        if base_run is None:
            _log("No earlier completed run on this task set with these connections: nothing to compare with.")
        else:
            base_summary = client.summary(base_run["id"])
            if base_run["task_set_id"] == run["task_set_id"]:
                current, before = list(client.results(run["id"])), list(client.results(base_run["id"]))
                models, base_models = list(summary.get("overall", {})), list(base_summary.get("overall", {}))
                mapping = {m: m for m in models if m in base_models}
                if not mapping and len(models) == len(base_models) == 1:
                    mapping = {models[0]: base_models[0]}
                paired = paired_outcomes(current, before, mapping)
    return evaluate(run, summary, min_accuracy=a.min_accuracy, max_errors=a.max_errors,
                    baseline_run=base_run, baseline_summary=base_summary, paired=paired,
                    max_drop=a.max_drop if base_run else None, require_significance=a.require_significance)


def publish(report: Report, server: str, a: argparse.Namespace) -> None:
    md = report.markdown(server)
    print(md)
    if a.summary_file or os.environ.get("GITHUB_STEP_SUMMARY"):
        with open(a.summary_file or os.environ["GITHUB_STEP_SUMMARY"], "a") as f:
            f.write(md)
    if a.json:
        with open(a.json, "w") as f:
            json.dump({"passed": report.passed, "run": report.run, "models": report.rows,
                       "checks": [c.__dict__ for c in report.checks]}, f, indent=1)
    if os.environ.get("GITHUB_OUTPUT"):
        acc = report.run.get("accuracy")
        with open(os.environ["GITHUB_OUTPUT"], "a") as f:
            f.write(f"run-id={report.run['id']}\naccuracy={'' if acc is None else round(acc, 4)}\n"
                    f"passed={str(report.passed).lower()}\n")
            f.write(f"report<<VTF_REPORT_EOF\n{md}VTF_REPORT_EOF\n")


def cmd_run(client: Client, a: argparse.Namespace) -> Report:
    ts = client.task_set_id(a.task_set)
    conns = [client.connection_id(c) for c in a.connection]
    options: dict = {"repeats": a.repeats}
    if a.temperature is not None:
        options["temperature"] = None if a.temperature == "default" else float(a.temperature)
    if a.max_input_tokens:
        options["max_input_tokens"] = a.max_input_tokens
    run = client.start_run(ts, conns, a.name or default_name(), **options)
    _log(f"Started run #{run['id']}: {run['total']} requests")
    deadline = time.monotonic() + a.timeout_minutes * 60

    def progress(r: dict) -> None:
        _log(f"  {r['status']}: {r['done']}/{r['total']}")

    def wait() -> dict:
        try:
            return client.wait(run["id"], poll=a.poll, timeout=max(1.0, deadline - time.monotonic()), progress=progress)
        except TimeoutError:
            _log(f"Timed out after {a.timeout_minutes} minutes: cancelling run #{run['id']}")
            client.cancel(run["id"])
            return client.run(run["id"])

    run = wait()
    for attempt in range(a.retry_errors):
        if run["status"] != "completed" or not run["errors"]:
            break
        _log(f"Asking {run['errors']} failed requests again ({attempt + 1}/{a.retry_errors})")
        client.retry_errors(run["id"])
        run = wait()
    return judge(client, run, a)


def default_name() -> str:
    sha, ref = os.environ.get("GITHUB_SHA", "")[:7], os.environ.get("GITHUB_REF_NAME", "")
    return f"CI {ref} {sha}".strip() if sha else "vtf-client run"


def gate_options(p: argparse.ArgumentParser) -> None:
    g = p.add_argument_group("checks (all optional; without any, only that the run finished)")
    g.add_argument("--min-accuracy", type=float, help="fail if any model is below this (0-1)")
    g.add_argument("--baseline", help="run ID to compare with, or 'previous'")
    g.add_argument("--max-drop", type=float, default=0.0,
                   help="largest accuracy drop from the baseline allowed (0-1, default 0)")
    g.add_argument("--require-significance", action="store_true",
                   help="fail on a drop only if a task-by-task test says it is unlikely to be chance")
    g.add_argument("--max-errors", type=int, help="fail if more requests than this failed")
    o = p.add_argument_group("output")
    o.add_argument("--summary-file", help="append the Markdown report here (default: $GITHUB_STEP_SUMMARY)")
    o.add_argument("--json", help="write the report as JSON here")


def main(argv: list[str] | None = None, client: Client | None = None) -> int:
    p = argparse.ArgumentParser(prog="vtf-client", description=__doc__.split("\n")[0])
    p.add_argument("--url", default=os.environ.get("VTF_URL"), help="server address (or VTF_URL)")
    p.add_argument("--token", default=os.environ.get("VTF_TOKEN"), help="API token (or VTF_TOKEN)")
    sub = p.add_subparsers(dest="cmd", required=True)
    r = sub.add_parser("run", help="start a run, wait for it and check it")
    r.add_argument("--task-set", required=True, help="ID or exact name")
    r.add_argument("--connection", action="append", required=True, help="ID or exact name; repeat for several")
    r.add_argument("--name", help="run name (default: from the commit in GitHub Actions)")
    r.add_argument("--repeats", type=int, default=1, help="asks per task (1-5)")
    r.add_argument("--temperature", help="0-2, or 'default' for the provider's (server default 0)")
    r.add_argument("--max-input-tokens", type=int, help="stop the run at this many input tokens")
    r.add_argument("--retry-errors", type=int, default=0, help="ask failed requests again up to N times")
    r.add_argument("--timeout-minutes", type=float, default=120, help="cancel the run after this long")
    r.add_argument("--poll", type=float, default=10.0, help=argparse.SUPPRESS)
    gate_options(r)
    c = sub.add_parser("check", help="check a run that exists")
    c.add_argument("run_id", type=int)
    gate_options(c)
    sub.add_parser("connections", help="list connections")
    sub.add_parser("task-sets", help="list task sets")
    a = p.parse_args(argv)
    if client is None:
        if not a.url or not a.token:
            p.error("set --url and --token, or VTF_URL and VTF_TOKEN")
        client = Client(a.url, a.token)
    try:
        if a.cmd == "connections":
            for x in client.connections():
                print(f"{x['id']:>5}  {x['name']}  ({x['model']})")
            return 0
        if a.cmd == "task-sets":
            for x in client.task_sets():
                print(f"{x['id']:>5}  {x['name']}  {x['status']}, {x['tasks']} tasks")
            return 0
        report = cmd_run(client, a) if a.cmd == "run" else judge(client, client.run(a.run_id), a)
    except VTFError as e:
        _log(f"vtf-client: {e}")
        return 2
    publish(report, (a.url or "").removesuffix("/api/v1"), a)
    return 0 if report.passed else 1


if __name__ == "__main__":
    sys.exit(main())
