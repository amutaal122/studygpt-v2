#!/bin/sh
# Database and uploaded files, once a day, newest 7 kept. A failed run leaves the older backups alone.
umask 077
once() {
  day=$(date -u +%Y%m%d-%H%M%S)
  pg_dump -Fc -f /backups/db.part && mv /backups/db.part "/backups/db-$day.dump" || return 1
  tar -czf /backups/uploads.part -C /uploads . && mv /backups/uploads.part "/backups/uploads-$day.tar.gz" || return 1
  for kind in db uploads; do
    ls -1t /backups/$kind-* | tail -n +8 | while read -r old; do rm -f "$old"; done
  done
  echo "backup $day done"
}
[ "$1" = "once" ] && { once; exit $?; }
while true; do
  if once; then sleep 86400; else echo "BACKUP FAILED, trying again in an hour" >&2; sleep 3600; fi
done
