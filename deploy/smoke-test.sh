#!/bin/sh
# Runs inside the image (see the `smoke` stage in the Dockerfile): starts the
# real entrypoint twice on the same data and checks health, page, static files
# and the pre-migration backup.
set -eu
export SECRET_KEY=smoke-test-only ALLOWED_HOSTS=smoke.test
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
    request = urllib.request.Request("http://127.0.0.1:8000" + path, headers={"Host": "smoke.test"})
    return urllib.request.urlopen(request, timeout=5).read().decode()
version = os.environ["APP_VERSION"]
assert json.loads(get("/healthz"))["version"] == version
page = get("/")
assert f"Version {version}" in page
assert "color-scheme" in get(re.search(r'href="(/static/[^"]+\.css)"', page)[1])
PY
  kill -TERM "$pid"
  wait "$pid" || { echo "unclean shutdown"; exit 1; }
done
ls /data/backups/app-*.sqlite3
echo "smoke test passed"
