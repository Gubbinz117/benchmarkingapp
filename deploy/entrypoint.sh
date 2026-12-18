#!/bin/bash
# Back up, migrate, then run the web server, scheduler and background jobs together.
# If one stops, stop the others and exit, so Docker restarts the container.
set -euo pipefail
cd "$(dirname "$0")/.."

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
if [ "${TAILSCALE:-off}" != off ]; then
  deploy/tailscale.sh &
  processes+=($!)
fi

[ -n "$stopping" ] || wait -n || true
kill -TERM "${processes[@]}" 2>/dev/null || true
wait "${processes[@]}" || true
[ -n "$stopping" ] || { echo "A process stopped unexpectedly" >&2; exit 1; }
