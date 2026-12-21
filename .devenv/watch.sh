#!/bin/bash
# Checks the published files every day for changes that need new reading rules
# (docs/datasets/rule-packs.md). Started by setup.sh and at every container start.
#
# It works in its own clone of main with its own database, so it never touches the
# working copy, and runs only code that has been pushed. It may only push pack/... branches.
#   watch.sh          keep running, once a day from 05:00
#   watch.sh --now    check now
set -u

main() {
  local home="${WATCH_HOME:-$HOME/.local/share/benchmarkingapp-watch}"
  local here url
  here="$(cd "$(dirname "$0")/.." && pwd)"
  url="$(git -C "$here" remote get-url origin)"
  mkdir -p "$home/data"
  # An ntfy address goes in this file, never in the repo: NTFY_URL=https://ntfy.sh/...
  # shellcheck disable=SC1091
  if [ -f "$HOME/.devenv/watch.env" ]; then set -a; . "$HOME/.devenv/watch.env"; set +a; fi
  export DATA_DIR="$home/data" DEBUG=true BACKUP_DIR= PACKS_REPO= PYTHONUNBUFFERED=1

  if [ "${1:-}" = "--now" ]; then
    exec 8>"$home/run.lock"; flock 8
    check "$home" "$url"
    return
  fi
  exec 9>"$home/loop.lock"
  flock -n 9 || return 0   # already running
  while true; do
    if [ "$(date +%H)" -ge 5 ] && [ "$(cat "$home/last-ok" 2>/dev/null)" != "$(date +%F)" ]; then
      if ( exec 8>"$home/run.lock"; flock 8; check "$home" "$url" ) >>"$home/watch.log" 2>&1 9>&-
      then :; else sleep 10800 9>&-; fi
      tail -n 2000 "$home/watch.log" >"$home/watch.log.part" && mv "$home/watch.log.part" "$home/watch.log"
    fi
    sleep 1800 9>&-
  done
}

check() {
  local home="$1" url="$2"
  echo "=== $(date -Is)"
  [ -d "$home/repo/.git" ] || git clone --quiet "$url" "$home/repo" || return 1
  cd "$home/repo" || return 1
  git config user.email "41050368+Gubbinz117@users.noreply.github.com"
  git config user.name "Source watcher"
  git fetch --quiet --prune origin && git reset --quiet --hard origin/main || return 1
  if [ ! -f silver/management/commands/watch_sources.py ]; then
    echo "main doesn't have the watcher yet"
    return 1
  fi
  mise trust -q mise.toml && mise install -q && mise exec -- uv sync --quiet --locked || return 1
  mise exec -- uv run python manage.py migrate --noinput --verbosity 0 || return 1
  mise exec -- uv run python manage.py createcachetable >/dev/null 2>&1
  mise exec -- uv run python manage.py watch_sources --propose || return 1
  date +%F >"$home/last-ok"
}

main "$@"; exit
