#!/usr/bin/env bash
set -e
export PREFIX="${PREFIX:-/data/user/0/com.oc.ide/files/usr}"
export HOME="${HOME:-/data/user/0/com.oc.ide/files}"
export PATH="$PREFIX/bin:$HOME/runtime/bin:$PATH"
cd "$(dirname "$0")"
PORT="${1:-8000}"
exec "${PYTHON:-python3}" -m basketball_sim ui --host 127.0.0.1 --port "$PORT"
