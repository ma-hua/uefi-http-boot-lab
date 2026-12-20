#!/bin/bash
set -euo pipefail
cd "$(dirname "$0")/.."
mkdir -p www/LAB-04 disks/LAB-04 evidence/LAB-04
bash scripts/build-efi.sh one
t=$(mktemp -d)
trap 'rm -rf "$t"' EXIT
for f in config/LAB-04/embedded.cfg www/LAB-04/*.cfg; do grub-script-check "$f"; done
grub-mkstandalone -O x86_64-efi --locales="" --fonts="" --themes="" --modules="sleep true serial normal efinet net http part_gpt fat ext2 search search_label loadenv test chain linux cat configfile echo halt reboot" -o www/LAB-04/grubx64.efi boot/grub/grub.cfg=config/LAB-04/embedded.cfg
grub-file --is-x86_64-efi www/LAB-04/grubx64.efi
truncate -s 96M "$t/empty.img"
cp "$t/empty.img" disks/LAB-04/empty.img
parted -s "$t/empty.img" mklabel gpt mkpart ESP fat32 1MiB 33MiB set 1 esp on mkpart system ext4 33MiB 95MiB
truncate -s 32M "$t/esp"
mformat -i "$t/esp" -v LABESP ::
mmd -i "$t/esp" ::/EFI ::/EFI/BOOT
mcopy -i "$t/esp" www/one.efi ::/EFI/BOOT/BOOTX64.EFI
dd if="$t/esp" of="$t/empty.img" bs=1M seek=1 conv=notrunc status=none
mkdir -p "$t/root/etc/boot-lab"
envfile="$t/root/etc/boot-lab/installation.env"
for name in current outdated broken; do
 version=2.0.0
 status=complete
 if [[ $name == outdated ]]; then version=1.0.0; fi
 if [[ $name == broken ]]; then status=installing; fi
 grub-editenv "$envfile" create
 grub-editenv "$envfile" set device_role=demo installed_version=$version install_status=$status
 mkfs.ext4 -q -F -L LABSYS -d "$t/root" "$t/sys-$name" 63488k
 cp "$t/empty.img" "$t/$name.img"
 dd if="$t/sys-$name" of="$t/$name.img" bs=1M seek=33 conv=notrunc status=none
 cp "$t/$name.img" disks/LAB-04/
done
