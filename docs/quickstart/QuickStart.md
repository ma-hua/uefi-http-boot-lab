# Quick Start · Local Development Environment

This guide sets up the project on Windows using WSL2 and Ubuntu 22.04, then builds and runs LAB-04B. The same build and test workflow applies to the other labs.

**LAB-05 and full-suite builds:** After importing OVMF, run `sudo apt install seabios ipxe-qemu ipxe qemu-system-gui` and `bash labs/LAB-05/prepare.sh`. Follow the [three-client manual](../lab-05/manual.html). Use WSLg or a graphical Linux session to see iPXE markers; serial logs alone may not show them.

The full labs require an x86-64 Ubuntu environment with working KVM and TUN/TAP devices. WSL2 does not guarantee KVM access on every Windows machine. If KVM is unavailable, use a Linux host with hardware virtualization enabled; the full YAML labs cannot run without it.

## 1. Install WSL2 and Ubuntu

In **Administrator PowerShell**:

```powershell
wsl --install -d Ubuntu-22.04
```

Restart if prompted, open Ubuntu, and create your Linux user. Verify the distribution is using WSL2:

```powershell
wsl --list --verbose
```

Ubuntu should show version `2`.

## 2. Clone the project

In Ubuntu:

```bash
cd ~
git clone --branch refactor/iac-2-draft https://github.com/ma-hua/uefi-http-boot-lab.git
cd uefi-http-boot-lab
```

The examples below run from the repository root. To work in VS Code, install the WSL extension and run `code .` from this Ubuntu terminal.

## 3. Install dependencies and check virtualization

Install the project's tools:

```bash
sudo apt update
sudo apt install git curl python3 python3-yaml python3-virt-firmware \
  qemu-system-x86 dnsmasq-base iproute2 tcpdump util-linux \
  gcc-mingw-w64-x86-64-posix binutils-mingw-w64-x86-64 \
  grub-common grub-efi-amd64-bin e2fsprogs mtools parted
```

Check the architecture and required devices:

```bash
uname -m
ls -l /dev/kvm /dev/net/tun
getent group kvm
```

The architecture should be `x86_64`, and both device files must exist. If your user does not have KVM access and the `kvm` group exists, add the user to the group, then open a fresh Ubuntu login:

```bash
sudo usermod -aG kvm "$USER"
```

Running a lab's server and clients uses `sudo`; building and checking should be done as your ordinary user.

**LAB-06 and full-suite builds:** Install `ipxe` and follow the [Declarative Deployment Management manual](../lab-06/manual.html#prepare) to copy `snponly.efi` into LAB-06's own optional directory. No graphical desktop is needed.

## 4. Import OVMF firmware

Firmware is not included in the repository. If your system has both 4M OVMF files in `/usr/share/OVMF`, run `bash labs/import-firmware.sh`. Otherwise, the following example extracts the Ubuntu package used in testing:

```bash
curl -fLO https://archive.ubuntu.com/ubuntu/pool/main/e/edk2/ovmf_2024.02-2ubuntu0.10_all.deb
mkdir -p /tmp/uefi-lab-ovmf
dpkg-deb -x ovmf_2024.02-2ubuntu0.10_all.deb /tmp/uefi-lab-ovmf
bash labs/import-firmware.sh /tmp/uefi-lab-ovmf/usr/share/OVMF
```

Use a matching CODE and VARS pair from a trusted source. The import scripts do not overwrite existing copies. To switch firmware, move the old copies out of the lab first, import the new files, and rebuild.

## 5. Set the local Ubuntu username

Find your ordinary Linux username:

```bash
id -un
```

Set `hostUser` in `labs/defaults.yaml` to that username, or add a top-level `hostUser` to an individual lab's `lab.yaml`. Do not use `root`. Keep this host-specific change local. Changing shared defaults requires rebuilding each lab you want to run.

## 6. Build and verify LAB-04B

Run these commands as your ordinary Ubuntu user from the repository root:

```bash
bash labs/LAB-04B/lab.sh plan --resolved
bash labs/LAB-04B/lab.sh plan --commands
bash labs/LAB-04B/lab.sh build
bash labs/LAB-04B/lab.sh check
```

`plan --resolved` prints the merged YAML even before firmware import. `plan --commands` previews the generated commands. `build` saves `build/resolved.yaml` and creates the EFI files, firmware variables, DHCP configuration, and sample disks. `check` verifies the build manifest, inputs, and firmware variables. Successful build and check commands report `BUILD OK` and `CHECK OK`.

### Optional: show QEMU graphics windows

LAB-04B defaults to `display: none`, so QEMU runs without a graphics window. To show one for each client, install the GTK display backend:

```bash
sudo apt install qemu-system-gui
```

In `labs/LAB-04B/lab.yaml`, add this top-level override before building:

```yaml
platform:
  display: gtk
```

Then run the build and check commands above. On WSL, graphical windows require WSLg or another working Linux desktop. The serial output still appears in each client terminal; use **Ctrl+A**, release, then **x** there to exit QEMU.

## 7. Run the two-machine test

Open three Ubuntu terminals, each in the repository root.

**Terminal 1 — server:**

```bash
sudo bash labs/LAB-04B/lab.sh server
```

Wait for `READY` and leave this terminal running.

**Terminal 2 — client C1:**

```bash
sudo bash labs/LAB-04B/lab.sh C1
```

**Terminal 3 — client C2:**

```bash
sudo bash labs/LAB-04B/lab.sh C2
```

With the default configuration, C1 should report `UPDATE` because its installed version is older than its target. C2 should report `RECOVERY` because its disk contains a recovery marker. Both machines use independent snapshots of the sample disk.

The session directory printed by the server contains DHCP and HTTP logs, `boot.pcap`, and client console logs. To exit each client, press **Ctrl+A**, release, then press **x**. After both clients exit, press **Ctrl+C** in the server terminal.

## 8. Build and test all labs

To build and check every lab, then run the automated tests:

```bash
set -e
for lab in labs/LAB-*/lab.sh; do
  bash "$lab" plan
  bash "$lab" build
  bash "$lab" check
done
python3 -B labs/infra/tests/integration/test_infra.py
```

The tests inspect build outputs and do not boot virtual machines. Generated files, firmware, disk images, logs, and packet captures are local and excluded from Git.

For experiment details, see the [lab manuals](../../README.md#实验手册). For the architecture and implementation, start with the [project guide](../reference/overview.md).
