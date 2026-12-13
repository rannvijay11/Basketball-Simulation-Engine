#!/usr/bin/env bash
# Launch the Courtside 27 NBA manager career UI.
#
# Android/OpenCode safe: run with `bash run_ui.sh` (shared storage is noexec).
# Optional first argument is the port, e.g. `bash run_ui.sh 8128`.

set -e

export PREFIX="${PREFIX:-/data/user/0/com.oc.ide/files/usr}"
export HOME="${HOME:-/data/user/0/com.oc.ide/files}"
export PATH="$PREFIX/bin:$HOME/runtime/bin:$PATH"

cd "$(dirname "$0")"

PORT="${1:-8128}"
PYTHON="${PYTHON:-python3}"

echo "Starting Courtside 27 UI on http://127.0.0.1:${PORT}/"
exec "$PYTHON" -m Game serve --host 127.0.0.1 --port "$PORT" --open
