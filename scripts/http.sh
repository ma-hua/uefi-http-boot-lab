#!/usr/bin/env bash
set -euo pipefail
cd -- "$(dirname -- "$0")/.."
# 仅发布 www 中的文件，前台运行，按 Ctrl+C 停止。
sudo ip netns exec hboot python3 -u -m http.server 80 --bind 192.0.2.1 --directory "$PWD/www" 2>&1 | tee -a evidence/http.log
