#!/bin/sh
# Prepares a fresh dev container. Safe to re-run.
set -eu
cd "$(dirname "$0")/.."
# The repo is public: keep personal email addresses out of commits.
git config user.email "41050368+Gubbinz117@users.noreply.github.com"
mise trust -q mise.toml
mise install
mise exec -- uv sync --locked
mkdir -p data
DEBUG=true mise exec -- uv run python manage.py migrate --noinput
DEBUG=true mise exec -- uv run python manage.py createcachetable

# Watch the published files daily (.devenv/watch.sh). on-start.sh runs after this, at every start.
start="$HOME/.devenv/on-start.sh"
line="setsid nohup \"$PWD/.devenv/watch.sh\" >/dev/null 2>&1 </dev/null &"
if [ -d "$HOME/.devenv" ] && ! grep -qsF "$PWD/.devenv/watch.sh" "$start"; then
  [ -f "$start" ] || printf '#!/bin/sh\n' >"$start"
  printf '%s\n' "$line" >>"$start"
  chmod +x "$start"
fi
