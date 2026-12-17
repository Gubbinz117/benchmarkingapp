#!/bin/sh
# Back up, migrate, then serve. `set -e` stops the start if the backup fails.
set -eu
cd "$(dirname "$0")/.."

python deploy/sqlite-backup.py
python manage.py migrate --noinput
exec gunicorn config.wsgi:application \
  --bind "0.0.0.0:${PORT:-8000}" \
  --workers "${WEB_WORKERS:-2}" \
  --threads "${WEB_THREADS:-4}" \
  --no-control-socket \
  --access-logfile - \
  --error-logfile -
