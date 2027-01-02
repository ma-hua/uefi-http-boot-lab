# Lab YAML field reference

[defaults.yaml](../../labs/defaults.yaml) defines shared defaults. Each lab declares its settings in [lab.yaml](../../labs/LAB-01/lab.yaml). The tables list defaults from the shared configuration and field definitions. Required fields must be present after merging.

## Top-level fields

| Field | Description | Default or requirement |
|---|---|---|
| `lab` | Lab name, such as `LAB-01` | Required |
| `hostUser` | Linux account that runs the client VMs | `iven`. Cannot be `root`. |
| `platform` | QEMU platform settings for all machines in the lab | See `platform` below |
| `network` | Lab bridge, HTTP port, and DHCP settings | See `network` below |
| `machineDefaults` | Settings shared by all machines. Uses the same fields as an individual machine. | Shared defaults cover some fields |
| `machines` | Mapping from machine names such as `C1` to machine settings | Required and nonempty |
| `publish` | Mapping from published paths to resource definitions | Required |
| `services` | Lab-specific services | Optional |
| `storage` | Disk layout and sample disk definitions | Optional |

Only `hostUser`, `platform`, `network`, and `machineDefaults` are allowed in the shared configuration. Lab settings override shared defaults. Individual machine settings override `machineDefaults`. Mappings merge recursively by key. Lists are replaced in full. Changing `firmware.type` replaces the entire firmware configuration.

## `platform`

`machines.<machine>.platform` accepts the same fields. Omitted fields inherit their values from the lab's `platform` settings.

| Field | Description and accepted values | Default |
|---|---|---|
| `machine` | QEMU machine type, either `q35` or `pc` | `q35` |
| `accelerator` | Virtualization accelerator, either `kvm` or `tcg` | `kvm` |
| `cpu` | CPU model. `host` exposes host CPU features and is incompatible with `tcg`. | `host` |
| `video` | Virtual graphics adapter, either `VGA` or `virtio-vga` | `VGA` |
| `display` | Display backend. `none` disables the graphical window. Other options are `gtk` and `sdl`. | `none` |
| `serial` | Serial backend. `mon:stdio` shares the terminal with the QEMU monitor, `stdio` dedicates it to the serial port, and `none` disables the port. | `mon:stdio` |
| `defaultDevices` | Whether QEMU creates its default devices | `false` |
| `reboot` | Whether the VM restarts when the guest requests a reboot. With `false`, QEMU exits. | `false` |

## `network`

See [DHCP server design](dhcp.md) for how request tags select boot files across firmware and iPXE startup stages.

| Field | Description and accepted values | Default |
|---|---|---|
| `bridge` | Lab bridge name | `br0` |
| `address` | Server IPv4 address on the bridge, including the prefix length | `192.0.2.1/24` |
| `httpPort` | HTTP server port, 1–65535 | `80` |
| `dhcp.enabled` | Whether to run dnsmasq. Disabling it also disables TFTP and requires an empty `bootRules` list. | `true` |
| `dhcp.pool` | First and last addresses in the pool, both inclusive. The range must lie within the lab subnet and exclude the server address. | `[192.0.2.101, 192.0.2.150]` |
| `dhcp.lease` | Lease duration, expressed as a positive integer followed by `s`, `m`, or `h` | `10m` |
| `dhcp.logDhcp` | Whether to log detailed DHCP information | `true` |
| `dhcp.suppressOptions` | DHCP option codes to omit from default replies. Option 3 specifies routers and option 6 specifies DNS servers. | `[3, 6]` |
| `dhcp.noOverride` | Whether to reserve the server name and boot filename fields in DHCP packets so dnsmasq cannot reuse them for other options | `false` |
| `dhcp.matches` | Mapping from tag names to request matching criteria | Required. May be `{}`. |
| `dhcp.bootRules` | Rules that select boot targets by tag combination | Required. `[]` means the server supplies no boot filename. |

### `network.dhcp.matches.<tag>`

Each tag must specify exactly one of the first four matching fields. `forceOptions` controls the reply and is optional.

| Field | Description | Example |
|---|---|---|
| `mac` | Client MAC address | `"52:54:00:42:00:01"` |
| `vendorClass` | Vendor class identifier, DHCP option 60 | `HTTPClient` |
| `userClass` | User class, DHCP option 77 | `iPXE` |
| `clientArch` | Client system architecture type, DHCP option 93. Accepts integers from 0 to 65535. | `7` |
| `forceOptions` | Mapping from DHCP option codes to values the server always sends when the tag matches | `{60: HTTPClient}` |

