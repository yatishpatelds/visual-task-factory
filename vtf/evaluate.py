"""Ask each model every task, and grade every reply by code.

Models are reached through any OpenAI-compatible endpoint. The roles to
evaluate are listed in MODEL_ROLES (default "REASONING,NON_REASONING"); each
role reads <ROLE>_ENDPOINT, <ROLE>_MODEL and <ROLE>_API_KEY from the
environment or a .env file. Keys never appear in results or logs.

Each reply is written to results.jsonl as soon as it is graded, so an
interrupted run resumes where it stopped. A request that fails after retries
is recorded as an error and counted as wrong: it is never left out. Running
again asks the failed requests once more, so an outage does not stay in the
results as wrong answers.
"""

from __future__ import annotations

import base64
import json
import os
import random
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from pathlib import Path

from vtf.grading import GRADER_VERSION, grade
from vtf.task import Task, load_all


@dataclass(frozen=True)
class Model:
    role: str
    name: str
    endpoint: str
    key: str


def read_env(path: Path = Path(".env")) -> dict[str, str]:
    env = dict(os.environ)
    if path.exists():
        for line in path.read_text().splitlines():
            if "=" in line and not line.lstrip().startswith("#"):
                k, v = line.split("=", 1)
                env.setdefault(k.strip(), v.strip().strip('"').strip("'"))
    return env


def models_from_env(env: dict[str, str]) -> list[Model]:
    out = []
    for role in [r.strip().upper() for r in env.get("MODEL_ROLES", "REASONING,NON_REASONING").split(",") if r.strip()]:
        missing = [f"{role}_{f}" for f in ("ENDPOINT", "MODEL", "API_KEY") if not env.get(f"{role}_{f}")]
        if missing:
            raise SystemExit("missing settings: " + ", ".join(missing))
        endpoint = env[f"{role}_ENDPOINT"].rstrip("/")
        if not endpoint.endswith("/v1"):
            endpoint += "/v1"
        out.append(Model(role.lower(), env[f"{role}_MODEL"], endpoint, env[f"{role}_API_KEY"]))
    return out


# Models that refuse a temperature setting (some newer ones do): asked without one.
_NO_TEMPERATURE: set[str] = set()


# Errors that asking again cannot fix (bad request, wrong key, no such model):
# recorded at once instead of retried. 429 (rate limited), 5xx and network
# errors are retried with growing waits, honouring the provider's Retry-After.
FATAL_STATUS = {400, 401, 403, 404, 405, 413, 422}
ATTEMPTS = 4
MAX_WAIT = 60.0


def _status(exc: Exception) -> int | None:
    code = getattr(exc, "status_code", None)
    return code if isinstance(code, int) else None


def _retry_after(exc: Exception) -> float | None:
    headers = getattr(getattr(exc, "response", None), "headers", None) or {}
    try:
        value = float(headers.get("retry-after") or headers.get("Retry-After"))
    except (TypeError, ValueError, AttributeError):
        return None
    return value if value >= 0 else None


def _wait(exc: Exception, attempt: int) -> float:
    """Seconds to wait before attempt number `attempt + 1`."""
    asked = _retry_after(exc)
    if asked is not None:
        return min(asked, MAX_WAIT)
    base = 5.0 if _status(exc) == 429 else 2.0
    return min(base * 2 ** attempt * random.uniform(0.8, 1.2), MAX_WAIT)


