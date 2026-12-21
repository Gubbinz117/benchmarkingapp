#!/bin/bash
# The collector (docs/COLLECTOR.md): the app's image without the web pages. It checks the
# published files daily. Everything it keeps is on the server's HDD, never the system SSD.
set -euo pipefail
cd "$(dirname "$0")/.."
DRIVE="${DRIVE:-/drive}"

if [ ! -e "$DRIVE/.devenv-backups" ]; then
  echo "The HDD isn't there: $DRIVE has no .devenv-backups marker. Trying again in a minute." >&2
  sleep "${WAIT:-60}"
  exit 1   # Docker starts it again, which looks for the drive afresh
fi
export DATA_DIR="${DATA_DIR:-$DRIVE/benchmarkingapp-collector/data}"
mkdir -p "$DATA_DIR"
# Nobody signs in to the collector, so this only has to exist.
SECRET_KEY="$(python -c 'import secrets; print(secrets.token_urlsafe(50))')"
export SECRET_KEY

BACKUP_DIR="$DRIVE" BACKUP_NAME=benchmarkingapp-collector python deploy/sqlite-backup.py
python manage.py migrate --noinput
python manage.py createcachetable
if [ -z "${COLLECTOR_KEY:-}" ]; then exec python manage.py run_collector; fi

# Linked to the app (docs/NAMES.md): also answer its signed requests. This process listens on
# the network, so it never gets the GitHub token.
stopping=
trap 'stopping=1' TERM INT
env -u GH_TOKEN COLLECTOR=true gunicorn config.wsgi:application \
  --bind "0.0.0.0:${PORT:-8000}" --workers 1 --threads 2 --no-control-socket \
  --access-logfile - --error-logfile - &
web=$!
python manage.py run_collector &
collector=$!
[ -n "$stopping" ] || wait -n || true
kill -TERM "$web" "$collector" 2>/dev/null || true
wait "$web" "$collector" || true
[ -n "$stopping" ] || { echo "A process stopped unexpectedly" >&2; exit 1; }
