#!/usr/bin/env bash
# Update and (re)start the app on the server: run from the repository folder.
# On first run it fills in the platform's secrets in .env if they are empty.
set -euo pipefail
cd "$(dirname "$0")/.."
[ -f .env ] || { echo ".env is missing: copy .env.example to .env and fill it in"; exit 1; }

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

git pull --ff-only
docker compose up -d --build
docker compose ps
echo "Console sign-in token: the VTF_ADMIN_TOKEN line in .env"
