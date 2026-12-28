#!/bin/sh
# Runs inside the image (see the `smoke` stage in the Dockerfile): starts the
# real entrypoint twice on the same data and checks health, page, static files,
# the pre-migration backup, and that a dead scheduler stops the container.
set -eu
export SECRET_KEY=smoke-test-only ALLOWED_HOSTS=smoke.test PACKS_REPO=off HISTORY_REPO=off
# Builds can share a network, so don't assume port 8000 is free.
PORT=$(python -c "import socket; s = socket.socket(); s.bind(('', 0)); print(s.getsockname()[1])")
export PORT
BACKUP_DIR=$(mktemp -d)
export BACKUP_DIR BACKUP_NAME=smoke
pid=
trap '[ -z "$pid" ] || { kill -TERM "$pid" && wait "$pid"; } 2>/dev/null || true' EXIT
[ "$(id -u)" != 0 ] || { echo "image runs as root"; exit 1; }

for run in first second; do
  # Nobody approves the sign-in here, so this also checks that the app doesn't depend on it.
  if [ "$run" = first ]; then export TAILSCALE=private; else export TAILSCALE=off; fi
  # The first run has no marker, like a missing drive, so its backups stay in /data/backups.
  # The second run has the HDD: its data moves there from /data, and stays off the SSD.
  if [ "$run" = second ]; then touch "$BACKUP_DIR/.devenv-backups"; export DRIVE="$BACKUP_DIR"; fi
  deploy/entrypoint.sh &
  pid=$!
  n=0
  until python deploy/healthcheck.py 2>/dev/null; do
    n=$((n + 1))
    [ "$n" -lt 45 ] && kill -0 "$pid" || { echo "app did not become healthy ($run start)"; exit 1; }
    sleep 1
  done
  RUN=$run python - <<'PY'
import http.cookiejar, json, os, re, time, urllib.parse, urllib.request
base = f"http://localhost:{os.environ['PORT']}"
cookies = urllib.request.HTTPCookieProcessor(http.cookiejar.CookieJar())
browser = urllib.request.build_opener(cookies)
def get(path, data=None):
    data = urllib.parse.urlencode(data).encode() if data else None
    # Signing in waits while a data build is writing.
    return browser.open(base + path, data, timeout=90).read().decode()
def token(page):
    return re.search(r'name="csrfmiddlewaretoken" value="([^"]+)"', page)[1]
version = os.environ["APP_VERSION"]
assert json.loads(get("/healthz"))["version"] == version
page = get("/")
assert f"Version {version}" in page
assert "color-scheme" in get(re.search(r'href="(/static/[^"]+\.css)"', page)[1])
if "Create the first account" in page:
    password = "smoke-test-only-1"
    page = get("/setup/", {"csrfmiddlewaretoken": token(page), "username": "smoke", "password1": password, "password2": password})
    assert "Sign out" in page and "Sign out" in get("/indicators/")
    # Make an API token, which asks for the password again, and use it without being signed in.
    page = get("/connect/", {"csrfmiddlewaretoken": token(get("/connect/")), "name": "smoke", "days": "30"})
    page = get("/account/confirm/?next=/connect/", {"csrfmiddlewaretoken": token(page), "password": password})
    secret = re.search(r"bma_[\w-]{43}", page)[0]
    for path, start in (("", '{"@odata'), ("$metadata", "<?xml"), ("Indicators?$format=csv", "code,")):
        asked = urllib.request.Request(f"{base}/api/odata/{path}", headers={"Authorization": f"Bearer {secret}"})
        assert urllib.request.urlopen(asked, timeout=90).read().decode().startswith(start), path
    # Make a flow (Read, then Save) and run it in the sandbox.
    page = get("/flows/", {"csrfmiddlewaretoken": token(get("/flows/")), "name": "smoke"})
    place = re.search(r'"/flows/([0-9]+)/', page)[1]
    place = f"/flows/{place}/"
    get(place + "run", {"csrfmiddlewaretoken": token(page)})
    for _ in range(180):  # the first data build can hold it up
        status = json.loads(get(place + "status"))["run"]
        if not status["active"]:
            break
        time.sleep(0.5)
    if "turned off" in status["error"]:
        print("NOTE: this builder has no sandbox, so flows were refused")
    else:
        assert status["state"] == "done", status
        # Design a page and print it with Chrome.
        page = get("/reports/", {"csrfmiddlewaretoken": token(get("/reports/")), "name": "smoke", "start": "blank"})
        place = re.search(r'data-url="(/reports/[0-9]+/)status"', page)[1]
        css = ".page::after { content: 'Smoke test' }"
        page = get(place, {"csrfmiddlewaretoken": token(page), "name": "smoke", "css": css})
        get(place + "export", {"csrfmiddlewaretoken": token(page)})
        for _ in range(120):
            if not json.loads(get(place + "status"))["active"]:
                break
            time.sleep(0.5)
        page = get(place)
        link = re.search(r"/reports/files/[0-9]+", page)
        assert link, re.findall(r"No PDF was made.*", page)
        pdf = browser.open(base + link[0], timeout=20).read()
        assert pdf.startswith(b"%PDF-") and b"/Count 1" in pdf and b"OpenSans" in pdf
        print("made a PDF of", len(pdf), "bytes")
