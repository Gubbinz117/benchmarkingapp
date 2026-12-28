#!/bin/bash
# Back up, migrate, then run the web server, scheduler and background jobs together.
# If one stops, stop the others and exit, so Docker restarts the container.
set -euo pipefail
cd "$(dirname "$0")/.."

# With DRIVE (the release stack sets it), everything the app keeps is on the server's HDD, never
# the system SSD (user's request): the database, Tailscale's state and temporary work files. It
# waits for the drive's .devenv-backups marker rather than write anywhere else.
if [ -n "${DRIVE:-}" ]; then
  if [ ! -e "$DRIVE/.devenv-backups" ]; then
    echo "$(date -u '+%Y-%m-%d %H:%M:%S') ERROR [entrypoint] The HDD isn't there: $DRIVE has no .devenv-backups marker. Trying again in a minute." >&2
    sleep "${WAIT:-60}"
    exit 1   # Docker starts it again, which looks for the drive afresh
  fi
  export DATA_DIR="${APP_DATA_DIR:-$DRIVE/benchmarkingapp/data}"
  mkdir -p "$DATA_DIR"
  python deploy/move-data.py   # once: from the old volume on the SSD
  export TMPDIR="$DATA_DIR/tmp"
  rm -rf "$TMPDIR" && mkdir -p "$TMPDIR"   # leftovers of a run cut short
fi

python deploy/sqlite-backup.py
python manage.py migrate --noinput
python manage.py createcachetable

stopping=
trap 'stopping=1' TERM INT

gunicorn config.wsgi:application \
  --bind "0.0.0.0:${PORT:-8000}" \
  --workers "${WEB_WORKERS:-2}" \
  --threads "${WEB_THREADS:-4}" \
  --no-control-socket \
  --limit-request-line 8190 \
  --access-logfile - \
  --error-logfile - &
web=$!
python manage.py run_scheduler &
scheduler=$!
python manage.py run_jobs &
jobs=$!
processes=("$web" "$scheduler" "$jobs")
declare -A names=(["$web"]=web ["$scheduler"]=run_scheduler ["$jobs"]=run_jobs)
if [ "${TAILSCALE:-off}" != off ]; then
  deploy/tailscale.sh &
  processes+=($!)
  names[$!]=tailscale
fi

ended= code=0
[ -n "$stopping" ] || { wait -n -p ended "${processes[@]}" || code=$?; }
kill -TERM "${processes[@]}" 2>/dev/null || true
wait "${processes[@]}" || true
if [ -z "$stopping" ]; then
  # Which one, and how: its own log lines just above say why.
  echo "$(date -u '+%Y-%m-%d %H:%M:%S') ERROR [entrypoint] The ${names[${ended:-0}]:-unknown} process stopped unexpectedly (exit code $code); stopping the others so Docker restarts the container" >&2
  exit 1
fi
