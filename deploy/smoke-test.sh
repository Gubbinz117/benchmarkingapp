#!/bin/sh
# Runs inside the image (see the `smoke` stage in the Dockerfile): starts the
# real entrypoint twice on the same data and checks health, page, static files,
# the pre-migration backup, and that a dead scheduler stops the container.
set -eu
export SECRET_KEY=smoke-test-only ALLOWED_HOSTS=smoke.test
# Builds can share a network, so don't assume port 8000 is free.
PORT=$(python -c "import socket; s = socket.socket(); s.bind(('', 0)); print(s.getsockname()[1])")
export PORT
pid=
trap '[ -z "$pid" ] || { kill -TERM "$pid" && wait "$pid"; } 2>/dev/null || true' EXIT
[ "$(id -u)" != 0 ] || { echo "image runs as root"; exit 1; }

for run in first second; do
  deploy/entrypoint.sh &
  pid=$!
  n=0
  until python deploy/healthcheck.py 2>/dev/null; do
    n=$((n + 1))
    [ "$n" -lt 30 ] && kill -0 "$pid" || { echo "app did not become healthy ($run start)"; exit 1; }
    sleep 1
  done
  python - <<'PY'
import json, os, re, urllib.request
def get(path):
    request = urllib.request.Request(f"http://127.0.0.1:{os.environ['PORT']}{path}", headers={"Host": "smoke.test"})
    return urllib.request.urlopen(request, timeout=5).read().decode()
version = os.environ["APP_VERSION"]
assert json.loads(get("/healthz"))["version"] == version
page = get("/")
assert f"Version {version}" in page
assert "color-scheme" in get(re.search(r'href="(/static/[^"]+\.css)"', page)[1])
PY
  if [ "$run" = first ]; then
    kill -TERM "$pid"
    wait "$pid" || { echo "unclean shutdown"; exit 1; }
  else
    # A dead scheduler must stop the container, so that Docker restarts it. Look only at
    # our own children, because builds on the same builder can see each other's processes.
    scheduler=
    for child in $(cat "/proc/$pid/task/$pid/children"); do
      if grep -q run_scheduler "/proc/$child/cmdline"; then scheduler=$child; fi
    done
    [ -n "$scheduler" ] || { echo "scheduler is not running"; exit 1; }
    kill -KILL "$scheduler"
    if wait "$pid"; then echo "kept quiet about a dead scheduler"; exit 1; fi
  fi
  pid=
done
ls /data/backups/app-*.sqlite3
echo "smoke test passed"
