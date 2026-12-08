#!/bin/sh
# Restore the database from a backup made by deploy/backup.sh. Run on the
# server, from the repository folder:
#   ./deploy/restore.sh backups/vtf-20261209-020000.dump
# It stops the API and worker, replaces every table with the backup's, then
# starts them again (the API applies any newer migrations on start).
# Everything written since the backup is lost, so it asks first.
set -eu
file=${1:?usage: deploy/restore.sh backups/vtf-YYYYMMDD-HHMMSS.dump}
[ -f "$file" ] || { echo "no such file: $file" >&2; exit 1; }
compose="docker compose ${COMPOSE_PROJECT:+-p $COMPOSE_PROJECT}"

if [ "${YES:-}" != "1" ]; then
  printf 'Replace the database with %s? Everything since that backup is lost. [y/N] ' "$file"
  read -r answer
  [ "$answer" = "y" ] || [ "$answer" = "Y" ] || { echo "cancelled"; exit 1; }
fi

$compose exec -T db pg_restore --list < "$file" > /dev/null  # readable, before anything is touched
$compose stop api worker
$compose exec -T db sh -c 'pg_restore --clean --if-exists --no-owner --single-transaction -U vtf -d vtf' < "$file"
$compose start api worker
echo "restored $file"
