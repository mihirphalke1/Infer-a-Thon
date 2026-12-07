#!/usr/bin/env bash
set -euo pipefail

cd "$(dirname "$0")/.."
sie_bin="${LANDMARK_SIE_BIN:-.venv-sie/bin/sie-server}"
if ! [[ -x "$sie_bin" ]]; then
    printf 'Install the optional SIE runtime in .venv-sie or provide LANDMARK_SIE_BIN.\n' >&2
    exit 1
fi

models="cross-encoder/ms-marco-MiniLM-L-6-v2,ibm-granite/granite-embedding-english-r2"
port="${LANDMARK_SIE_PORT:-8080}"
export HF_HOME="${HF_HOME:-$PWD/.landmark/sie-hf}"
export SIE_DATA_DIR="$PWD/.landmark/sie"
export SIE_IPC_SOCKET_PATH=".landmark/sie/sie-$port.sock"
export SIE_TELEMETRY_DISABLED=1 HF_HUB_DISABLE_TELEMETRY=1 HF_HUB_DISABLE_IMPLICIT_TOKEN=1
export USE_TF=0
mkdir -p "$SIE_DATA_DIR"
exec "$sie_bin" serve --host 127.0.0.1 --port "$port" --device cpu \
    --models "$models" --preload "$models" --no-remote-serving --log-level warning