### `network.dhcp.bootRules[]`

| Field | Description and constraints |
|---|---|
| `tags` | Nonempty list of conditions that must all hold. Each tag must be declared and may appear only once. `[pxe, x64, "!ipxe"]` requires both `pxe` and `x64` and excludes `ipxe`. |
| `file` | Boot filename or complete URI, passed to dnsmasq as written. Changing `httpPort` does not rewrite a URI. |
| `serverAddress` | Optional IPv4 address of the boot server, for example `192.0.2.1` for a PXE filename. |

Whenever dnsmasq runs, it serves `build/www` over TFTP, even with no boot rules. Disabling dnsmasq with `--no-dhcp` also stops TFTP.

## `machines.<machine>`

| Field | Description | Default or requirement |
|---|---|---|
| `vcpus` | Number of virtual CPUs, a positive integer | `1` |
| `memoryMiB` | Memory in MiB, a positive integer | `512` |
| `platform` | Per-machine platform settings | Inherits the lab's `platform` settings |
| `firmware` | Firmware type and settings | OVMF |
| `nic` | Virtual network adapter and its IPv4 settings | Required |
| `bootOrder` | UEFI boot entries in priority order. The list must be nonempty and contain no duplicates. | Required for OVMF. Omit for SeaBIOS. |
| `httpBoot` | Target and IPv4 settings for the fixed-URL boot entry | Required when `bootOrder` includes `http-uri`. Omit otherwise. |
| `smbios` | SMBIOS Type 1 system information | Optional |
| `disk` | Disk name from `storage.disks`. `null` means no disk is attached. | `null` |

### `bootOrder` values

| Value | UEFI boot entry | Source of the boot target |
|---|---|---|
| `http-uri` | HTTP Boot | The firmware stores `httpBoot.url` in the URI device path node. |
| `http-dhcp` | HTTP Boot | The URI node is empty. DHCP supplies the boot URI. |
| `pxe` | PXE Boot | PXE discovers the TFTP server and boot filename. |

For example, `bootOrder: [http-uri, http-dhcp, pxe]` tries the fixed URL first. Use `--boot http-dhcp` to try the DHCP-provided URI first while preserving the relative order of the other entries. The URL source is independent of how the client obtains its IPv4 address.

For SeaBIOS, set the device priority with `firmware.bootDevices` and select the network boot ROM with `nic.rom`. For example, [LAB-05 C2](../../labs/LAB-05/lab.yaml) loads iPXE from the NIC ROM. Omit `bootOrder` and `httpBoot`. The `--boot` option applies only to OVMF.

### `firmware`

| Field | Description and accepted values | Default or requirement |
|---|---|---|
| `type` | `ovmf` or `seabios` | `ovmf` |
| `code` | OVMF firmware code file | `firmware/OVMF_CODE_4M.fd` |
| `template` | OVMF variable store template. Must differ from the code file. | `firmware/OVMF_VARS_4M.fd` |
| `image` | Path to the SeaBIOS firmware image | Required for SeaBIOS |
| `bootDevices` | SeaBIOS device order. Must include `network` and may include `disk`. Duplicate entries are invalid. | Required for SeaBIOS |
| `menu` | SeaBIOS boot menu setting. Accepts `firmware-default`, `enabled`, or `disabled`. | Required for SeaBIOS |
| `menuTimeoutMs` | Boot menu timeout in milliseconds, 1–65535 | Optional. Only valid with `menu: enabled`. |
| `serialPort` | SeaBIOS serial port address. `0x3F8`, `0x2F8`, `0x3E8`, and `0x2E8` correspond to COM1–COM4, respectively. | Required for SeaBIOS. May be `null`. An explicit address requires an enabled serial port. |

### `nic`

| Field | Description and accepted values | Default or requirement |
|---|---|---|
| `model` | Virtual NIC model, either `virtio-net-pci` or `e1000` | `virtio-net-pci` |
| `tap` | Name of the TAP interface connected to the lab bridge | Required and unique within the lab. Must differ from the bridge name and `lo`. |
| `mac` | Client MAC address, written as six colon-separated pairs of hexadecimal digits | Required and unique within the lab |
| `pciSlot` | PCI slot number for the NIC, 1–30 | `5` |
| `rom` | Path to the NIC boot ROM. `null` disables the ROM. | `null`. SeaBIOS requires a path. |
| `disableLegacy` | Whether to disable the legacy virtio interface. Applies only to `virtio-net-pci`. | `null` uses the device default |
| `ipv4` | NIC IPv4 settings | Required. Only OVMF supports static settings. |

