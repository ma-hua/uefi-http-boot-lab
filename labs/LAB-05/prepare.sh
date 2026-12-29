#!/bin/bash
set -euo pipefail
src=$(realpath "${1:-/usr/lib/ipxe/snponly.efi}")
cd -- "$(dirname -- "$0")"
config=$(bash lab.sh plan --resolved)
mkdir -p firmware optional
import() {
  local hash
  hash=$(python3 -c 'import sys, yaml; print(yaml.safe_load(sys.stdin)["sha256"][sys.argv[1]])' "$2" <<< "$config")
  printf '%s  %s\n' "$hash" "$1" | sha256sum -c -
  cp -n "$1" "$2"
  printf '%s  %s\n' "$hash" "$2" | sha256sum -c -
}
import /usr/share/seabios/bios-256k.bin firmware/bios-256k.bin
import /usr/lib/ipxe/qemu/pxe-virtio.rom firmware/pxe-virtio.rom
import "$src" optional/snponly.efi
