# Security overview

For security reviewers assessing Visual Task Factory, hosted or self-hosted.
It describes what data the platform holds, how it is protected, and the
limits we know of. To report a vulnerability, see [SECURITY.md](../SECURITY.md).

## Architecture

```
Browser ──HTTPS──► reverse proxy (Caddy, or your own nginx) ──► Next.js web app
                                                           └──► FastAPI (REST API)
                                                                    │
                                PostgreSQL ◄── worker processes ──► your model endpoints
                            (all platform data)  (build task sets,      (OpenAI-compatible)
                                                  run evaluations)
```

All services run as Docker containers on one host. Only the reverse proxy
publishes a port. PostgreSQL, the API and the worker are reachable only on the
internal Docker network. The API and web containers run as non-root users.

## What data the platform holds

| Data | Where | Protection |
|---|---|---|
| Accounts: name, email, password hash | PostgreSQL | scrypt (N=2^14, r=8, p=1, 16-byte salt) |
| Session, invitation, reset and API tokens | PostgreSQL | only the SHA-256 of each random token is stored |
| Model API keys (the client's own) | PostgreSQL | encrypted with Fernet (AES-128-CBC + HMAC-SHA256) under a master key held only in the server's environment; never returned by the API; the console shows the last 4 characters |
| Task sets | PostgreSQL | a seed and settings; images are redrawn from them, not stored |
| Model replies, grades, token counts | PostgreSQL | per organisation (see Isolation) |
| Audit log: who did what, from which IP | PostgreSQL | kept 365 days by default |
| Usage totals: counts of requests, tokens and tasks per day | PostgreSQL | numbers only; kept after runs are deleted, removed with the organisation |
| Webhook secrets and addresses | PostgreSQL | secrets encrypted as API keys are; deliveries (with their payloads) kept 30 days |

**No client documents are uploaded or processed.** Every image is synthetic,
drawn by the server from a seed. The only content sent to a client's model is
those synthetic images and fixed questions.

## Authentication

- **Console**: email and password. A session cookie is set at sign-in:
  `HttpOnly`, `SameSite=Lax`, `Secure` over HTTPS, valid 14 days.
  Requests that change something must also carry the header `X-VTF-CSRF: 1`,
  which a page on another site cannot add without a CORS preflight, which the
  API does not allow.
- **Sign-in throttling**: after 10 failed attempts in 15 minutes for one email
  address or one IP address, further attempts are refused until the window
  passes.
- **Passwords**: at least 10 characters. Changing a password, or setting it
  with a reset link, ends every other session.
- **Invitations and reset links** work once and expire after 7 days and 24
  hours respectively.
- **API tokens** (`vtf_…`, for CI): belong to one organisation with a fixed
  role, shown once, revocable.
- **Single sign-on** (OpenID Connect, one identity provider per
  organisation): the authorization code flow with PKCE, a `state` and a
  `nonce` kept in a 10-minute encrypted cookie, and the client secret stored
  encrypted like model API keys. The ID token's signature is checked against
  the provider's published keys (RS256/384/512, PS256/384/512,
  ES256/384/512; `none` and HMAC are refused), with its issuer, audience,
  expiry and nonce. The email must be in one of the domains the organisation
  listed, and must not be marked unverified. Calls to the provider go through
  the same address checks as model endpoints, with no redirects.
  **A single sign-on session reaches only the organisation whose provider
  signed it in**: an organisation controls its own provider and so could sign
  in any email address, and this keeps it from ever reaching another
  organisation's data, even for an account that belongs to both. Switching
  organisation in such a session is refused.
- **Requiring single sign-on**: an owner can turn off password sign-in for
  an organisation. Existing password sessions of members, viewers and admins
  stop working there at once. Owners keep password sign-in, so a broken
  identity provider cannot lock an organisation out; API tokens are not
  affected. Settings changes, sign-ins and failures are in the audit log.
- **Admin token** (`VTF_ADMIN_TOKEN`, server environment): creates the first
  account and acts as an owner for emergencies. It should be kept like a root
  password. Its use is recorded in the audit log as `admin-token`.

## Authorisation and isolation

- Four roles: viewer < member < admin < owner, checked by the API on every
  request, not only hidden in the console. Only owners can create or change
  admins and owners. An organisation always keeps at least one owner.
- Every client-owned row carries its organisation's ID, and every query filters
  by the caller's organisation. Asking for another organisation's run or
  connection gets "not found". Tests check this for each kind of object.
- The answer used to grade a reply is recomputed on the server from the task's
  seed; nothing from the browser or the model can change a grade.

## Outbound requests to model endpoints

The server sends requests to the endpoints that clients configure. To stop
that from reaching the server's own network (SSRF):

- loopback, link-local (including cloud metadata at `169.254.169.254`),
  multicast and reserved addresses are always refused;
- private networks (RFC 1918, `100.64/10`, `fc00::/7`) are refused unless the
  operator sets `ALLOW_PRIVATE_ENDPOINTS=true` (for self-hosted models on an
  internal network);