### `nic.ipv4` and `httpBoot.ipv4`

`nic.ipv4` defines the network adapter's IPv4 settings. `httpBoot.ipv4` defines the IPv4 parameters in the fixed-URL boot entry's device path. The two fields have the same structure and are declared independently. Neither inherits values from the other. `httpBoot.url` specifies the fixed URL and must be a nonempty ASCII string without NUL characters.

| Field | Description | Requirement |
|---|---|---|
| `mode` | `dhcp` obtains an address dynamically. `static` uses a fixed address. | Required |
| `address` | IPv4 address with prefix length, such as `192.0.2.12/24` | Required for `static` and invalid for `dhcp` |
| `gateway` | Gateway IPv4 address, such as `192.0.2.1` | Required for `static` and invalid for `dhcp` |

Static addresses must belong to the lab subnet and fall outside the DHCP pool. They must differ from the server address. Both fields on one machine may use the same static address. Different machines must use distinct addresses. The gateway must be another host address on the same subnet.

### `smbios`

All four fields are required when this section is present.

| Field | Description |
|---|---|
| `manufacturer` | System manufacturer |
| `product` | Product name |
| `serial` | System serial number |
| `uuid` | System UUID in a valid UUID format |

## `publish.<path>`

Each key is a destination path relative to the publication root. Each value must specify exactly one source field. Source paths are relative to the lab directory. In `one.efi: {efi: src/one.c}`, `one.efi` is the published path and `src/one.c` is the source file.

| Source field | Description | Source directory |
|---|---|---|
| `efi` | C source file compiled into an EFI application | `src/` |
| `grub` | Configuration embedded in a GRUB EFI image | `config/` |
| `grubConfig` | GRUB configuration published as a separate file | `config/` |
| `ipxe` | iPXE script | `config/` |
| `prebuiltEfi` | Prebuilt EFI file copied unchanged | `optional/` |
| `biosPxe` | BIOS PXE boot file copied unchanged | `optional/` |
| `file` | Generic file copied unchanged | `optional/` |

`modules` is an optional list of GRUB module names for `grub`. `renderer` selects an optional script renderer for `ipxe`. Its only accepted value is `service`, which requires `services.http`.

## `services.http`

| Field | Description |
|---|---|
| `provider` | Path to the HTTP extension's Python file, in the form `services/<module>.py` |
| `config` | Configuration mapping passed to the extension. The extension defines the fields. An empty mapping `{}` is valid. |

## `storage`

| Field | Description and accepted values |
|---|---|
| `format` | Disk image format. Only `raw` is supported. |
| `interface` | Disk interface. Only `virtio` is supported. |
| `snapshot` | Guest writes go to a temporary snapshot. Only `true` is supported. |
| `sizeMiB` | Total disk capacity in MiB |
| `partitionTable` | Partition table format. Only `gpt` is supported. |
| `esp` | EFI system partition (ESP) |
| `system` | System partition that stores installation state |
| `disks` | Nonempty mapping from disk names to sample disk definitions |

### `storage.esp` and `storage.system`

| Field | Description and constraints |
|---|---|
| `startMiB`, `endMiB` | Partition boundaries in MiB. The ESP must precede the system partition. The partitions must not overlap and must leave space at the end of the disk for GPT metadata. |
| `filesystem` | `fat16` for the ESP and `ext4` for the system partition. |
| `label` | File system label. The maximum length is 11 characters for the ESP and 16 for the system partition. |
| `esp.loader` | Absolute path to the EFI loader within the ESP. |
| `esp.source` | Path to the source file used to compile the EFI loader. |
| `system.stateFile` | Absolute path to the GRUB environment block within the system partition. |

### `storage.disks.<disk>`

Each sample disk uses one of the following three definitions.

| Field combination | Description and constraints |
|---|---|
| `blank: true` | Blank disk. |
| `grubEnv` | Nonempty mapping of GRUB variable names to string values stored in `system.stateFile`. |
| `copyOf`, `espFiles` | `copyOf` must directly reference a `grubEnv` disk. `espFiles` maps filenames in the ESP root directory to UTF-8 text. Filenames are case-insensitive. |
