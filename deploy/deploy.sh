#!/usr/bin/env bash
# Update and (re)start the app on the server: run from the repository folder.
#
#   ./deploy/deploy.sh                       build from the latest main here
#   VTF_VERSION=v1.2.0 ./deploy/deploy.sh    run a released version: its images
#   VTF_VERSION=sha-0123abcd ./deploy/deploy.sh   are pulled, not built
#
# With VTF_VERSION, the repository is checked out at that version too, so the
# compose file and scripts match its images. Before restarting it takes a
# database backup (once the backup service exists); afterwards it waits until
# /api/health/ready passes, and says how to go back if it does not.
#
# On first run it fills in the platform's secrets in .env if they are empty.
# Images come from ghcr.io/yatishpatelds/visual-task-factory-{api,web}; if
# they are private, run `docker login ghcr.io` once (a token with read:packages).
set -euo pipefail
cd "$(dirname "$0")/.."
[ -f .env ] || { echo ".env is missing: copy .env.example to .env and fill it in"; exit 1; }
REGISTRY=${VTF_REGISTRY:-ghcr.io/yatishpatelds/visual-task-factory}
VERSION=${VTF_VERSION:-}

# Set NAME in .env to VALUE unless it already has a value.
ensure() {
  local name=$1 value=$2
  if grep -Eq "^${name}=.+" .env; then return; fi
  if grep -Eq "^${name}=" .env; then
    sed -i.bak "s|^${name}=.*|${name}=${value}|" .env && rm -f .env.bak
  else
    printf '%s=%s\n' "$name" "$value" >> .env
  fi
  echo "Generated ${name} in .env"
}
ensure POSTGRES_PASSWORD "$(openssl rand -hex 24)"
ensure VTF_ADMIN_TOKEN "$(openssl rand -hex 24)"
# A Fernet key: 32 random bytes, URL-safe base64.
ensure VTF_SECRET_KEY "$(openssl rand -base64 32 | tr '+/' '-_')"

previous=$(cat .deployed-version 2>/dev/null || echo "source")

if [ -n "$VERSION" ]; then
  if ! [[ "$VERSION" =~ ^(v[0-9]+\.[0-9]+\.[0-9]+(-[0-9A-Za-z.]+)?|sha-[0-9a-f]{7,40})$ ]]; then
    echo "Not a version: $VERSION (expected v1.2.3 or sha-0123abcd4567)" >&2; exit 1
  fi
  ref=${VERSION#sha-}  # v1.2.0 is a tag; sha-0123abcd is a commit
  git fetch --quiet --tags origin
  git -c advice.detachedHead=false checkout --quiet "$ref"
  export VTF_API_IMAGE="$REGISTRY-api:$VERSION" VTF_WEB_IMAGE="$REGISTRY-web:$VERSION"
  echo "Pulling $VERSION"
  docker compose pull --quiet api web
  build=(--no-build)
else
  git checkout --quiet main  # after a VTF_VERSION deploy the checkout is detached
  git pull --ff-only
  docker compose build
  build=()
fi

if [ -n "$(docker compose ps --status running --quiet backup 2>/dev/null)" ]; then
  echo "Backing up the database first"
  docker compose exec -T backup /backup.sh once
fi

docker compose up -d ${build[@]+"${build[@]}"} --remove-orphans
echo "Waiting for the readiness check"
for _ in $(seq 1 60); do
  if out=$(docker compose exec -T api python -c \
      "import urllib.request; print(urllib.request.urlopen('http://127.0.0.1:8000/api/health/ready', timeout=4).read().decode())" 2>/dev/null); then
    echo "$out"
    echo "${VERSION:-source}" > .deployed-version
    docker compose ps
    echo "Deployed ${VERSION:-from source}. Console sign-in token: the VTF_ADMIN_TOKEN line in .env"
    exit 0
  fi
  sleep 3
done
docker compose ps
docker compose logs --tail 40 api worker
echo "NOT READY after 3 minutes. To go back: VTF_VERSION=$previous ./deploy/deploy.sh" \
     "(or, if that was 'source', check out the previous commit and run it without VTF_VERSION)." >&2
exit 1
