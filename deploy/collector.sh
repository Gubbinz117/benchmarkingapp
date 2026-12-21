#!/bin/bash
# The collector (docs/COLLECTOR.md): the app's image without the web server. It checks the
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
exec python manage.py run_collector
