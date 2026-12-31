#!/usr/bin/env bash
set -euo pipefail
source_dir=${1:-/usr/share/OVMF}
source_dir=$(realpath "$source_dir")
cd "$(dirname "$0")"
for lab in LAB-*/; do
  inputs=$(PYTHONPATH=../infra/src python3 -B -c '
import sys
from pathlib import Path
from config.model import declaration, firmware_inputs
_, lab = declaration(Path(sys.argv[1]))
print(*firmware_inputs(lab.spec), sep="\n")
' "${lab}lab.yaml")
  for f in OVMF_CODE_4M.fd OVMF_VARS_4M.fd; do
    grep -Fxq "firmware/$f" <<< "$inputs" || continue
    mkdir -p "${lab}firmware"
    cp -n "$source_dir/$f" "${lab}firmware/$f"
  done
done
