#!/usr/bin/env bash
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "$0")" && pwd)"
export PYTHONPATH="${ROOT_DIR}/python:${PYTHONPATH:-}"

# On Apple Silicon macOS, PicoScope 7's libps2000.dylib is x86_64,
# so run the macOS universal /usr/bin/python3 under Rosetta (arch -x86_64).
if [[ "$(uname -s)" == "Darwin" && "$(uname -m)" == "arm64" ]]; then
    exec arch -x86_64 /usr/bin/python3 -m picoscope2000.web_server "$@"
else
    exec python3 -m picoscope2000.web_server "$@"
fi
