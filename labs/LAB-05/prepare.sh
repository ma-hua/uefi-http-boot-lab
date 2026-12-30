#!/bin/bash
set -euo pipefail
src=$(realpath "${1:-/usr/lib/ipxe/snponly.efi}")
cd -- "$(dirname -- "$0")"
mkdir -p firmware optional
cp -n /usr/share/seabios/bios-256k.bin firmware/bios-256k.bin
cp -n /usr/lib/ipxe/qemu/pxe-virtio.rom firmware/pxe-virtio.rom
cp -n "$src" optional/snponly.efi
