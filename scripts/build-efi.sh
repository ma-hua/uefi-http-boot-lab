#!/usr/bin/env bash
# Ubuntu/WSL: sudo apt install gcc-mingw-w64-x86-64-posix
set -eu
cd -- "$(dirname -- "$0")/.."
if [ "$#" = 0 ]; then set -- one two gamma; fi
for name in "$@"; do
    case "$name" in
        one|two) src="www/$name.c" ;;
        gamma) src=src/LAB-03/gamma.c ;;
        *) echo "Unknown EFI target: $name" >&2; exit 1 ;;
    esac
    x86_64-w64-mingw32-gcc -std=c11 -Os -Wall -ffreestanding -mno-red-zone \
        -fno-stack-protector -fno-asynchronous-unwind-tables -nostdlib -s -Iwww \
        -Wl,--subsystem,10,--image-base,0x400000,--no-insert-timestamp,-e,entry \
        "$src" -o "www/$name.efi"
done
