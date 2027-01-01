
# Quick Start · Local Development Environment

Set up a local test environment on Windows with WSL2. Ubuntu 22.04 is the tested environment.

## 1. Install WSL2 and Ubuntu

If you already have Ubuntu running on WSL2, skip the installation and continue with Step 2.

Otherwise, open **PowerShell as Administrator** and run:

```powershell
wsl --install -d Ubuntu-22.04
```

Restart your computer if prompted. Open Ubuntu, create your Linux user account, then run the following command in PowerShell:

```powershell
wsl --list --verbose
```

The `VERSION` column for Ubuntu should show `2`.

## 2. Clone the project

In Ubuntu, run:

```bash
cd ~
git clone --branch refactor/iac-2-draft https://github.com/ma-hua/uefi-http-boot-lab.git
cd uefi-http-boot-lab
```

To return to the project root in a new Ubuntu terminal, run `cd ~/uefi-http-boot-lab`.

If the project is already on your Windows drive, open the project root in File Explorer, hold **Shift**, right-click an empty area, and select **Open Linux Shell**.

To use VS Code, install the WSL extension and run `code .` in that Ubuntu terminal.

## 3. Install dependencies and check virtualization

Install the tools required by the project:

```bash
sudo apt update
sudo apt install git curl python3 python3-yaml python3-virt-firmware \
  qemu-system-x86 dnsmasq-base iproute2 tcpdump util-linux \
  gcc-mingw-w64-x86-64-posix binutils-mingw-w64-x86-64 \
  grub-common grub-efi-amd64-bin e2fsprogs mtools parted
```

Check the system architecture and required devices:

```bash
uname -m
ls -l /dev/kvm /dev/net/tun
```

The architecture should be `x86_64`, and both device files must exist.

Check KVM access as your regular Linux user:

```bash
test -r /dev/kvm && test -w /dev/kvm && echo "KVM access OK" || echo "KVM access denied"
```

If KVM access is available, continue with Step 4.

### Fix KVM permissions

If KVM access is denied, run:

```bash
sudo groupadd -f kvm
sudo usermod -aG kvm "$USER"
sudo chgrp kvm /dev/kvm
sudo chmod 660 /dev/kvm
```

Save your work in any running WSL sessions, then restart WSL from PowerShell:

```powershell
wsl --shutdown
```

Reopen Ubuntu and check KVM access again.

### KVM permissions reset after restarting WSL

If `/dev/kvm` permissions are reset after restarting WSL, open `/etc/wsl.conf`:

```bash
sudo nano /etc/wsl.conf
```

On Windows 11, add the following configuration:

```ini
[boot]
command = /bin/sh -c "chgrp kvm /dev/kvm && chmod 660 /dev/kvm"
```

Preserve any existing configuration. If a boot command is already configured, incorporate these commands into it instead of replacing it.

Restart WSL and verify KVM access again.

## 4. Import OVMF firmware

The repository does not include firmware. The following example extracts the Ubuntu package used in testing and imports the firmware:

```bash
curl -fLO https://archive.ubuntu.com/ubuntu/pool/main/e/edk2/ovmf_2024.02-2ubuntu0.10_all.deb
mkdir -p /tmp/uefi-lab-ovmf
dpkg-deb -x ovmf_2024.02-2ubuntu0.10_all.deb /tmp/uefi-lab-ovmf
bash labs/import-firmware.sh /tmp/uefi-lab-ovmf/usr/share/OVMF
```

Use CODE and VARS files from a trusted source. To switch firmware, move the old copies out of the lab directory, import the new files, and rebuild.

## 5. Set your local Ubuntu username

Run this command as your regular Linux user to find your username:

```bash
id -un
```

Set `hostUser` in [labs/defaults.yaml](../../labs/defaults.yaml) to that username, or add `hostUser` at the top level of an individual lab’s `lab.yaml`. Do not use `root`.

## 6. Choose, build, and verify a lab

Choose a lab from the [lab manuals](../../README.md#lab-manuals) and follow its instructions to build and verify it.

## 7. Run the two-machine test

Open three Ubuntu terminals and navigate to the project root in each one.

**Terminal 1 — Server:**

```bash
sudo bash labs/LAB-04B/lab.sh server
```

Wait for `READY` and leave the server running.

**Terminal 2 — Client C1:**

```bash
sudo bash labs/LAB-04B/lab.sh C1
```

**Terminal 3 — Client C2:**

```bash
sudo bash labs/LAB-04B/lab.sh C2
```

To exit a client, press **Ctrl+A** in its terminal, release both keys, then press **x**.
