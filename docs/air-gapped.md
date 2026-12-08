# Installing without internet access

Visual Task Factory can run on a server with no internet access. Everything it
needs comes in one bundle: the application images, PostgreSQL, Caddy, the
compose files, an install script and these docs. Nothing is downloaded on the
server, and nothing calls out while it runs, except the endpoints you
configure yourself: your models, your identity provider, your SMTP server.

## 1. Get a bundle

A bundle is one file, `vtf-offline-<version>-<arch>.tar`, for `amd64` (most
servers) or `arm64` (Graviton, Ampere). Each tagged release builds both, as
artifacts of the *Release* workflow run in GitHub Actions.

To build one yourself, on any machine with Docker and internet access:

```bash
deploy/offline/build-bundle.sh --platform linux/amd64 --version v1.2.0
# or from the published images rather than this checkout:
deploy/offline/build-bundle.sh --platform linux/amd64 --version v1.2.0 --registry ghcr.io/<owner>/<repo>   # pulls <repo>-api and <repo>-web
```

Check the file after copying it (removable media, a transfer system) by
comparing its SHA-256 with the one printed when it was built.

## 2. Install

The server needs Docker Engine with the Compose plugin (`docker compose`),
both available from your usual internal package mirror, and about 4 GB of disk
space plus room for data.

```bash
tar -xf vtf-offline-v1.2.0-amd64.tar
cd vtf-offline-v1.2.0-amd64
sudo ./install.sh            # installs into /opt/vtf; or: sudo ./install.sh /srv/vtf
```

The script checks every file against `SHA256SUMS`, loads the images, copies
the compose files to the install directory and starts everything. On the first
install it writes `/opt/vtf/.env` with new random secrets
(`POSTGRES_PASSWORD`, `VTF_ADMIN_TOKEN`, `VTF_SECRET_KEY`), with
`ALLOW_PRIVATE_ENDPOINTS=true` (your models are on your own network), and with
plain HTTP on port 80.

Then:

1. Open `http://<server>/console` and create the first account, with
   `VTF_ADMIN_TOKEN` from `.env` as the setup token.
2. **Keep a copy of `VTF_SECRET_KEY`** apart from the backups: stored model
   API keys and single sign-on secrets cannot be read without it.
3. Set the address and HTTPS (below), then run `sudo ./install.sh` again.

## 3. HTTPS without Let's Encrypt

Set `DOMAIN` in `.env` to the server's host name, and `PUBLIC_URL` to
`https://` followed by it. Then choose one:

- **Your own certificate** (recommended): put the certificate (with its chain)
  and key in `/opt/vtf/certs`, and set
  `TLS_DIRECTIVE=tls /certs/vtf.crt /certs/vtf.key`.
- **Caddy's local authority**: leave `TLS_DIRECTIVE` empty. Caddy issues its
  own certificate; add its root certificate to your browsers' trusted roots.
  Copy it out with
  `docker compose cp caddy:/data/caddy/pki/authorities/local/root.crt .`
- **Your own proxy terminates TLS**: keep `DOMAIN=:80` (an own certificate
  does not work with `:80`), and see "Behind your own nginx" in
  [self-hosting.md](self-hosting.md).

Run `sudo ./install.sh` again after changing `.env`.

## 4. Models and sign-in on your network

- **Models**: add them in the console under *Model connections*, with their
  internal addresses. `ALLOW_PRIVATE_ENDPOINTS=true` lets the platform reach
  private addresses, and `http://` for those.
- **Single sign-on**: an internal OpenID Connect provider (Keycloak, ADFS,
  Entra ID through your network) works the same way; see the user guide.
- **Email**: point `SMTP_HOST` at your internal relay, or leave it unset and
  copy invitation links from the console.

## 5. Upgrades

Copy the new bundle over and run its `install.sh` with the same install
directory. It keeps `.env`, `certs` and `backups`, backs up the database
before starting the new version, and the API applies any database migrations
as it starts. To go back, run the previous bundle's `install.sh`; if the
newer version migrated the database, restore the backup taken before the
upgrade with `deploy/restore.sh` (see [self-hosting.md](self-hosting.md)).

## Everyday commands

From the install directory:

```bash
C="docker compose -f docker-compose.yml -f docker-compose.offline.yml"
$C ps                              # what runs, and its health
$C logs -f api worker              # logs
$C exec backup /backup.sh once     # a backup now (daily ones are automatic, in ./backups)
$C down                            # stop (data is kept)
```

Backups, restores, monitoring and secret rotation work as in
[self-hosting.md](self-hosting.md).
