#!/bin/bash
set -euo pipefail
cd -- "$(dirname -- "$0")"
if [[ ${1:-} == maintenance ]]; then
    set -- service -- "$@"
fi
exec python3 -B ../../infra/src/lab.py "$@"
