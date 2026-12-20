#!/usr/bin/env bash
set -euo pipefail
cd -- "$(dirname -- "$0")/.."
mkdir -p firmware evidence
for f in CODE VARS; do
  cp -n "/usr/share/OVMF/OVMF_${f}_4M.fd" firmware/
done
for f in c1 c2 evidence/lab03-vars; do
  cp -n firmware/OVMF_VARS_4M.fd "$f.fd"
done
sudo ip netns add hboot
sudo ip -n hboot link set lo up
sudo ip -n hboot link add br0 type bridge
sudo ip -n hboot addr add 192.0.2.1/24 dev br0
sudo ip -n hboot link set br0 up
for t in tap1 tap2; do
  sudo ip netns exec hboot ip tuntap add dev "$t" mode tap user "$(id -u)"
  sudo ip -n hboot link set "$t" master br0 up
done
