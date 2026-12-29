#!/usr/bin/env bash
set -euo pipefail
source_dir=${1:-/usr/share/OVMF}
source_dir=$(realpath "$source_dir")
cd "$(dirname "$0")"
for lab in LAB-*/; do
  config=$(bash "${lab}lab.sh" plan --resolved)
  for f in OVMF_CODE_4M.fd OVMF_VARS_4M.fd; do
    expected=$(python3 -c 'import sys, yaml; print(yaml.safe_load(sys.stdin)["sha256"].get(sys.argv[1], ""))' "firmware/$f" <<< "$config")
    if [[ -z "$expected" ]]; then continue; fi
    printf '%s  %s\n' "$expected" "$source_dir/$f" | sha256sum -c -
    mkdir -p "${lab}firmware"
    cp -n "$source_dir/$f" "${lab}firmware/$f"
    printf '%s  %s\n' "$expected" "${lab}firmware/$f" | sha256sum -c -
  done
done
