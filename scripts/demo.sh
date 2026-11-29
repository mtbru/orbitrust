#!/usr/bin/env bash
# Start, stop or show the OrbiTrust demo: the real service (engine, every
# detection method), the mock service and the web front end.
#
#   scripts/demo.sh start    start all three, wait until they answer, print the addresses
#   scripts/demo.sh stop     stop what start started
#   scripts/demo.sh status   show what runs
#   scripts/demo.sh warm [--confirm]   check every example once on the running service, so later
#                            checks are fast; uncached ones cost units and need --confirm
#
# Settings (environment, with defaults):
#   ORBITRUST_CDSE_ENV     Copernicus login file (KEY=value)       <repo>/.env, else the one in the main
#                          checkout when this is a git worktree; the service reads it, this script never does
#   ORBITRUST_CACHE        Sentinel-1 rasters and outlines          <repo>/cache
#   ORBITRUST_RESULTS      results, records, logs of this script    <repo>/results
#   ORBITRUST_SIGNING_KEY  private Ed25519 key for the records      <results>/demo/issuer.key (made if missing)
#   ORBITRUST_BUILDINGS    buildings GeoPackage                     <cache>/demo-buildings.gpkg (made if missing)
#   DEMO_BUILDINGS_EXTRA   GeoPackage whose buildings join the demo file when it is made
#   ORBITRUST_SCORER       default method                           departure
#   ORBITRUST_GEOCODE_COUNTRIES  address search countries (ISO, comma list)  empty = worldwide
#   DEMO_API_PORT / DEMO_MOCK_PORT / DEMO_WEB_PORT                  8100 / 8101 / 5174
#   PYTHON                 interpreter with requirements*.txt       <repo>/.venv/bin/python
# The ports 8100 and 8101 are the ones web/approaches.json names.
set -euo pipefail

REPO="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
PYTHON="${PYTHON:-$REPO/.venv/bin/python}"
login_file() {
  local main
  if [ -f "$REPO/.env" ]; then echo "$REPO/.env"; return; fi
  main="$(git -C "$REPO" rev-parse --path-format=absolute --git-common-dir 2>/dev/null)" || main=""
  if [ -n "$main" ] && [ -f "$(dirname "$main")/.env" ]; then echo "$(dirname "$main")/.env"; return; fi
  echo "$REPO/.env"
}
export ORBITRUST_CDSE_ENV="${ORBITRUST_CDSE_ENV:-$(login_file)}"
export ORBITRUST_CACHE="${ORBITRUST_CACHE:-$REPO/cache}"
export ORBITRUST_RESULTS="${ORBITRUST_RESULTS:-$REPO/results}"
export ORBITRUST_SIGNING_KEY="${ORBITRUST_SIGNING_KEY:-$ORBITRUST_RESULTS/demo/issuer.key}"
export ORBITRUST_BUILDINGS="${ORBITRUST_BUILDINGS:-$ORBITRUST_CACHE/demo-buildings.gpkg}"
export ORBITRUST_SCORER="${ORBITRUST_SCORER:-departure}"
# Address search and suggestions worldwide unless set (the service's own default is "ua").
export ORBITRUST_GEOCODE_COUNTRIES="${ORBITRUST_GEOCODE_COUNTRIES-}"
API_PORT="${DEMO_API_PORT:-8100}"
MOCK_PORT="${DEMO_MOCK_PORT:-8101}"
WEB_PORT="${DEMO_WEB_PORT:-5174}"
export ORBITRUST_VERIFY_URL="${ORBITRUST_VERIFY_URL:-http://127.0.0.1:$WEB_PORT/verify?record={record_id}}"
RUN="$ORBITRUST_RESULTS/demo"
NAMES=(api mock web)

port_of() {
  case "$1" in api) echo "$API_PORT" ;; mock) echo "$MOCK_PORT" ;; web) echo "$WEB_PORT" ;; esac
}

url_of() {
  case "$1" in
    api) echo "http://127.0.0.1:$API_PORT/api/health" ;;
    mock) echo "http://127.0.0.1:$MOCK_PORT/api/health" ;;
    web) echo "http://127.0.0.1:$WEB_PORT/" ;;
  esac
}

what_of() {
  case "$1" in
    api) echo "real service, engine and every method (default $ORBITRUST_SCORER)" ;;
    mock) echo "mock service, example answers" ;;
    web) echo "front end (Vite dev server)" ;;
  esac
}

running() {
  local pid
  pid="$(cat "$RUN/$1.pid" 2>/dev/null)" || return 1
  kill -0 "$pid" 2>/dev/null
}

port_busy() {
  "$PYTHON" - "$1" <<'EOF'
import socket, sys
with socket.socket() as s:
    s.settimeout(0.5)
    sys.exit(0 if s.connect_ex(("127.0.0.1", int(sys.argv[1]))) == 0 else 1)
EOF
}