- the endpoint's host name is resolved, and every address checked, when the
  connection is saved, when it is tested and before every run.

Known limit: the check and the request resolve the name separately, so a DNS
server that changes its answer in between (DNS rebinding) could still direct a
request inward. Operators who need to rule this out should also restrict the
worker's outbound traffic with a firewall.

Webhook deliveries go through the same check before every attempt, must use
HTTPS (unless private addresses are allowed), do not follow redirects, time
out after 10 seconds, and are signed (HMAC-SHA256 with a per-webhook secret,
stored encrypted like API keys and shown once). After saving, a webhook's
address is shown only up to its path, which can itself be a secret.

Model errors shown to users are cut to 300 characters, with the API key and
endpoint removed.

## Limits and abuse

Per organisation: runs going at once, model requests per 24 hours, task sets
per 24 hours, API calls per minute (`ORG_*` settings). A run can also carry a
token budget. Model requests that cannot succeed (wrong key) fail at once
instead of being retried, and rate-limited ones back off as the provider asks.

## Logging and error reports

- The audit log records sign-ins, failed sign-ins, membership and role changes,
  links, API tokens, connections, runs, organisation changes and data deletion,
  with the actor and IP address. Admins can export it for a date range as CSV
  or JSON lines; each export is itself recorded.

## Sessions and access reviews

- **Session policy** (owners, per organisation): browser sessions end after a
  set time without activity (15 minutes to 7 days) and/or a set time after
  sign-in (1 hour to 14 days). It applies at once to sessions already open.
- **Your sessions**: everyone can see where they are signed in (browser,
  address, organisation, last activity) and sign out any other browser, or all
  of them.
- **Signing a member out**: admins can end a member's sessions in their
  organisation (a lost laptop, a departure in progress); only owners can do it
  to admins and owners. Sessions in other organisations are left alone.
- **Access review**: admins can download every member (role, sign-in method,
  last sign-in, open sessions) and every API token (role, last use, revoked)
  as CSV, for periodic reviews.
- Exports are made safe for spreadsheets: a cell that starts with `=`, `+`,
  `-` or `@` is prefixed with `'`, so model replies and names cannot run as
  formulas (this applies to run exports too).
- Application logs contain no passwords, tokens or API keys.
- Optional error reporting (Sentry) is off unless the operator sets
  `SENTRY_DSN`. Before an error is sent, cookies, auth headers, request bodies,
  configured secrets and anything that looks like a key are removed, and
  personal data sending is off.

## Data retention and deletion

- Expired sessions are removed hourly; used or expired links 30 days after they
  expire; finished background jobs after 7 days; audit events after 365 days
  (`AUDIT_RETENTION_DAYS`). Runs can be removed after a set age
  (`RUN_RETENTION_DAYS`; off by default).
- An owner can delete their organisation: this deletes all its runs, replies,
  task sets, connections and keys, tokens, links and audit log, and the
  accounts of members in no other organisation. A record that the deletion
  happened (who, when, what) is kept.
- Backups (see the [self-hosting guide](self-hosting.md#backups-and-restore))
  keep deleted data until they expire (14 days by default). API keys in backups
  remain encrypted under the master key.

## Encryption

- **In transit**: HTTPS terminated at the reverse proxy, with automatic
  certificates (Caddy) or the operator's own (nginx). Traffic between
  containers stays on the host's internal Docker network. Outbound model
  requests use HTTPS when the endpoint does; SMTP uses TLS with certificate
  verification.
- **At rest**: model API keys are encrypted as above. Disk encryption of the
  database volume and backups is the host's responsibility.
- **Key rotation**: the master key can be replaced without re-entering keys
  (`VTF_PREVIOUS_SECRET_KEYS`, then `python -m api.crypto rotate`).

## Development and supply chain

Every change runs, in CI:

- the test suite (over 160 tests, including role checks and isolation between
  organisations), lint, and a type check of the web app;
- a full Docker stack smoke test, including restoring a backup;
- **pip-audit** and **npm audit** for known vulnerabilities in dependencies;
- **gitleaks** over the whole git history for committed secrets.

The scans also run weekly, and Dependabot proposes updates weekly. Reviewed
exceptions are listed with their reasons in
[security/pip-audit-ignore.txt](../security/pip-audit-ignore.txt). At present
this covers Pillow 11.x: kept so the frozen benchmark sets rebuild byte for
byte. Its listed issues are in file decoders the platform never uses, and
image loading is restricted to PNG.

Deployments to staging and production go through GitHub Actions with SSH keys
and pinned host keys held as environment secrets. Production deploys can
require a reviewer's approval.

## Known limits

- **Single host.** There is no built-in high availability. Restarts take the
  service down for seconds, and recovery from host loss is from backups.
- **Per-minute API limits are kept in memory** in the API process (exact with
  the default single process). Daily limits are in the database.
- **DNS rebinding** (see above).
- **No SSO or MFA yet.** Sign-in is email and password. SAML/OIDC single
  sign-on is on the roadmap.
