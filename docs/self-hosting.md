# Self-hosting guide

For the engineer who installs and runs Visual Task Factory on their own server.

For a server with no internet access, start with the
[air-gapped install](air-gapped.md): one bundle with every image, and an
install script.

## Requirements

- A Linux server (VM) with Docker Engine 24+ and the Compose plugin.
- 2 vCPU and 4 GB of RAM run the platform for a few organisations; see
  [Scaling](#scaling) for more. 20 GB of disk is ample (backups included).
- A domain name pointing at the server, or your own reverse proxy in front.
- Outbound HTTPS to your model providers.

## First install

```bash
git clone https://github.com/yatishpatelds/visual-task-factory.git /srv/vtf && cd /srv/vtf
cp .env.example .env        # then edit it: at least DOMAIN, and PUBLIC_URL
./deploy/deploy.sh
```

On its first run `deploy.sh` generates `POSTGRES_PASSWORD`, `VTF_ADMIN_TOKEN`
and `VTF_SECRET_KEY` in `.env`. It then builds and starts the stack and waits
until the readiness check passes. Open `https://<your domain>/console` and
create the first account, using the `VTF_ADMIN_TOKEN` value as the setup token.

Then, at once:

1. **Copy `VTF_SECRET_KEY` somewhere safe** (a password manager), apart from
   the server and its backups. Without it, saved model keys cannot be decrypted.
2. Keep `VTF_ADMIN_TOKEN` like a root password. It is an emergency owner login.
3. Make sure `.env` is readable only by the deploy user: `chmod 600 .env`.

## What runs

| Service | Role |
|---|---|
| `caddy` | Reverse proxy, the only published port. Automatic HTTPS for `DOMAIN` |
| `web` | The Next.js console and public pages |
| `api` | FastAPI. Applies database migrations on start |
| `worker` | Builds task sets and runs evaluations. Scale with `--scale worker=N`. Healthy while it records a heartbeat (`python -m api.worker check`) |
| `db` | PostgreSQL 17 (volume `pgdata`) |
| `backup` | Daily `pg_dump` into `./backups` |

## Settings

All in `.env`; [.env.example](../.env.example) documents each one. The main ones:

| Setting | Purpose |
|---|---|
| `DOMAIN` | The domain Caddy gets a certificate for, or `:80` behind your own proxy |
| `PUBLIC_URL` | The address people open; used in emailed links |
| `HTTP_PORT`, `HTTPS_PORT`, `BIND_ADDRESS` | Host ports, and `127.0.0.1` to accept only a proxy on the same machine |
| `TRUSTED_PROXIES` | Your own proxy's address, so client IPs and HTTPS are seen correctly |
| `SMTP_*` | Email for invitations and reset links (optional) |
| `ORG_*` | Limits per organisation, including schedules and webhooks |
| `PUBLIC_URL` | The console's address, for links in emails and webhook events, and the single sign-on redirect address |
| `ALLOW_PRIVATE_ENDPOINTS` | `true` to let connections reach models, and single sign-on reach an identity provider, on your private network (which may then use `http://`) |
| `METRICS_TOKEN`, `SENTRY_DSN` | Metrics and error reporting (optional) |
| `RUN_RETENTION_DAYS`, `AUDIT_RETENTION_DAYS` | How long runs and audit events are kept |
| `BACKUP_DIR`, `BACKUP_KEEP_DAYS` | Where backups go and how long they are kept |
| `RUN_WORKERS` | Parallel model requests per run in each worker (default 6) |
| `API_PROCESSES` | API processes (default 1; see Scaling) |

After changing `.env`, apply it with `docker compose up -d`.

## Behind your own nginx

If your nginx already serves the domain and HTTPS, set `DOMAIN=:80`,
`HTTP_PORT=8080`, `HTTPS_PORT=8443`, `BIND_ADDRESS=127.0.0.1` (when nginx is on
the same machine) and `TRUSTED_PROXIES`. Then use
[deploy/nginx.conf.example](../deploy/nginx.conf.example) as the server
block. It must pass `Host`, `X-Forwarded-For $remote_addr` and
`X-Forwarded-Proto`, and allow 180-second reads.

## Upgrades and rollbacks

Each version is published as two images,
`ghcr.io/yatishpatelds/visual-task-factory-api` and `-web`, for x86-64 and
ARM64 servers. A commit on main
gets the tag `sha-<12 hex>`; a release gets `vX.Y.Z` (and `latest`).

```bash
VTF_VERSION=v1.3.0 ./deploy/deploy.sh      # upgrade to a release
VTF_VERSION=v1.2.0 ./deploy/deploy.sh      # roll back
./deploy/deploy.sh                          # or build the latest main here
```

`deploy.sh`:

1. checks out that version, so the compose file and scripts match its images;
2. pulls the images;
3. **backs up the database**;
4. restarts the stack;
5. waits for `/api/health/ready`.

If the new version is not ready within 3 minutes, it shows the logs and the
command to go back. The version it last started is in `.deployed-version`.

Database migrations run forwards automatically when the API starts. Rolling
back to a version from before a migration needs the pre-deploy backup
(below): restore it after switching back.

If the images are private, log in once on the server:
`docker login ghcr.io -u <user>`, with a GitHub token that has `read:packages`.

## Staging

Run a second copy of the stack, with its own database, next to production:

```bash
git clone https://github.com/yatishpatelds/visual-task-factory.git /srv/vtf-staging && cd /srv/vtf-staging
cp .env.example .env
# in .env: COMPOSE_PROJECT_NAME=vtf-staging, HTTP_PORT=8081, HTTPS_PORT=8444,
#          DOMAIN=:80 (behind your proxy) or a staging domain, PUBLIC_URL=https://staging.example.com
./deploy/deploy.sh
```

`COMPOSE_PROJECT_NAME` keeps its containers and volumes apart from production.
Give staging its own `.env` secrets (`deploy.sh` generates them), so a staging
mistake can never decrypt production keys.

## Deploying from GitHub Actions

[.github/workflows/release.yml](../.github/workflows/release.yml) publishes
images and can deploy them:

| Event | Images | Deploys to |
|---|---|---|
| A commit on main passes CI | `sha-<commit>`, `main` | `staging` |
| A tag `vX.Y.Z` is pushed | `vX.Y.Z`, `latest` | `production` |
| "Run workflow", by hand | (any published version) | your choice: rollbacks |

To turn deploying on:

1. On the server, create a deploy user that can run Docker. Add a new SSH
   public key to its `~/.ssh/authorized_keys`.
2. In GitHub, **Settings > Environments**, create `staging` and `production`.
   Give `production` **required reviewers**, so a person approves each
   production deploy.
3. In each environment, add the secrets `DEPLOY_HOST`, `DEPLOY_USER`,
   `DEPLOY_SSH_KEY` (the private key) and `DEPLOY_KNOWN_HOSTS` (the output of
   `ssh-keyscan <host>`; the host key is checked). Add the variable
   `DEPLOY_PATH` (e.g. `/srv/vtf-staging`).

Until those are set, the workflow publishes images and says that nothing was
deployed. To release: `git tag v1.3.0 && git push origin v1.3.0`, then approve
the production deploy in the Actions tab.

## Backups and restore

The `backup` service writes a `pg_dump` (custom format) to `./backups` once a
day, checks that it can be read, and deletes ones older than
`BACKUP_KEEP_DAYS` (14). `deploy.sh` also backs up before every deploy.

- **Copy backups off the server.** A backup on the same disk does not survive
  losing the server. Use your provider's volume snapshots, or a nightly
  `rclone copy /srv/vtf/backups remote:vtf-backups`.
- Back up now: `docker compose exec backup /backup.sh once`.
- Restore: `./deploy/restore.sh backups/vtf-YYYYMMDD-HHMMSS.dump`. It asks
  first, stops the API and worker, replaces the database in one transaction,
  and starts them again. Everything since that backup is lost.
- Model keys in a backup stay encrypted: a restore needs the same
  `VTF_SECRET_KEY`.
- CI restores a backup on every change. To rehearse yourself, restore into the
  staging stack.

## Monitoring

- **Uptime**: point a monitor (UptimeRobot, Better Stack…) at
  `https://<domain>/api/health/ready`. It returns 503 with reasons when the
  database is down, migrations are behind, no worker is alive or a job has
  waited over 10 minutes.
- **Metrics**: set `METRICS_TOKEN` and scrape `/api/metrics` with Prometheus
  (`authorization: credentials: <token>`). Suggested alerts:
  `vtf_up == 0` for 5 minutes, `vtf_workers_alive == 0`,
  `vtf_job_oldest_queued_seconds > 900`,
  `rate(vtf_model_request_errors_total[15m])` rising.
- **Errors**: set `SENTRY_DSN` (Sentry, or self-hosted GlitchTip).
- **Logs**: `docker compose logs -f api worker`.

## Usage across organisations

Each organisation's admins see their own usage in the console. To bill or
report across every organisation, the operator can export one month's totals
with the admin token:

```bash
curl -fsS -H "Authorization: Bearer $VTF_ADMIN_TOKEN" \
  "https://vtf.example.com/api/v1/operator/usage.csv?month=2026-11" -o usage-2026-11.csv
```

One row per organisation: model requests and failed requests, input and output
tokens, tasks checked and tasks built. Without `month`, the export is for last
month. The platform does not charge anyone itself: feed these totals to your
invoicing system or a payment provider's usage records.

## Scaling

- **Workers** carry out task-set builds and runs. Each takes up to
  `WORKER_JOBS` jobs at once (default 3), with `RUN_WORKERS` parallel model
  requests per run (default 6). Add workers with
  `docker compose up -d --scale worker=N`. Runs going at once is about
  `N × WORKER_JOBS`; any beyond that wait in the queue.
- **Model latency sets throughput**: one run makes about `RUN_WORKERS`
  divided by the model's reply time requests per second. That is 7.5/s for
  6 parallel requests at 0.8 s each.
- **The API** is one process by default (`API_PROCESSES`), which keeps
  per-minute limits and metrics exact.

**Measured** ([loadtest/report.md](../loadtest/report.md)): 4 workers with
the defaults ran 10 organisations' evaluations at once, 30,060 model
requests against a model answering in about 0.8 s, in 7½ minutes
(68 requests/s). Every reply was recorded exactly once, and the API answered
in 15 ms or less (p99) throughout. As a starting point, use 1 worker per 3
runs you expect at the same time.

## Rotating secrets

- **`VTF_SECRET_KEY`**:
  1. Move the old key to `VTF_PREVIOUS_SECRET_KEYS`, set a new key, and run `docker compose up -d`.
  2. Run `docker compose exec api python -m api.crypto rotate`.
  3. Remove `VTF_PREVIOUS_SECRET_KEYS` and run `docker compose up -d` again.
- **`VTF_ADMIN_TOKEN`, `SMTP_PASSWORD`, `METRICS_TOKEN`**: change the value in
  `.env`, then `docker compose up -d`.
- **`POSTGRES_PASSWORD`**: first change it inside the database
  (`docker compose exec db psql -U vtf -c "ALTER USER vtf PASSWORD '...'"`),
  then in `.env`, then `docker compose up -d`.

## Checklist before going live

- [ ] HTTPS works and `http://` redirects to it
- [ ] `PUBLIC_URL` is the https address; a test email arrives (Account > Send me a test email)
- [ ] `VTF_SECRET_KEY` is copied somewhere safe; `.env` is `chmod 600`
- [ ] Backups are copied off the server, and a restore was rehearsed on staging
- [ ] An uptime monitor watches `/api/health/ready`
- [ ] Only ports 80/443 (or your proxy's) are open; SSH is key-only
- [ ] `ALLOW_PRIVATE_ENDPOINTS` is off unless your models are on your private network
- [ ] The server's packages and Docker get security updates
