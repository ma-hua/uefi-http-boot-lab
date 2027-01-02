# LAB-06 · Exploring Declarative Deployment Management

Using a single deployment manifest to assign products to devices and specify target versions. At boot, the deployment controller compares each device's current states with the desired states to decide what to do next.

## 01 Lab architecture

![Product discovery, disk inspection, and deployment decisions](../assets/diagrams/lab-06-architecture.png)

<a id="resources"></a>
## 02 Deployment manifest and sample disks

<a id="manifest"></a>
### Desired state

The controller reads [deployment-manifest.yaml](../../labs/LAB-06/deployment-manifest.yaml) on every request. `productAssignments` maps products to device serial numbers, `desiredVersions` sets the target version for each product, and `releases` lists the image paths for INSTALL and UPDATE.

The serial numbers below are illustrative. Use the serial numbers in the repository's manifest when running the lab.

```yaml
productAssignments:
  gamma: [device-001, device-002,..]
  delta: [DELTA-001]

desiredVersions:
  gamma: "1.0.0"
  delta: "3.0.0"

releases:
  gamma:
    "1.0.0": /images/gamma-1.0.0.img
    "2.0.0": /images/gamma-2.0.0.img
  delta:
    "3.0.0": /images/delta-3.0.0.img
    "3.1.0": /images/delta-3.1.0.img
```

### Observed state

The lab uses `/etc/boot-lab/installation.env` to simulate the record that an installer or updater would leave on a device. The record identifies the product, indicates whether installation is complete, and gives the current version. The project defines the file path and fields. The file uses the GRUB environment block format.

When building each sample disk, the build script writes this record using the `grubEnv` values in [lab.yaml under storage.disks](../../labs/LAB-06/lab.yaml). At boot, the Gamma and Delta inspection scripts read the record from the system partition and check whether `/EFI/BOOT/BOOTX64.EFI` exists on the EFI System Partition (ESP).

| Disk | Installation status | Version | Default device |
|---|---|---|---|
| gamma-uninstalled | uninstalled | none | C1 |
| gamma-v1 | complete | 1.0.0 | — |
| delta-v3 | complete | 3.0.0 | C2 |

<a id="prepare"></a>
## 03 Running the lab

Follow the [Quick Start guide](../quickstart/QuickStart.md) to import OVMF. On a trusted, isolated network, run the following commands from the repository root.

### 1. Prepare iPXE for C2

C2 boots via UEFI PXE and downloads `snponly.efi` over TFTP. Install the `ipxe` package, create the lab's `optional` directory, and copy the EFI file there so the build can include it. C1 loads `preboot.efi` directly from its configured URI.

```sh
sudo apt install ipxe
mkdir -p labs/LAB-06/optional
cp /usr/lib/ipxe/snponly.efi labs/LAB-06/optional/
```

### 2. Build and verify the lab

`build` prepares the boot files, sample disks, OVMF variables, and DHCP configuration. `check` verifies that the build inputs and outputs still match the build manifest and that the DHCP configuration matches the lab definition.

```sh
bash labs/LAB-06/lab.sh build
bash labs/LAB-06/lab.sh check
```

### 3. Start the server

Once the checks pass, start the DHCP and TFTP services and the HTTP deployment controller. Leave this terminal open throughout the experiment.

```sh
sudo bash labs/LAB-06/lab.sh server
```

<a id="gamma"></a>
### Compare two devices across three Gamma boots

Use C2 as the Delta control. Keep the server running throughout the experiment and leave each device's serial number and boot entry unchanged.

| Device | Change in this run | Observed version | Target version | Expected decision |
|---|---|---|---|---|
| C2 | Delta control | 3.0.0 | 3.0.0 | LOCAL |
| C1 ① | Initial configuration | Not installed | 1.0.0 | INSTALL |
| C1 ② | Switch disks | **1.0.0** | 1.0.0 | LOCAL |
| C1 ③ | Change the target version | 1.0.0 | **2.0.0** | UPDATE |

Once the server displays `READY`, open a second terminal and run these commands one at a time. After each boot, check `Deployment Decision` in the serial console, then press Ctrl+A followed by X to exit.

```sh
sudo bash labs/LAB-06/lab.sh C2
sudo bash labs/LAB-06/lab.sh C1
```

#### C1 ② · Switch to the Gamma v1 sample disk

Boot C1 with `gamma-v1` to simulate a disk with Gamma `1.0.0` already installed. The expected decision is `LOCAL`.

```sh
sudo bash labs/LAB-06/lab.sh C1 --disk gamma-v1
```

#### C1 ③ · Change the target version

Change only `desiredVersions.gamma` in the [manifest](../../labs/LAB-06/deployment-manifest.yaml) to `"2.0.0"`. The expected decision is now `UPDATE`.

```sh
sudo bash labs/LAB-06/lab.sh C1 --disk gamma-v1
```

<a id="extra"></a>
## 04 Additional experiments

### Change the target version for Delta

Set `desiredVersions.delta` to `"3.1.0"` and boot C2. The expected decision is **UPDATE**.

```sh
sudo bash labs/LAB-06/lab.sh C2
```

### Reassign C1 to Delta

Keep C1's boot URI unchanged. Update the product assignments in the manifest, then boot C1 with the Delta sample disk.

```yaml
productAssignments:
  gamma: []
  delta: [DELTA-002, GAMMA-001]
```

```sh
sudo bash labs/LAB-06/lab.sh C1 --disk delta-v3
```

The serial console should display `Assigned Product: delta`, and the server should receive a request for `/delta/inspect-state.cfg`.

### Restore the initial configuration

Press Ctrl+C to stop the server. In the [manifest](../../labs/LAB-06/deployment-manifest.yaml), restore `productAssignments` and `desiredVersions` to their original values.

| Product | Assigned serial number | Target version |
|---|---|---|
| Gamma | `GAMMA-001` | `1.0.0` |
| Delta | `DELTA-002` | `3.0.0` |
