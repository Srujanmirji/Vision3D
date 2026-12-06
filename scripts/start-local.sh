#!/bin/sh
# Run the production frontend and backend together on localhost.
set -eu

root=$(cd "$(dirname "$0")/.." && pwd)
python="$root/.venv/bin/python"
next="$root/frontend/node_modules/next/dist/bin/next"

if [ ! -x "$python" ] || [ ! -f "$root/backend/.env" ] || [ ! -f "$next" ]; then
    echo "Run sh scripts/setup.sh first." >&2
    exit 1
fi
if [ ! -s "$root/frontend/.next/BUILD_ID" ]; then
    echo "Build the frontend first: (cd frontend && corepack pnpm build)" >&2
    exit 1
fi
command -v node >/dev/null || { echo "Node.js 24 must be on PATH." >&2; exit 1; }

backend_pid=
frontend_pid=
cleanup() {
    trap '' INT TERM HUP
    for pid in "$backend_pid" "$frontend_pid"; do
        [ -z "$pid" ] || kill "$pid" 2>/dev/null || :
    done
    for pid in "$backend_pid" "$frontend_pid"; do
        [ -z "$pid" ] || wait "$pid" 2>/dev/null || :
    done
}
trap cleanup EXIT
trap 'exit 130' INT
trap 'exit 143' TERM
trap 'exit 129' HUP

(
    cd "$root/backend"
    set -a
    # shellcheck source=/dev/null
    . ./.env
    set +a
    exec "$python" -m uvicorn app.main:app --host 127.0.0.1 --port 8000 --no-proxy-headers --no-access-log
) &
backend_pid=$!

(
    cd "$root/frontend"
    exec node "$next" start --hostname 127.0.0.1 --port 3000
) &
frontend_pid=$!

echo "Vision3D is starting at http://localhost:3000. Press Ctrl+C to stop both services."
while kill -0 "$backend_pid" 2>/dev/null && kill -0 "$frontend_pid" 2>/dev/null; do
    sleep 1
done
echo "A Vision3D service exited. Check the output above for the cause." >&2
exit 1
