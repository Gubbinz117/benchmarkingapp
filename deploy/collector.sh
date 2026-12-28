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
# Temporary work files on the HDD too, never the system SSD.
export TMPDIR="$DATA_DIR/tmp"
rm -rf "$TMPDIR" && mkdir -p "$TMPDIR"
# Nobody signs in to the collector, so this only has to exist.
SECRET_KEY="$(python -c 'import secrets; print(secrets.token_urlsafe(50))')"
export SECRET_KEY

BACKUP_DIR="$DRIVE" BACKUP_NAME=benchmarkingapp-collector python deploy/sqlite-backup.py
python manage.py migrate --noinput
python manage.py createcachetable
# It answers its owner's app, but only signed requests (docs/NAMES.md). The process that listens
# on the network never gets the GitHub token.
COLLECTOR_KEY="$(python deploy/collector-key.py)"
export COLLECTOR_KEY
stopping=
trap 'stopping=1' TERM INT
env -u GH_TOKEN COLLECTOR=true gunicorn config.wsgi:application \
  --bind "0.0.0.0:${PORT:-8000}" --workers 1 --threads 2 --no-control-socket \
  --access-logfile - --error-logfile - &
web=$!
python manage.py run_collector &
collector=$!
declare -A names=(["$web"]=web ["$collector"]=run_collector)
ended= code=0
[ -n "$stopping" ] || { wait -n -p ended "$web" "$collector" || code=$?; }
kill -TERM "$web" "$collector" 2>/dev/null || true
wait "$web" "$collector" || true
if [ -z "$stopping" ]; then
  echo "$(date -u '+%Y-%m-%d %H:%M:%S') ERROR [collector.sh] The ${names[${ended:-0}]:-unknown} process stopped unexpectedly (exit code $code); stopping the other so Docker restarts the container" >&2
  exit 1
fi