answers() {
  "$PYTHON" - "$1" <<'EOF'
import sys, urllib.request
try:
    urllib.request.urlopen(sys.argv[1], timeout=2)
except Exception:
    sys.exit(1)
EOF
}

prepare() {
  [ -x "$PYTHON" ] || { echo "no Python at $PYTHON: python3 -m venv .venv && .venv/bin/pip install -r requirements.txt -r requirements-dev.txt -e . (and requirements-ml.txt or torch for the learned methods)"; exit 1; }
  [ -d "$REPO/web/node_modules" ] || { echo "web/node_modules missing: (cd web && npm ci)"; exit 1; }
  if [ -f "$ORBITRUST_CDSE_ENV" ]; then
    echo "Copernicus login: the service reads $ORBITRUST_CDSE_ENV"
  else
    echo "note: no Copernicus login file at $ORBITRUST_CDSE_ENV; checks fail where a pass or picture is not cached"
  fi
  [ -d "$ORBITRUST_CACHE/s1" ] || echo "note: no Sentinel-1 cache in $ORBITRUST_CACHE/s1; every check fetches its passes"
  mkdir -p "$RUN"
  if [ ! -f "$ORBITRUST_SIGNING_KEY" ]; then
    "$PYTHON" -c "import sys; from pathlib import Path; from orbitrust import record; record.keygen(Path(sys.argv[1]), Path(sys.argv[1]).with_suffix('.pub'))" "$ORBITRUST_SIGNING_KEY"
    echo "made a demo signing key at $ORBITRUST_SIGNING_KEY (records signed with it do not match keys/issuer.pub)"
  fi
  if [ ! -f "$ORBITRUST_BUILDINGS" ]; then
    "$PYTHON" "$REPO/scripts/demo_buildings.py" --cache "$ORBITRUST_CACHE" --out "$ORBITRUST_BUILDINGS" \
      ${DEMO_BUILDINGS_EXTRA:+--extra "$DEMO_BUILDINGS_EXTRA"}
  fi
}

launch() {
  local name="$1"
  shift
  if running "$name"; then
    echo "$name already runs (pid $(cat "$RUN/$name.pid"))"
    return
  fi
  if port_busy "$(port_of "$name")"; then
    echo "port $(port_of "$name") is taken by another program; set DEMO_${name^^}_PORT or stop it"
    exit 1
  fi
  setsid nohup "$@" > "$RUN/$name.log" 2>&1 < /dev/null &
  echo $! > "$RUN/$name.pid"
}

wait_for() {
  local name="$1"
  for _ in $(seq 1 120); do
    if answers "$(url_of "$name")"; then return 0; fi
    running "$name" || { echo "$name stopped; last lines of $RUN/$name.log:"; tail -20 "$RUN/$name.log"; exit 1; }
    sleep 0.5
  done
  echo "$name does not answer at $(url_of "$name") after 60 s; see $RUN/$name.log"
  exit 1
}

show() {
  printf '%-5s %-6s %-8s %-28s %s\n' name port state address what
  for name in "${NAMES[@]}"; do
    local state=stopped
    running "$name" && state="pid $(cat "$RUN/$name.pid")"
    printf '%-5s %-6s %-8s %-28s %s\n' "$name" "$(port_of "$name")" "${state%% *}" "http://127.0.0.1:$(port_of "$name")" "$(what_of "$name")"
  done
}

start() {
  prepare
  launch api "$PYTHON" -m orbitrust serve --port "$API_PORT"
  launch mock env ORBITRUST_MOCK=1 "$PYTHON" -m orbitrust serve --mock --port "$MOCK_PORT"
  (cd "$REPO/web" && launch web npm run dev -- --port "$WEB_PORT" --strictPort)
  for name in "${NAMES[@]}"; do wait_for "$name"; done
  show
  echo
  echo "Open http://127.0.0.1:$WEB_PORT/ ; logs and pids in $RUN ; stop with: scripts/demo.sh stop"
}

stop() {
  for name in "${NAMES[@]}"; do
    if running "$name"; then
      kill -TERM -- "-$(cat "$RUN/$name.pid")" 2>/dev/null || kill -TERM "$(cat "$RUN/$name.pid")"
      for _ in $(seq 1 40); do
        running "$name" || break
        sleep 0.25
      done
      running "$name" && kill -KILL -- "-$(cat "$RUN/$name.pid")" 2>/dev/null
      echo "stopped $name (port $(port_of "$name"))"
    fi
    rm -f "$RUN/$name.pid"
  done
}

case "${1:-}" in
  start) start ;;
  stop) stop ;;
  status) show ;;
  warm) shift; "$PYTHON" "$REPO/scripts/warm_examples.py" --service "http://127.0.0.1:$API_PORT" "$@" ;;
  *) sed -n '2,10p' "$0" | sed 's/^# \{0,1\}//'; exit 2 ;;
esac
