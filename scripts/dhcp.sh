#!/usr/bin/env bash
set -euo pipefail
cd -- "$(dirname -- "$0")/.."
extra=()
case ${1:-1} in
  1) file=LAB-01/dhcp-only ;;
  2) file=LAB-02/dhcp-boot-conflict; extra+=(--tftp-root="$PWD/www") ;;
  3) file=LAB-03/dhcp ;;
  *) exit 2 ;;
esac
sudo ip netns exec hboot /usr/sbin/dnsmasq --no-daemon --conf-file="$PWD/config/$file.conf" --dhcp-leasefile="$PWD/evidence/lab${1:-1}.leases" "${extra[@]}" 2>&1 | tee -a evidence/dhcp.log
