#!/usr/bin/env bash
set -euo pipefail
source_dir=${1:-/usr/share/OVMF}
source_dir=$(realpath "$source_dir")
cd "$(dirname "$0")"
for lab in LAB-*/; do
  for f in OVMF_CODE_4M.fd OVMF_VARS_4M.fd; do
    expected=$(awk -v key="firmware/$f:" '$1 == key {print $2}' "$lab/lab.yaml")
    printf '%s  %s\n' "$expected" "$source_dir/$f" | sha256sum -c -
    mkdir -p "${lab}firmware"
    cp -n "$source_dir/$f" "${lab}firmware/$f"
    printf '%s  %s\n' "$expected" "${lab}firmware/$f" | sha256sum -c -
  done
done
