#!/bin/sh
# Daily database backups. Runs in the "backup" service (see docker-compose.yml):
#   backup.sh loop   back up whenever the newest backup is a day old, forever
#   backup.sh once   back up now (e.g. before an upgrade):
#                    docker compose exec backup /backup.sh once
# Each backup is a pg_dump custom-format file in /backups (./backups on the
# host), checked with pg_restore --list before it is kept. Backups older than
# BACKUP_KEEP_DAYS (default 14) are removed.
#
# The stored API keys stay encrypted in the backup: restoring them needs the
# same VTF_SECRET_KEY, so keep a copy of it apart from the backups.
set -eu
DIR=/backups
KEEP_DAYS=${BACKUP_KEEP_DAYS:-14}
EVERY_SECONDS=${BACKUP_EVERY_SECONDS:-86400}

once() {
  stamp=$(date -u +%Y%m%d-%H%M%S)
  tmp="$DIR/.vtf-$stamp.dump.partial"
  out="$DIR/vtf-$stamp.dump"
  pg_dump --format=custom --no-owner --file="$tmp"
  pg_restore --list "$tmp" > /dev/null  # a readable archive, or this fails
  mv "$tmp" "$out"
  echo "$(date -u +%FT%TZ) backup $out ($(du -h "$out" | cut -f1))"
  find "$DIR" -name 'vtf-*.dump' -mtime +"$KEEP_DAYS" -print -delete | sed 's/^/removed old backup /'
}

newest_age() {  # seconds since the newest backup, or a large number
  newest=$(ls -1t "$DIR"/vtf-*.dump 2>/dev/null | head -1 || true)
  if [ -z "$newest" ]; then echo 999999999; return; fi
  echo $(( $(date +%s) - $(stat -c %Y "$newest") ))
}

mkdir -p "$DIR"
case "${1:-loop}" in
  once) once ;;
  loop)
    echo "backups every ${EVERY_SECONDS}s into $DIR, kept ${KEEP_DAYS} days"
    while true; do
      if [ "$(newest_age)" -ge "$EVERY_SECONDS" ]; then
        once || echo "$(date -u +%FT%TZ) BACKUP FAILED" >&2
      fi
      sleep 300
    done ;;
  *) echo "usage: backup.sh once|loop" >&2; exit 2 ;;
esac
