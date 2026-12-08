# Visual Task Factory

Innodata AI Hackathon, Track 2 (Visual Problem & Model Evaluation).

**Author:** Yatish Patel ([@yatishpatelds](https://github.com/yatishpatelds))

**Hackathon reviewers:** the walkthrough video is [video/visual-task-factory-walkthrough.mp4](video/visual-task-factory-walkthrough.mp4) (3 min 26 s, captions in the `.srt` beside it), and the technical explanation is [Visual Task Factory - Technical Explanation.pdf](Visual%20Task%20Factory%20-%20Technical%20Explanation.pdf). Results and findings are in [FINDINGS.md](FINDINGS.md); a harder follow-up set is in [FINDINGS-v2.md](FINDINGS-v2.md).

Visual Task Factory generates visual question tasks whose correct answer is
known by construction, then measures where vision models fail. Each image is
drawn by code from data the generator chose, so the answer is never a model's
opinion, and every reply is graded by code against that answer.

**The problem:** businesses ask vision models to read charts in reports,
figures on invoices and structure in diagrams. A model that misreads a bar,
a total or a link gives a confident wrong number. Before trusting a model with
that work, you need to know which conditions break it: more categories, a log
scale, a tilted or noisy scan, overlapping shapes, a dense graph. This project
measures exactly that, with each difficulty set on purpose and recorded.

**Guides:** [user guide](docs/user-guide.md) (the console) ·
[API guide](docs/api.md) (scripts and CI) ·
[self-hosting guide](docs/self-hosting.md) (install, upgrade, back up, monitor) ·
[air-gapped install](docs/air-gapped.md) ·
[security overview](docs/security.md) · [reporting a vulnerability](SECURITY.md)

## Image families

| Family | Images | Questions | Difficulty dials |
|---|---|---|---|
| `charts` | bar, line and pie charts | a bar's value, the highest or lowest category, a difference, a count, a line's peak month or value, a slice's share | categories, label rotation, log scale, value labels, horizontal bars, gridlines, gap between the top two values, series, markers |
| `documents` | invoices | total, subtotal, invoice number, date, number of line items, an item's quantity, the line item with the highest total | line items, font size, rotation, blur, speckle noise, faded ink, date format |
| `diagrams` | shape scenes and node-link graphs | count shapes of one colour and kind, count all shapes, the leftmost shape's colour, a node's degree, whether two nodes are linked | objects, overlap, similar colours, nodes, edges, layout |
| `tables` | data tables from reports and exports | a cell by row and column, the row with the highest or lowest value, rows above a threshold, a column's total, the number of rows | rows, columns, rules (full grid, between rows, none), banded rows, font size, thousands separators |

The `tables` family arrived with generator 4. The other families draw exactly
as they did under generator 3, so sets built earlier rebuild unchanged, and
`vtf generate` still defaults to the first three families (pass
`--families charts,documents,diagrams,tables` to include it).

## How it works

1. **Generate** (`vtf generate`). Each task's seed comes from the set's seed,
   the family and the task's index. The family draws the image from data it
   chose and writes `image.png` and `task.json`: the question, the answer, how
   to grade it, the data, and the difficulty settings.
2. **Validate** (`vtf validate`). Five deterministic checks on every task,
   before any model sees it: the seed rebuilds the same task and the same
   pixels (on another platform, at most 0.1% of edge pixels may be shaded
   differently by anti-aliasing, and the count is reported); the answer, worked out again from the data by code, matches; the
   answer has the declared type; the question does not contain the answer; the
   image has a sensible size and is not blank.
3. **Evaluate** (`vtf evaluate`). Each model gets the image and the question
   with the answer format, through any OpenAI-compatible endpoint. Replies are
   graded by code, reading the reply's final line first (models that reason
   put the answer last): numbers within a stated tolerance, whole numbers exactly,
   dates in any clear form, one option out of the listed ones, text exactly
   apart from spacing and case. A failed request is recorded and counted as
   wrong, never left out.
4. **Report** (`vtf report`). Accuracy by model, family and question type, and
   how accuracy changes with each difficulty setting, with charts and
   examples of wrong answers. No model takes part.

## Run it

You need Python 3.11+ and [uv](https://docs.astral.sh/uv/).

```bash
uv sync --extra dev
cp .env.example .env        # then fill in the endpoint, models and keys

uv run vtf generate --out sets/v1 --per-family 100 --seed 2026
uv run vtf validate sets/v1
uv run vtf evaluate sets/v1 --out results/v1
uv run vtf report sets/v1 --results results/v1/results.jsonl --out results/v1/report
```

The harder v2 set is made the same way with the hard difficulty profile:

```bash
uv run vtf generate --out sets/v2 --per-family 100 --seed 2027 --profile hard
```

**Difficulty profiles** ([vtf/profiles.py](vtf/profiles.py)) hold every
generator's ranges in one place. `standard` is the submitted set's rules.
`hard` pushes the dials where v1 showed models failing: 10–20 bars with close
top values and more log scales, 12–20 invoice rows with smaller type, more
tilt, blur, noise and faded ink, 25–50 smaller shapes with more overlap and
look-alike colours, and graphs of 9–16 nodes. In hard shape scenes every shape
stays at least half visible, and hard graphs leave out any line that would
pass under another node, so crowding makes a task harder, not unfair.

`generate` refuses to write into a folder that is not empty. `evaluate`
resumes where it stopped if interrupted. After a change to the grading code,
`uv run vtf regrade sets/v1 --results results/v1/results.jsonl` grades the
stored replies again without asking any model. Tests: `uv run pytest`.

Sets and results are versioned: a set's `manifest.json` records the generator
version and difficulty profile it was made with (the submitted `sets/v1`
predates both fields: version 1, standard), and every graded reply records the
grader version. CI on GitHub
Actions runs the tests, rebuilds and checks the submitted set on Linux, builds
the web app, and smoke-tests the Docker stack on every push.

## Web app

A FastAPI service ([api/main.py](api/main.py)) and a Next.js front end
([web/](web/)) show the pipeline in a browser:

- **Playground:** pick a family and question type, generate a new task, see
  its five checks pass, then ask the configured models and see each reply
  graded by code. Every task has a shareable link (family, seed and index
  rebuild it exactly).
- **Results:** accuracy by model, family, question type and difficulty dial,
  from `results/v1`.
- **Explorer:** every submitted task with both models' replies, filtered by
  family, question type and outcome.

Run it locally (Python 3.11+ and Node 22+):

```bash
pip install -e ".[api]"            # or: uv sync --extra api
uvicorn api.main:app --reload       # API on http://localhost:8000 (docs at /api/docs)
cd web && npm ci && npm run dev     # web app on http://localhost:3000
```

Only asking a model needs the model settings in `.env`; everything else works
without credentials. The API rebuilds each task on the server, so the answer
used for grading never comes from the browser. Optional settings:
`APP_PASSWORD` (asking a model then needs this password) and
`MAX_MODEL_CALLS` (model requests per client IP per hour, default 30).

### Console: evaluate your own models

The console (`/console`, API under `/api/v1`) turns the pipeline into a
service. A client adds their own vision models and runs evaluations on fresh,
checked task sets:

- **Model connections:** any OpenAI-compatible endpoint. API keys are
  encrypted at rest (`VTF_SECRET_KEY`) and never returned; a "Test" button asks
  one known task.
- **Task sets:** choose families, question types and tasks per family. A
  background worker builds the set and keeps only tasks that pass all five
  checks. A **sweep** set steps one difficulty setting (blur, tilt, noise,
  font size, label angle, number of bars...) through fixed levels on the same
  base tasks, to show exactly where a model starts to fail.
- **Runs:** every task asked of every chosen model, with a cost estimate first
  (when prices are set) and an optional input-token budget. Runs show live
  progress, can be cancelled and resumed, carry on after a restart without
  asking any task twice, and can retry failed requests. The run page shows
  accuracy by family and question type, every reply with its image, and a CSV
  export. Every accuracy carries its **95% confidence range**. A run can ask
  each task up to 5 times at a chosen temperature and then shows how
  **consistent** each model is; a sweep run shows accuracy at each level and
  compares levels task by task.
- **Schedules and webhooks:** run a task set every hour, day or week with
  checks (minimum accuracy, largest drop from the previous run), and send
  signed events (run finished, checks failed, task set built) to your systems
  or a Slack channel.
- **CI:** a Python client and command-line tool (`sdk/python`) and a **GitHub
  Action** (`action/`) start a run, wait, and fail the build when a model falls
  below a minimum accuracy or drops from a baseline run.

- **Accounts and organisations:** people sign in with email and password and
  work in one or more organisations, whose data is kept apart. Roles: viewer
  (reads), member (also builds task sets, starts runs, tests connections), admin
  (also manages connections, members, API tokens and the audit log) and owner
  (also manages admins and owners). Invitations and password resets are links
  an admin copies and sends, or that are emailed when SMTP is set up.
- **Single sign-on:** an organisation can connect its OpenID Connect identity
  provider (Okta, Microsoft Entra ID, Google Workspace, Keycloak...), add new
  people automatically, and require single sign-on for everyone but owners.
- **API tokens** (`vtf_…`) let scripts and CI call `/api/v1` with a fixed role;
  the API reference is at `/api/docs`.
- **Audit log:** sign-ins, membership and role changes, tokens, connections and
  runs, with who and from where; exportable as CSV or JSON lines.
- **Usage:** requests, tokens and tasks per organisation per day, counted
  exactly once as work is recorded; a Usage page for admins, CSV exports, and
  an operator export across organisations for billing.
- **Security controls:** a session policy per organisation (inactivity and
  maximum length), everyone's list of signed-in browsers with sign-out, admins
  signing a member out, and an access-review export of members and tokens.
- **Email (optional):** with `SMTP_HOST`, `SMTP_USER` and `SMTP_PASSWORD` set
  (and `SMTP_PORT`, `SMTP_FROM`, `PUBLIC_URL` if needed; see `.env.example`),
  invitation and password-reset links are also emailed, and admins can send
  themselves a test email from the Account page. The mail server's certificate
  is always verified. Without SMTP, links are copied by hand as before.

Data lives in PostgreSQL (SQLite when `DATABASE_URL` is unset, for local use);
the schema is managed by Alembic (`alembic upgrade head`). On a new server,
open `/console` and create the first account with `VTF_ADMIN_TOKEN` as the
setup token; it owns the organisation and invites everyone else. The admin
token keeps working as an owner token for emergencies, so keep it secret.
Sessions use an httpOnly cookie, passwords are hashed with scrypt, and
repeated failed sign-ins are slowed down. To run the platform locally:

```bash
export VTF_ADMIN_TOKEN=some-long-random-string
export VTF_SECRET_KEY=$(python -m api.crypto)
alembic upgrade head                # creates ./vtf.db
uvicorn api.main:app --reload       # in one terminal
python -m api.worker                # in another: builds task sets, carries out runs
```

### Deploy on a server

The [self-hosting guide](docs/self-hosting.md) covers everything below in
more depth: staging, upgrades and rollbacks with released images, deploying
from GitHub Actions, backups, monitoring and scaling.

With Docker and Docker Compose on the server:

```bash
git clone https://github.com/yatishpatelds/visual-task-factory.git && cd visual-task-factory
cp .env.example .env    # model settings, plus DOMAIN=demo.example.com (or DOMAIN=:80 for plain HTTP)
./deploy/deploy.sh      # git pull, then build and start db, api, worker, web and Caddy
```

On its first run `deploy.sh` generates `POSTGRES_PASSWORD`, `VTF_ADMIN_TOKEN`
and `VTF_SECRET_KEY` in `.env` if they are empty. Open `/console` and create the
first account with `VTF_ADMIN_TOKEN` as the setup token. Back up the `pgdata` volume, and keep `VTF_SECRET_KEY`: if
it is lost, saved connections must be entered again.

Caddy serves ports 80 and 443, sends `/api/*` to FastAPI and everything else
to Next.js, and gets an HTTPS certificate for `DOMAIN` automatically once the
domain points at the server. `.env` stays on the server: it is never copied
into an image. To use other host ports, set `HTTP_PORT` and `HTTPS_PORT`.

#### Behind your own nginx (or another proxy)

If your own nginx already maps the domain to `VM_IP:port` and handles HTTPS,
Caddy stays inside as a plain-HTTP router on one port. In `.env`:

```bash
DOMAIN=:80                      # no certificate: nginx has it
HTTP_PORT=8080                  # the port nginx proxies to
HTTPS_PORT=8443                 # unused; only so it does not clash with nginx
BIND_ADDRESS=127.0.0.1          # if nginx is on the same VM (otherwise firewall 8080 to nginx only)
TRUSTED_PROXIES=10.0.0.5/32     # nginx's IP; default: any private address
PUBLIC_URL=https://vtf.example.com
```

nginx must pass `Host`, `X-Forwarded-For` and `X-Forwarded-Proto` and allow
three-minute reads; [deploy/nginx.conf.example](deploy/nginx.conf.example) is
a complete server block. Caddy believes those headers only from
`TRUSTED_PROXIES`, so the app sees the visitor's real address (sign-in
throttling, the audit log) and that they used HTTPS (secure session cookie,
`https://` links in emails). If nginx reaches the VM from a public address,
set `TRUSTED_PROXIES` to that address.

### Security and limits

- **Limits per organisation** keep one client from crowding out the others or
  running up a bill by mistake: runs going at once (3), model requests per 24
  hours (20,000), task sets per 24 hours (50) and API calls per minute (600).
  Change them with the `ORG_*` settings in `.env`; `0` turns one off. Going
  over returns HTTP 429 with the reason. `VTF_ADMIN_TOKEN` is never limited.
- **Model requests** that cannot succeed (wrong key, unknown model, bad
  request) fail at once; rate limits (429), server errors and network errors
  are retried with growing waits, honouring the provider's `Retry-After`.
- **Replacing the master key** (`VTF_SECRET_KEY`): put the old key in
  `VTF_PREVIOUS_SECRET_KEYS` and a new one in `VTF_SECRET_KEY`, restart, run
  `docker compose exec api python -m api.crypto rotate`, then remove the old
  key and restart again.
- **CI scans** every change and every week: Python dependencies (pip-audit),
  the web app's dependencies (npm audit) and the whole git history for secrets
  (gitleaks). Dependabot opens update pull requests weekly.
  [security/pip-audit-ignore.txt](security/pip-audit-ignore.txt) lists the
  vulnerabilities reviewed as unreachable, and why: Pillow stays on 11.x so the
  frozen task sets rebuild byte for byte.

### Operations: health, metrics, backups and data

- **Health.** `/api/health` says the API process is up (Docker uses it).
  `/api/health/ready` is for an uptime monitor such as UptimeRobot: it returns
  200 only when the database answers, migrations are current, a worker is
  alive and no job has waited over 10 minutes, and 503 with the reasons
  otherwise.
- **Metrics.** Set `METRICS_TOKEN` and scrape `/api/metrics` (Prometheus
  format, `Authorization: Bearer <token>`). It covers requests and latency per
  route, jobs and runs by status, the oldest queued job, live workers, model
  replies, failed requests and tokens. Alert on `vtf_up == 0`,
  `vtf_workers_alive == 0` and a rising `vtf_model_request_errors_total`.
- **Errors.** Set `SENTRY_DSN` to send unexpected errors to Sentry or a
  compatible service (GlitchTip). Cookies, auth headers, request bodies and
  anything that looks like a key are removed before an error leaves.
- **Backups.** The `backup` service writes a checked `pg_dump` to `./backups`
  once a day and keeps 14 days (`BACKUP_DIR`, `BACKUP_KEEP_DAYS`). Copy that
  folder off the server (e.g. with `rclone` or your provider's snapshots).
  Back up now: `docker compose exec backup /backup.sh once`. Restore:
  `./deploy/restore.sh backups/vtf-YYYYMMDD-HHMMSS.dump` (it asks first). CI
  restores a backup on every change. Stored API keys stay encrypted in
  backups: restoring them needs the same `VTF_SECRET_KEY`.
- **Retention.** The worker removes expired sign-ins, used or expired links
  after 30 days and finished jobs after 7 days. `RUN_RETENTION_DAYS` deletes
  old runs and their replies (off by default); `AUDIT_RETENTION_DAYS` deletes
  old audit events (365 days by default).
- **Deleting an organisation.** An owner can delete theirs under Account,
  typing its name to confirm. That deletes its runs, replies, task sets,
  connections, tokens, links and audit log, and the accounts of members in no
  other organisation. A record of the deletion is kept.

## What is in this repository

| Path | What it is |
|---|---|
| `vtf/` | The pipeline: `families/` (the four generators), `validate.py`, `evaluate.py`, `grading.py`, `report.py` |
| `sets/v1/` | The submitted task set: 300 tasks, 100 per family, seed 2026, each with its `checks.json` |
| `results/v1/` | Every graded reply (`results.jsonl`), and the report tables and charts |
| `FINDINGS.md` | What the results show about each model's strengths and weaknesses |
| `sets/v2/`, `results/v2/`, `FINDINGS-v2.md` | The harder v2 set (hard profile, seed 2027), its graded replies and report, and what they show |
| `api/` | FastAPI service: the demo API (`main.py`), the platform API (`platform.py`), database models and migrations, and the background worker (`runner.py`, `worker.py`) |
| `web/` | Next.js front end (TypeScript, Tailwind, Recharts) |
| `Dockerfile`, `docker-compose.yml`, `deploy/` | API image, the stack (PostgreSQL, API, worker, web, backups) behind Caddy (HTTPS), and the deploy, backup and restore scripts |
| `docs/`, `SECURITY.md` | User, API and self-hosting guides, the security overview, and how to report a vulnerability |
| `sdk/python/`, `action/` | The Python client and `vtf-client` command, and the GitHub Action built on it |
| `loadtest/` | A fake model server and a load test of many organisations running at once, with its latest report |
| `.github/workflows/` | CI (tests, lint, Docker stack, backup restore), security scans, and image releases with deploys |
| `tests/` | Tests for the generators, the checks, the grading, the API and the platform |

## Models

The evaluated models are set in `.env` (see `.env.example`). The submitted
results use `claude-sonnet-5-5` and `claude-haiku-4-5`, reached through an
OpenAI-compatible endpoint, at temperature 0 where the model accepts it.
Claude Code (Anthropic) was used as the coding assistant to build this
pipeline; it takes no part in generating, validating or grading tasks.
