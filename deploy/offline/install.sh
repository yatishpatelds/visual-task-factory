#!/usr/bin/env bash
# Install or upgrade Visual Task Factory from this bundle, with no internet
# access (see AIR-GAPPED.md):
#
#   sudo ./install.sh [install directory, default /opt/vtf]
#
# The install directory keeps .env, ./backups and ./certs between versions;
# each bundle replaces the compose files, scripts and docs there. An upgrade
# backs the database up first, and the API applies migrations as it starts.
set -euo pipefail
BUNDLE=$(cd "$(dirname "$0")" && pwd)
DIR=${1:-/opt/vtf}

say() { printf '\n== %s\n' "$*"; }
die() { printf 'install.sh: %s\n' "$*" >&2; exit 1; }
sha_check() { if command -v sha256sum >/dev/null; then sha256sum -c --quiet SHA256SUMS; else shasum -a 256 -c --quiet SHA256SUMS; fi; }
rand() { LC_ALL=C tr -dc 'A-Za-z0-9' < /dev/urandom | head -c "$1"; }
fernet_key() { head -c 32 /dev/urandom | base64 | tr '+/' '-_'; }
set_env() {  # set KEY=VALUE in .env, replacing a commented-out or empty line
  local key=$1 value=$2
  if grep -qE "^#? ?$key=" .env; then
    awk -v k="$key" -v v="$value" 'BEGIN{done=0} $0 ~ "^#? ?"k"=" && !done {print k"="v; done=1; next} {print}' .env > .env.new
    mv .env.new .env
  else
    printf '%s=%s\n' "$key" "$value" >> .env
  fi
}

command -v docker >/dev/null || die "Docker is not installed"
docker compose version >/dev/null 2>&1 || die "Docker Compose v2 (docker compose) is needed"

cd "$BUNDLE"
say "Checking the bundle"
sha_check || die "the bundle is damaged: copy it again"
VERSION=$(sed -n 's/^version: //p' MANIFEST.txt)
PLATFORM=$(sed -n 's/^platform: //p' MANIFEST.txt)
case "$(uname -m)" in x86_64|amd64) HERE=linux/amd64 ;; aarch64|arm64) HERE=linux/arm64 ;; *) HERE=unknown ;; esac
[ "$HERE" = "$PLATFORM" ] || die "this bundle is for $PLATFORM, but this server is $HERE"
echo "version $VERSION for $PLATFORM"

say "Loading the images"
gunzip -c images.tar.gz | docker load

say "Copying files to $DIR"
mkdir -p "$DIR/deploy" "$DIR/docs" "$DIR/certs" "$DIR/backups"
cp docker-compose.yml docker-compose.offline.yml .env.example AIR-GAPPED.md MANIFEST.txt "$DIR/"
cp deploy/* "$DIR/deploy/"
cp docs/* "$DIR/docs/"
cd "$DIR"

FIRST=0
if [ ! -f .env ]; then
  FIRST=1
  cp .env.example .env
  chmod 600 .env
  set_env COMPOSE_PROJECT_NAME "${COMPOSE_PROJECT_NAME:-vtf}"
  set_env POSTGRES_PASSWORD "$(rand 32)"
  set_env VTF_ADMIN_TOKEN "$(rand 40)"
  set_env VTF_SECRET_KEY "$(fernet_key)"
  set_env ALLOW_PRIVATE_ENDPOINTS true  # models and identity providers are on your own network
  set_env DOMAIN ":80"
  echo "Created $DIR/.env with new secrets. Keep a copy of VTF_SECRET_KEY somewhere safe, apart from the backups."
fi
grep -q "^COMPOSE_PROJECT_NAME=" .env || set_env COMPOSE_PROJECT_NAME "${COMPOSE_PROJECT_NAME:-vtf}"
set_env VTF_API_IMAGE "vtf-api:$VERSION"
set_env VTF_WEB_IMAGE "vtf-web:$VERSION"

COMPOSE=(docker compose -f docker-compose.yml -f docker-compose.offline.yml)
if [ "$FIRST" = 0 ] && [ -n "$("${COMPOSE[@]}" ps -q db 2>/dev/null)" ]; then
  say "Backing up the database before the upgrade"
  "${COMPOSE[@]}" exec -T backup /bin/sh /backup.sh once
fi

say "Starting"
"${COMPOSE[@]}" up -d --no-build --pull never --remove-orphans

for _ in $(seq 1 60); do
  health=$("${COMPOSE[@]}" ps api --format '{{.Health}}' 2>/dev/null || true)
  [ "$health" = healthy ] && break
  sleep 3
done
[ "$health" = healthy ] || die "the API did not become healthy: see '${COMPOSE[*]} logs api'"

say "Visual Task Factory $VERSION is running"
echo "Open the address in DOMAIN (now: $(sed -n 's/^DOMAIN=//p' .env)) and go to /console."
if [ "$FIRST" = 1 ]; then
  echo "To create the first account, use VTF_ADMIN_TOKEN from $DIR/.env as the setup token."
  echo "Then set DOMAIN, PUBLIC_URL and, if needed, TLS_DIRECTIVE in .env, and run this script again."
fi
