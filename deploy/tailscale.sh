#!/bin/bash
# Gives the app an HTTPS address through Tailscale (see docs/HTTPS.md). TAILSCALE=private: only
# for the owner's own devices. TAILSCALE=public: for anyone on the internet.
# Trouble here never stops the app: it keeps trying, and the app still works at home.
set -uo pipefail
umask 077
state="${DATA_DIR:-/data}/tailscale"
socket=/tmp/tailscaled.sock
cli=(tailscale "--socket=$socket")
export HOME="$state"
mkdir -p "$state"

stopping= daemon= setup=
trap 'stopping=1; kill -TERM $setup $daemon 2>/dev/null' TERM INT

# Waits for approval if needed. Both steps print a link to open when they need one.
connect() {
  until [ -S "$socket" ]; do sleep 0.2; done
  if [ "$TAILSCALE" = public ]; then mode=funnel; else mode=serve; fi
  until "${cli[@]}" up --reset --accept-dns=false --hostname="${TAILSCALE_NAME:-benchmarking}" \
    && "${cli[@]}" serve reset \
    && "${cli[@]}" "$mode" --bg --yes "http://127.0.0.1:${PORT:-8000}"; do
    echo "Tailscale isn't ready. Trying again in a minute."
    sleep 60
  done
  echo "Tailscale is ready ($TAILSCALE)."
}

while [ -z "$stopping" ]; do
  rm -f "$socket"
  # Userspace networking needs no special permissions.
  tailscaled --tun=userspace-networking --statedir="$state" --socket="$socket" &
  daemon=$!
  connect &
  setup=$!
  wait "$daemon"
  # A signal ends the wait early, so wait again for a clean end.
  wait "$daemon" 2>/dev/null
  kill -TERM "$setup" 2>/dev/null
  [ -n "$stopping" ] || { echo "Tailscale stopped. Starting it again in a minute."; sleep 60 & daemon=$!; wait "$daemon"; }
done
exit 0
