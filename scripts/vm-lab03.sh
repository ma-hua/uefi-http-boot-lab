#!/usr/bin/env bash
set -eu
cd -- "$(dirname -- "$0")/.."
dir=config/LAB-03
profile=$(cat "$dir/device.txt")
exec sudo ip netns exec hboot sudo -u "$(id -un)" env DISPLAY="$DISPLAY" XDG_RUNTIME_DIR="$XDG_RUNTIME_DIR" HOME="$HOME" GDK_BACKEND=x11 \
 qemu-system-x86_64 -readconfig config/common.cfg -readconfig "$dir/nic01.cfg" \
 -drive if=pflash,format=raw,unit=1,file=evidence/lab03-vars.fd -smbios "$profile" \
 -name "LAB03-C1" -smp 1 -nodefaults -display gtk -monitor stdio -S