def _ask(client, model: Model, task: Task, temperature: float | None = 0) -> dict:
    """Ask once (retrying what can be retried). temperature None sends none,
    leaving the provider's default; models that refuse one are asked without."""
    url = "data:image/png;base64," + base64.b64encode(task.image).decode()
    started = time.monotonic()
    last = ""
    attempt = 0
    while attempt < ATTEMPTS:
        sampling = {} if temperature is None or model.name in _NO_TEMPERATURE else {"temperature": temperature}
        try:
            r = client.chat.completions.create(
                model=model.name, max_tokens=1024, **sampling,
                messages=[{"role": "user", "content": [
                    {"type": "text", "text": task.prompt()},
                    {"type": "image_url", "image_url": {"url": url}}]}])
            usage = getattr(r, "usage", None)
            return {"reply": r.choices[0].message.content or "", "error": None,
                    "finish": r.choices[0].finish_reason,
                    "seconds": round(time.monotonic() - started, 2),
                    "input_tokens": getattr(usage, "prompt_tokens", None),
                    "output_tokens": getattr(usage, "completion_tokens", None)}
        except Exception as exc:  # noqa: BLE001  recorded, never raised: one failure must not stop the run
            last = f"{type(exc).__name__}: {str(exc).replace(model.key, '<key>').replace(model.endpoint, '<endpoint>')[:300]}"
            if "temperature" in str(exc).lower() and sampling:
                _NO_TEMPERATURE.add(model.name)
                continue  # not a failure of the task: ask again at once, without it
            if _status(exc) in FATAL_STATUS:
                break
            attempt += 1
            if attempt < ATTEMPTS:
                time.sleep(_wait(exc, attempt - 1))
    return {"reply": "", "error": last, "finish": None, "seconds": round(time.monotonic() - started, 2),
            "input_tokens": None, "output_tokens": None}


def already_done(results: Path) -> set[tuple[str, str]]:
    """The (task, model) pairs that already have a reply. Rows that recorded a
    request error are taken out of the file, so those requests are made again
    and each pair keeps exactly one row."""
    if not results.exists():
        return set()
    rows = [json.loads(line) for line in results.read_text().splitlines()]
    kept = [r for r in rows if not r["error"]]
    if len(kept) != len(rows):
        results.write_text("".join(json.dumps(r) + "\n" for r in kept))
    return {(r["task_id"], r["model"]) for r in kept}


def evaluate(tasks_dir: Path, out: Path, env_path: Path, workers: int = 6, limit: int | None = None) -> Path:
    from openai import OpenAI

    env = read_env(env_path)
    models = models_from_env(env)
    tasks = load_all(tasks_dir)[: limit or None]
    out.mkdir(parents=True, exist_ok=True)
    results = out / "results.jsonl"
    done = already_done(results)
    (out / "run.json").write_text(json.dumps(
        {"tasks": str(tasks_dir), "temperature": "0 where the model accepts it, else its default", "models": [{"role": m.role, "model": m.name} for m in models]}, indent=1) + "\n")
    lock = threading.Lock()
    clients = {m: OpenAI(base_url=m.endpoint, api_key=m.key, timeout=120, max_retries=0) for m in models}
    jobs = [(m, t) for m in models for t in tasks if (t.task_id, m.name) not in done]
    print(f"{len(jobs)} requests to make ({len(done)} already done)")

    def run(job):
        m, t = job
        answer = _ask(clients[m], m, t)
        correct, parsed = (False, None) if answer["error"] else grade(t, answer["reply"])
        row = {"task_id": t.task_id, "family": t.family, "kind": t.kind, "model": m.name, "role": m.role,
               "answer": t.answer, "parsed": parsed, "correct": correct, "grader": GRADER_VERSION, **answer}
        with lock, results.open("a") as f:
            f.write(json.dumps(row) + "\n")
        return correct

    with ThreadPoolExecutor(max_workers=workers) as pool:
        for i, _ in enumerate(pool.map(run, jobs), start=1):
            if i % 25 == 0 or i == len(jobs):
                print(f"  {i}/{len(jobs)}")
    return results


def regrade(tasks_dir: Path, results: Path) -> tuple[int, int]:
    """Grade every stored reply again with the current grading code, without
    asking any model. Returns (replies, replies whose verdict changed)."""
    tasks = {t.task_id: t for t in load_all(tasks_dir)}
    rows, changed = [], 0
    for line in results.read_text().splitlines():
        r = json.loads(line)
        correct, parsed = (False, None) if r["error"] else grade(tasks[r["task_id"]], r["reply"])
        changed += correct != r["correct"]
        r.update(correct=correct, parsed=parsed, grader=GRADER_VERSION)
        rows.append(json.dumps(r))
    results.write_text("\n".join(rows) + "\n")
    return len(rows), changed
