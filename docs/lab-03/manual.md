# LAB-03 · Checking device identity with an EFI script written in C

The boot server mistakenly sends a Delta device the `gamma.efi` image intended for a Gamma device. And the EFI script detect the mismatch and stop the boot process.

![C1 obtains the boot URI via DHCP, downloads gamma.efi over HTTP, and runs it. The script reads the local SMBIOS serial number, rejects DELTA-001, and accepts GAMMA-001.](../assets/diagrams/lab-03-boot-flow.svg)

## Prepare the lab

For the first run, make sure `machines.C1.smbios.serial` is set to `DELTA-001` in [lab.yaml](../../labs/LAB-03/lab.yaml).

```sh
bash labs/LAB-03/lab.sh plan --commands  # Preview the boot configuration and commands
bash labs/LAB-03/lab.sh build            # Build gamma.efi and generate the DHCP configuration
bash labs/LAB-03/lab.sh check            # Check the build artifacts against the lab configuration
```

## Run the lab

Start the server.

```sh
sudo bash labs/LAB-03/lab.sh server
```

When the server displays `READY`, start C1 in another terminal.

```sh
sudo bash labs/LAB-03/lab.sh C1
```

The application should read `DELTA-001` and display `DENY - SERIAL MISMATCH` because the authorized serial number is `GAMMA-001`.

In the client terminal, press Ctrl+A, release both keys, then press x to exit. In the server terminal, press Ctrl+C to stop the server.

### Second run: Change only the SMBIOS serial number

Change `machines.C1.smbios.serial` from `DELTA-001` to `GAMMA-001` and repeat the lab. The application should now display `ALLOW - SERIAL MATCH`. The product name is still `Delta`, but the [application](../../labs/LAB-03/src/gamma.c) checks only the serial number.

### Why use C?

A GRUB script can perform the same check using the [`smbios` command](../../labs/LAB-06/config/preboot.cfg) to read the serial number.

The [C implementation](../../labs/LAB-03/src/gamma.c) shows how an EFI application calls `EFI_SMBIOS_PROTOCOL` directly and parses the SMBIOS Type 1 record.

The C implementation requires firmware that provides this protocol. GRUB requires a readable SMBIOS table. Using C offers no inherent compatibility advantage.
