# LAB-01 · UEFI HTTP Boot with and without DHCP

This lab investigates whether UEFI HTTP Boot requires DHCP when the boot URI is preconfigured. Three clients with different IPv4 configurations are tested with and without a DHCP server.

![LAB-01 topology showing the boot server, UEFI network adapter settings, IPv4 settings for each boot option, and boot URIs for C1, C2, and C3](../assets/diagrams/lab-01-architecture.png)

<a id="paths"></a>
## 01 URI-based HTTP Boot on the three clients

Each client has a complete boot URI pointing to `192.0.2.1`. The DHCP server assigns IP addresses only. It supplies no boot filename.

| Client | Adapter IPv4 mode | Adapter IPv4 address | Boot option IPv4 mode | Boot option IPv4 address | Boot URI |
|---|---|---|---|---|---|
| C1 | DHCP | — | DHCP | — | [`/one.efi`](../../labs/LAB-01/src/one.c) |
| C2 | Static | `192.0.2.12/24` | DHCP | — | [`/two.efi`](../../labs/LAB-01/src/two.c) |
| C3 | Static | `192.0.2.13/24` | Static | `192.0.2.23/24` | [`/three.efi`](../../labs/LAB-01/config/three.cfg) |

## 02 Boot with DHCP enabled and disabled

On Ubuntu, run the following commands from the repository root.

```sh
bash labs/LAB-01/lab.sh plan
bash labs/LAB-01/lab.sh build
bash labs/LAB-01/lab.sh check
sudo bash labs/LAB-01/lab.sh server
```

Once the server displays `READY`, open a second terminal and start the clients one at a time. Press Ctrl+A, then X to exit each client.

```sh
sudo bash labs/LAB-01/lab.sh C1
sudo bash labs/LAB-01/lab.sh C2
sudo bash labs/LAB-01/lab.sh C3
```

In the first terminal, restart the server with DHCP disabled.

```sh
sudo bash labs/LAB-01/lab.sh server --no-dhcp
```

Start the clients again in the same order and observe what happens as each one boots.

```sh
sudo bash labs/LAB-01/lab.sh C1
sudo bash labs/LAB-01/lab.sh C2
sudo bash labs/LAB-01/lab.sh C3
```

<a id="address"></a>
## 03 Results

- **With DHCP enabled**, C1, C2, and C3 should download and run `/one.efi`, `/two.efi`, and `/three.efi`, respectively.
- **With DHCP disabled**, all three clients should time out waiting for a DHCP response. None should send an HTTP request.

### Observed results

The following results come from isolated boot tests using QEMU/KVM and OVMF `2024.02-2ubuntu0.10`.

| Client | DHCP server enabled | DHCP server disabled |
|---|---|---|
| C1 | Downloaded `/one.efi` and ran the EFI application | No reply to DHCPDISCOVER. The client timed out without sending an HTTP request. |
| C2 | Downloaded `/two.efi` and ran the EFI application | No reply to DHCPDISCOVER. The client timed out without sending an HTTP request. |
| C3 | Downloaded `/three.efi` and started GRUB | No reply to DHCPDISCOVER. The client timed out without sending an HTTP request. |

## 04 Firmware implementation

In the OVMF build used in this lab (EDK II 2024.02), the HTTP Boot driver always starts DHCP in [HttpBootDiscoverBootInfo](https://github.com/tianocore/edk2/blob/edk2-stable202402/NetworkPkg/HttpBootDxe/HttpBootClient.c#L539) and obtains [StationIp](https://github.com/tianocore/edk2/blob/edk2-stable202402/NetworkPkg/HttpBootDxe/HttpBootDhcp4.c#L859) from the DHCP lease.

The open EDK II proposal [Static IP Based HTTP Boot Support - PullRequest](https://github.com/tianocore/edk2/issues/9965) would allow the driver to read the static IPv4 settings from the boot option’s [IPv4 device path node](https://uefi.org/specs/UEFI/2.10/10_Protocols_Device_Path_Protocol.html) and skip DHCP.

The [Dell PowerEdge M640 manual](https://www.dell.com/support/manuals/zh-cn/poweredge-m640p/pem640p_bios_pub/%E7%BD%91%E7%BB%9C%E8%AE%BE%E7%BD%AE%E5%B1%8F%E5%B9%95%E8%AF%A6%E7%BB%86%E4%BF%A1%E6%81%AF?guid=guid-9c51da51-981c-4a94-a060-bc107a2615a7&lang=zh-cn) lists the HTTP boot device settings. The [Broadcom ESX deployment guide](https://techdocs.broadcom.com/us/en/vmware-cis/vsphere/vsphere/9-1/esx-installation-and-setup/installing-esxi/installing-esxi-using-vsphere-auto-deploy/using-zero-touch-provisioning/image-esx-hosts-by-network-with-a-uefi-http-boot-url-configured-directly-in-the-uefi-firmware.html) explains how to disable DHCP and boot using a static IP address and a preconfigured boot URI.

**UEFI HTTP Boot can work without DHCP. The driver version used in this lab requires DHCP.**

## Optional exercise · Set a static IPv4 address for C1 in UEFI setup

In the previous steps, the scripts wrote the static addresses for C2 and C3 to firmware variables. In this exercise, use C1, which defaults to DHCP. Open the OVMF setup menu in your terminal, find the network adapter, change its IPv4 settings, and reopen the configuration screen to verify the changes. **The exercise is complete once you confirm that the static settings were saved.**

#### 1. Open C1’s firmware setup menu

Continue using the server session with DHCP disabled. If you stopped the server, run `sudo bash labs/LAB-01/lab.sh server --no-dhcp` in one terminal and wait for `READY`.

Run the following command in another terminal. The `--setup` option creates `C1-uri-manual.fd` for the current session from C1’s OVMF variable store template and boots C1 directly into setup. Any changes you save in setup go into this copy.

```sh
sudo bash labs/LAB-01/lab.sh C1 --setup
```

#### 2. Find the network adapter and change its settings

Use the arrow keys to move, Enter to open a menu, and the spacebar to toggle a checkbox. Follow this menu path.

**Device Manager → Network Device List → MAC:52:54:00:42:00:01 → IPv4 Network Configuration**

Select **Configured**, then clear **Enable DHCP**. Enter the following values.

| Field | Value |
|---|---|
| Local IP Address | `192.0.2.11` |
| Local NetMask | `255.255.255.0` |
| Local Gateway | `192.0.2.1` |
| Local DNS Servers | Leave blank |

#### 3. Save and verify the settings

Select **Save Changes and Exit**. From the previous menu, reopen **IPv4 Network Configuration**. Verify that **Configured** is still checked, **Enable DHCP** is still unchecked, and the address, netmask, and gateway match the table above. Press Ctrl+A, then X to exit the client.

#### Boot C1 with the saved settings

Keep the server running. Each time the server starts, it creates a new session directory. The `--resume` option reads `C1-uri-manual.fd` only from the current session directory. To reuse the settings you just saved, run the following command. Running `--setup` again would recreate the copy from the template.

```sh
sudo bash labs/LAB-01/lab.sh C1 --resume
```

With this version of OVMF, HTTP Boot still times out when DHCP is disabled.
