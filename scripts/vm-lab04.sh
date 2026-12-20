#!/bin/bash
set -euo pipefail
cd "$(dirname "$0")/.."
if [[ $EUID != 0 ]]; then exec sudo bash scripts/vm-lab04.sh "$@"; fi
if [[ ${1:-} != --inside ]]; then
  exec unshare -n bash scripts/vm-lab04.sh --inside "$@"
fi
[[ $(readlink /proc/self/ns/net) != $(readlink /proc/1/ns/net) ]] || exit 2
runner=${SUDO_USER:-nobody}
fw=${LAB_OVMF:-/usr/share/OVMF}
name=${2:-current}
case $name in current|broken|outdated|empty) ;; *) exit 2;; esac
d=$(mktemp -d)
log=$(mktemp -d "$PWD/evidence/LAB-04/$name-XXXXXX")
echo "$log"
cleanup(){ for p in ${dns:-} ${web:-}; do kill "$p" 2>/dev/null || true; done; rm -rf "$d"; }
trap cleanup EXIT
ip link set lo up
ip link add br0 type bridge
ip addr add 192.0.2.1/24 dev br0
ip link set br0 up
ip tuntap add tap1 mode tap user "$runner"
ip link set tap1 master br0
ip link set tap1 up
dnsmasq -d -C "$PWD/config/LAB-04/dhcp.conf" --leasefile-ro >"$log/dhcp.log" 2>&1 &
dns=$!
python3 -u -m http.server 80 --bind 192.0.2.1 --directory www/LAB-04 >"$log/http.log" 2>&1 &
web=$!
virt-fw-vars -i "$fw/OVMF_VARS_4M.fd" -o "$d/c1.fd" --set-boot-uri http://192.0.2.1/grubx64.efi
chown "$runner" "$d" "$d/c1.fd"
args=(-drive "file=disks/LAB-04/$name.img,format=raw,if=virtio,snapshot=on")
sleep 0.4
kill -0 "$dns" "$web"
runuser -G kvm -u "$runner" -- qemu-system-x86_64 -nodefaults -machine q35,accel=kvm -cpu host -m 1024 -device VGA -display none -serial mon:stdio -no-reboot -drive if=pflash,unit=0,format=raw,readonly=on,file="$fw/OVMF_CODE_4M.fd" -drive if=pflash,unit=1,format=raw,file="$d/c1.fd" -netdev tap,id=lab,ifname=tap1,script=no,downscript=no -device virtio-net-pci,netdev=lab,mac=52:54:00:42:00:01,romfile=,addr=0x5 "${args[@]}" 2>&1 | tee "$log/console.log"