else:
    assert "Sign in" in page and os.environ["RUN"] == "second"
    # The limit on guessing is shared by the web processes.
    def guess():
        data = {"csrfmiddlewaretoken": re.search(r'name="csrfmiddlewaretoken" value="([^"]+)"', get("/login/"))[1]}
        return get("/login/", {**data, "login": "smoke", "password": "wrong"})
    assert "match an account" in guess()
    assert any("Too many failed attempts" in guess() for _ in range(6))
PY
  if [ "$run" = first ]; then
    tailscale --socket=/tmp/tailscaled.sock status --json | grep -q BackendState || { echo "tailscale is not running"; exit 1; }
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
ls "$BACKUP_DIR"/smoke/app-*.sqlite3
# The first run's data moved to the HDD whole, and the second run used it there.
moved="$BACKUP_DIR/benchmarkingapp/data"
[ -f "$moved/moved-from-ssd" ] && [ -d "$moved/tmp" ] || { echo "the data didn't move to the drive"; exit 1; }
python - "$moved/app.sqlite3" <<'PY'
import sqlite3, sys
db = sqlite3.connect(sys.argv[1])
assert db.execute("SELECT COUNT(*) FROM accounts_user WHERE username = 'smoke'").fetchone()[0] == 1
assert db.execute("SELECT COUNT(*) FROM gold_run").fetchone()[0] >= 1, "the first run's flow is lost"
PY
unset DRIVE
# Without the drive's marker, the app waits rather than write to the SSD.
if DRIVE=/nonexistent WAIT=0 deploy/entrypoint.sh; then echo "app ran without its drive"; exit 1; fi
# The scheduler makes the first nightly copy as soon as it starts; the drive wasn't there yet.
ls /data/backups/daily/app-*.sqlite3
python deploy/sqlite-backup.py --daily
ls "$BACKUP_DIR"/smoke/daily/app-*.sqlite3
# Every rule pack in the image must be valid, or a new install would start without one.
python manage.py check_packs
python manage.py shell -c "from silver.models import RulePack as P; assert P.objects.filter(state='active').exists()"
# The collector: refuses to run without the drive, then checks the files once and stops cleanly.
unset SECRET_KEY ALLOWED_HOSTS
if DRIVE=/nonexistent WAIT=0 deploy/collector.sh; then echo "collector ran without its drive"; exit 1; fi
# Council spending is over 60 MB at a first check, and all the sources over 1 GB: one small one,
# not on gov.scot, which sometimes refuses GitHub's runners (0.9.10, 0.9.11, 0.9.13).
export DRIVE="$BACKUP_DIR" COLLECT_SPENDING=false COLLECT_SOURCES=sds
export DATA_DIR="$DRIVE/benchmarkingapp-collector/data"
deploy/collector.sh &
pid=$!
n=0  # up to three minutes: the LGBF's site sometimes takes ten seconds a request
until [ -f "$DATA_DIR/last-ok" ]; do
  n=$((n + 1))
  [ "$n" -lt 180 ] && kill -0 "$pid" || { echo "the collector did not finish a check"; exit 1; }
  sleep 1
done
python deploy/collector-health.py
# The app reaches it with the key it made, and nobody else does.
key="$(cat "$DATA_DIR/app-key")"
link() {
  DATA_DIR=/data SECRET_KEY=x COLLECTOR_URL="http://127.0.0.1:${PORT:-8000}" COLLECTOR_KEY="$1" \
    python manage.py shell -c "from silver import collector_api; print(collector_api.call())"
}
if link "not-the-key-not-the-key-not-the-key-1234" 2>/dev/null; then echo "the collector took a wrong key"; exit 1; fi
[ ! -e "$DATA_DIR/app-linked" ] || { echo "a wrong key linked the app"; exit 1; }
link "$key" | grep -q "'drafts'" || { echo "the app could not reach the collector"; exit 1; }
[ -e "$DATA_DIR/app-linked" ] || { echo "the collector did not notice the app"; exit 1; }
python deploy/collector-key.py 2>&1 >/dev/null | grep -q "Linked to the app" || { echo "the key is still shown"; exit 1; }
for process in $(cat "/proc/$pid/task/$pid/children"); do
  if grep -q gunicorn "/proc/$process/cmdline" && tr '\0' '\n' <"/proc/$process/environ" | grep -q '^GH_TOKEN='; then
    echo "the listening process has the GitHub token"; exit 1
  fi
done
kill -TERM "$pid"
wait "$pid" || { echo "unclean collector shutdown"; exit 1; }
pid=
# The guidance's PDFs are read in the sandbox, with the image's own Python.
python - <<'PDF' || { echo "a PDF could not be read"; exit 1; }
import io, json, subprocess, sys
import pypdf
writer, made = pypdf.PdfWriter(), io.BytesIO()
writer.add_blank_page(100, 100)
writer.write(made)
done = subprocess.run([sys.executable, "-I", "silver/pdf_kernel.py"], input=made.getvalue(), capture_output=True)
sys.exit(json.loads(done.stdout or "0") != [""])
PDF
echo "smoke test passed"
