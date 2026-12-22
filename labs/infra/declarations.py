"""lab.yaml 的结构契约。属性沿用声明中的拼写，避免维护两套字段名。"""
from dataclasses import dataclass
from typing import Annotated, Literal

Name = Annotated[str, r"[A-Za-z0-9_-]+"]
Token = Annotated[str, r"[A-Za-z0-9_.-]+"]
DeviceName = Annotated[str, r"[a-zA-Z][a-zA-Z0-9_-]{0,14}"]
MachineName = Annotated[str, r"C[1-9][0-9]*"]
DiskName = Annotated[str, r"[a-z0-9_-]+"]
RelativePath = Annotated[str, r"[a-zA-Z0-9_-][a-zA-Z0-9_.-]*(/[a-zA-Z0-9_-][a-zA-Z0-9_.-]*)*"]
Size = Annotated[int, range(1, 2**31)]
BootMode = Literal["uri", "http", "pxe", "ipxe"]


@dataclass(frozen=True)
class Firmware:
    code: RelativePath
    template: RelativePath
    setup: Literal["ui-app", "paused-monitor", "paused-serial"]


@dataclass(frozen=True)
class Platform:
    machine: Literal["q35"]
    accelerator: Literal["kvm"]
    cpu: Token
    video: Literal["VGA"]
    display: Literal["none", "gtk", "sdl"]
    serial: Literal["mon:stdio"]
    firmware: Firmware


@dataclass(frozen=True)
class Dhcp:
    enabled: bool
    pool: list[str]
    lease: Annotated[str, r"[1-9][0-9]*[mhs]"]


@dataclass(frozen=True)
class BootRules:
    ipxe: RelativePath
    uefiX64Pxe: RelativePath


@dataclass(frozen=True)
class CapabilityDhcp(Dhcp):
    bootRules: BootRules


@dataclass(frozen=True)
class PerMachineDhcp(Dhcp):
    bootFiles: dict[MachineName, dict[Literal["http", "pxe"], RelativePath]]


@dataclass(frozen=True)
class Network:
    bridge: DeviceName
    address: str
    httpPort: Annotated[int, range(1, 65536)]
    dhcp: CapabilityDhcp | PerMachineDhcp


@dataclass(frozen=True)
class Nic:
    model: Literal["virtio-net-pci"]
    tap: DeviceName
    mac: Annotated[str, r"([0-9a-fA-F]{2}:){5}[0-9a-fA-F]{2}"]
    pciSlot: Annotated[int, range(1, 31)]
    ipv4: Literal["dhcp"]


SmbiosText = Annotated[str, r"[A-Za-z0-9_. -]+"]


@dataclass(frozen=True)
class Smbios:
    manufacturer: SmbiosText
    product: SmbiosText
    serial: SmbiosText
    uuid: SmbiosText


@dataclass(frozen=True)
class Bios:
    image: RelativePath
    rom: RelativePath


@dataclass(frozen=True)
class Machine:
    vcpus: Size
    memoryMiB: Size
    nic: Nic
    bootOrder: list[BootMode]
    disk: DiskName | None
    httpBootUrl: str | None = None
    smbios: Smbios | None = None
    bios: Bios | None = None


@dataclass(frozen=True)
class Efi:
    efi: RelativePath


@dataclass(frozen=True)
class Grub:
    grub: RelativePath


@dataclass(frozen=True)
class File:
    file: RelativePath


Recipe = Efi | Grub | File


@dataclass(frozen=True)
class BlankDisk:
    blank: Literal[True]


@dataclass(frozen=True)
class InstalledDisk:
    role: Token
    version: Token
    status: Token


@dataclass(frozen=True)
class CloneDisk:
    copyOf: DiskName
    marker: Annotated[str, r"[a-z0-9_-]+\.flag"]


Disk = BlankDisk | InstalledDisk | CloneDisk


@dataclass(frozen=True)
class Partition:
    startMiB: Size
    endMiB: Size

    @property
    def size_mib(self) -> int:
        return self.endMiB - self.startMiB


# 文件系统、卷标及文件位置是 GRUB 策略的读取约定。
@dataclass(frozen=True)
class Esp(Partition):
    filesystem: Literal["fat16"]
    label: Literal["LABESP"]
    loader: Literal["/EFI/BOOT/BOOTX64.EFI"]
    source: RelativePath


@dataclass(frozen=True)
class SystemPartition(Partition):
    filesystem: Literal["ext4"]
    label: Literal["LABSYS"]
    stateFile: Literal["/etc/boot-lab/installation.env"]


@dataclass(frozen=True)
class Storage:
    format: Literal["raw"]
    interface: Literal["virtio"]
    snapshot: Literal[True]
    sizeMiB: Size
    partitionTable: Literal["gpt"]
    esp: Esp
    system: SystemPartition
    disks: dict[DiskName, Disk]


@dataclass(frozen=True)
class Lab:
    lab: Name
    hostUser: Annotated[str, r"[a-z_][a-z0-9_-]*"]
    platform: Platform
    network: Network
    publish: dict[RelativePath, Recipe]
    machines: dict[MachineName, Machine]
    sha256: dict[RelativePath, Annotated[str, r"[0-9a-f]{64}"]]
    storage: Storage | None = None
    registration: Literal["memory"] | None = None
