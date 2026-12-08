#!/usr/bin/env bash
# Update and (re)start the demo on the server: run from the repository folder.
set -euo pipefail
cd "$(dirname "$0")/.."
[ -f .env ] || { echo ".env is missing: copy .env.example to .env and fill it in"; exit 1; }
git pull --ff-only
docker compose up -d --build
docker compose ps
