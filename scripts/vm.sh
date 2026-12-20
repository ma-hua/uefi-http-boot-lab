#!/usr/bin/env bash
set -eu
if [[ $# != 1 || ! $1 =~ ^[12]$ ]]; then
    echo '用法：bash vm.sh 1 或 bash vm.sh 2' >&2
    exit 2
fi
N=$1
cd -- "$(dirname -- "$0")/.."

# 进入实验网络后，以调用者身份运行 QEMU。
exec sudo ip netns exec hboot sudo -u "$(id -un)" env DISPLAY="$DISPLAY" XDG_RUNTIME_DIR="$XDG_RUNTIME_DIR" HOME="$HOME" GDK_BACKEND=x11 \
 qemu-system-x86_64 -readconfig config/common.cfg -readconfig "config/c$N.cfg" \
 -name "HTTP-C$N" -smp 1 -nodefaults -display gtk -monitor stdio -S
