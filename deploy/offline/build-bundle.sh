#!/usr/bin/env bash
# Build an install bundle for a server with no internet access (docs/air-gapped.md).
# Run it from a checkout, on a machine with Docker and internet access:
#
#   deploy/offline/build-bundle.sh [--platform linux/amd64|linux/arm64] [--version v1.2.0]
#                                  [--registry ghcr.io/owner/repo] [--use-local]
#
#   --platform   the server's platform (default linux/amd64)
#   --version    the bundle's version (default: git describe)
#   --registry   take the images published by the Release workflow for
#                --version (<registry>-api and <registry>-web, e.g. --registry
#                ghcr.io/owner/repo), instead of building them from this checkout
#   --use-local  use the PostgreSQL and Caddy images already on this machine,
#                without pulling them (they must be for --platform)
#
# The result is dist/vtf-offline-<version>-<arch>.tar: the images, the compose
# files, install.sh, the docs, a manifest and SHA256SUMS. Copy it to the server
# and follow AIR-GAPPED.md inside it.
set -euo pipefail
cd "$(dirname "$0")/../.."

PLATFORM=linux/amd64
VERSION=""
REGISTRY=""
USE_LOCAL=0
while [ $# -gt 0 ]; do
  case "$1" in
    --platform) PLATFORM=$2; shift 2 ;;
    --version) VERSION=$2; shift 2 ;;
    --registry) REGISTRY=$2; shift 2 ;;
    --use-local) USE_LOCAL=1; shift ;;
    *) echo "unknown option: $1" >&2; exit 2 ;;
  esac
done
case "$PLATFORM" in linux/amd64|linux/arm64) ;; *) echo "--platform must be linux/amd64 or linux/arm64" >&2; exit 2 ;; esac
[ -n "$VERSION" ] || VERSION=$(git describe --tags --always --dirty 2>/dev/null || echo dev)
case "$VERSION" in *[!A-Za-z0-9._-]*) echo "not a version: $VERSION" >&2; exit 2 ;; esac
ARCH=${PLATFORM#linux/}
NAME=vtf-offline-$VERSION-$ARCH
OUT=dist/$NAME
if [ -e "$OUT" ] || [ -e "$OUT.tar" ]; then echo "$OUT already exists: remove it first" >&2; exit 1; fi

sha() { if command -v sha256sum >/dev/null; then sha256sum "$@"; else shasum -a 256 "$@"; fi; }
platform_of() { docker image inspect --format '{{.Os}}/{{.Architecture}}' "$1"; }

API=vtf-api:$VERSION
WEB=vtf-web:$VERSION
echo "== api and web images ($PLATFORM)"
if [ -n "$REGISTRY" ]; then
  docker pull --quiet --platform "$PLATFORM" "$REGISTRY-api:$VERSION"
  docker pull --quiet --platform "$PLATFORM" "$REGISTRY-web:$VERSION"
  docker tag "$REGISTRY-api:$VERSION" "$API"
  docker tag "$REGISTRY-web:$VERSION" "$WEB"
else
  docker buildx build --quiet --platform "$PLATFORM" --load -t "$API" .
  docker buildx build --quiet --platform "$PLATFORM" --load --build-arg API_URL=http://api:8000 -t "$WEB" web
fi

# The other images, exactly as docker-compose.yml names them.
THIRD=$(POSTGRES_PASSWORD=x docker compose -f docker-compose.yml config --images | grep -v '^vtf-' | sort -u)
echo "== $(echo "$THIRD" | tr '\n' ' ')"
for img in $THIRD; do
  if [ "$USE_LOCAL" = 1 ]; then docker image inspect "$img" >/dev/null
  else docker pull --quiet --platform "$PLATFORM" "$img" >/dev/null; fi
done
for img in "$API" "$WEB" $THIRD; do
  got=$(platform_of "$img")
  if [ "$got" != "$PLATFORM" ]; then echo "$img is for $got, not $PLATFORM" >&2; exit 1; fi
done

echo "== writing $OUT"
mkdir -p "$OUT/deploy" "$OUT/docs"
# shellcheck disable=SC2086
docker save "$API" "$WEB" $THIRD | gzip -1 > "$OUT/images.tar.gz"
cp docker-compose.yml .env.example "$OUT/"
cp deploy/offline/compose.offline.yml "$OUT/docker-compose.offline.yml"
cp deploy/offline/Caddyfile "$OUT/deploy/Caddyfile.offline"
cp deploy/backup.sh deploy/restore.sh "$OUT/deploy/"
cp deploy/offline/install.sh "$OUT/install.sh"
cp docs/air-gapped.md "$OUT/AIR-GAPPED.md"
cp docs/user-guide.md docs/api.md docs/security.md docs/self-hosting.md "$OUT/docs/"
chmod +x "$OUT/install.sh" "$OUT/deploy/"*.sh
{
  echo "version: $VERSION"
  echo "platform: $PLATFORM"
  echo "commit: $(git rev-parse HEAD 2>/dev/null || echo unknown)"
  echo "built: $(date -u +%FT%TZ)"
  echo "images:"
  for img in "$API" "$WEB" $THIRD; do echo "  $img $(docker image inspect --format '{{.Id}}' "$img")"; done
} > "$OUT/MANIFEST.txt"
(cd "$OUT" && find . -type f ! -name SHA256SUMS | sed 's|^\./||' | sort | while read -r f; do sha "$f"; done > SHA256SUMS)
tar -C dist -cf "$OUT.tar" "$NAME"
rm -r "$OUT"
echo "== done: $OUT.tar ($(du -h "$OUT.tar" | cut -f1))"
sha "$OUT.tar"
