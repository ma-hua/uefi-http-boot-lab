# UEFI HTTP Boot Lab

This project provides a reproducible UEFI HTTP Boot environment for exploring how to boot devices from different product lines over the network and make deployment decisions based on device state and policy before the operating system starts.

## Getting started

- [Quick Start](docs/quickstart/QuickStart.md) — Set up your environment on Windows with WSL2, then build and run a lab.
- [DHCP server design](docs/common/dhcp.md) — Trace a boot request from YAML rules to dnsmasq replies and file downloads.
- [Lab YAML field reference](docs/common/configuration.md) — Field meanings, accepted values, defaults, and constraints in `defaults.yaml` and `lab.yaml`.

## Lab manuals

| Lab manual | What the lab covers | Declaration |
|---|---|---|
| [LAB-01 · URI-based boot and DHCP](docs/lab-01/manual.md) | How does URI-based boot work? Is DHCP still required when the client uses a static IP address? | [lab.yaml](labs/LAB-01/lab.yaml) |
| [LAB-02 · BootOrder and fallback](docs/lab-02/manual.md) | How does UEFI follow BootOrder, and how does it fall back when an EFI application returns an error? | [lab.yaml](labs/LAB-02/lab.yaml) |
| [LAB-03 · EFI identity checks](docs/lab-03/manual.md) | Can an EFI application read a simulated SMBIOS serial number and detect a mismatch with the expected value? | [lab.yaml](labs/LAB-03/lab.yaml) |
| [LAB-04 · Local decisions in GRUB](docs/lab-04/manual.md) | Can GRUB inspect disk state before starting the kernel? How do installation status and the target version affect the decision? | [lab.yaml](labs/LAB-04/lab.yaml) |
| [LAB-04B · Product-specific bootloaders and local decisions](docs/lab-04b/manual.md) | Each product uses its own EFI bootloader. GRUB checks disk state and makes deployment decisions locally using the embedded product policy. | [lab.yaml](labs/LAB-04B/lab.yaml) |
| [LAB-05 · Network boot across firmware types and device registration](docs/lab-05/manual.md) | Test three network boot paths: UEFI Fixed URI, BIOS iPXE, and UEFI PXE. Use a simulated device registry to register a device, reassign its role while online, and observe how the change affects which script the iPXE client loads on its next boot. | [lab.yaml](labs/LAB-05/lab.yaml) |
| [LAB-06 · Shared bootloader and server-side decisions](docs/lab-06/manual.md) | All products share a minimal EFI bootloader. It loads a product-specific probe script based on the server’s product assignment. The server-side deployment controller uses the probe results and deployment manifest to make deployment decisions. | [lab.yaml](labs/LAB-06/lab.yaml) |

## Project structure

The project uses a declarative design to separate lab logic from the runtime framework. Each lab describes its devices, network, and boot resources in YAML. The shared framework reads the configuration, builds the resources, and runs the lab.

- [docs/](docs/) — Setup guide, lab manuals, and architecture diagrams.
- [labs/](labs/) — Configuration, source code, and launch scripts for each lab.
- [infra/](infra/) — Runtime framework, build tools, and automated tests shared by all labs.

Shared configuration under `labs/` and common files and subdirectories in each lab:

| File or directory | Purpose |
|---|---|
| [labs/defaults.yaml](labs/defaults.yaml) | Shared defaults for the host user (`hostUser`), virtualization platform, network, and virtual machines |
| `lab.yaml` | Declares the lab topology, device settings, and boot resources, overriding shared defaults as needed |
| `lab.sh` | Common entry point for previewing, building, checking, and running a lab |
| `config/` | Boot configuration and policies |
| `src/` | Source code for lab programs |
| `services/` | Lab-specific server implementations |
| `firmware/` (ignored by Git) | Locally imported firmware |
| `optional/` (ignored by Git) | Additional resources that some labs require you to prepare |
| `build/` (ignored by Git) | Generated build artifacts |
| `evidence/` (ignored by Git) | Runtime logs, terminal output, and network captures |

## References

[MIT License](LICENSE)
