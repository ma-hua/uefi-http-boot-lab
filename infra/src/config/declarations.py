"""lab.yaml 的结构契约。属性沿用声明中的拼写，避免维护两套字段名。"""
from dataclasses import asdict, dataclass, replace
from typing import Annotated, Literal

Name = Annotated[str, r"[A-Za-z0-9_-]+"]
Token = Annotated[str, r"[A-Za-z0-9_.-]+"]
DeviceName = Annotated[str, r"[a-zA-Z][a-zA-Z0-9_-]{0,14}"]
# 资源名也用于命令行参数、文件名和 QEMU 参数，不能是选项、路径或逗号分隔的子参数。
ResourceName = Annotated[str, r"\w[\w.-]*"]
RelativePath = Annotated[str, r"[a-zA-Z0-9_-][a-zA-Z0-9_.-]*(/[a-zA-Z0-9_-][a-zA-Z0-9_.-]*)*"]
Size = Annotated[int, range(1, 2**31)]
BootMode = Literal["uri", "http", "pxe", "ipxe"]
ComPort = Literal[0x3F8, 0x2F8, 0x3E8, 0x2E8]


@dataclass(frozen=True)
class Ovmf:
    type: Literal["ovmf"]
    code: RelativePath
    template: RelativePath
    setup: Literal["ui-app", "paused-monitor", "paused-serial"]


@dataclass(frozen=True)
class SeaBios:
    type: Literal["seabios"]
    image: RelativePath
    bootDevices: list[Literal["network", "disk"]]
    menu: Literal["firmware-default", "enabled", "disabled"]
    serialPort: ComPort | None
    menuTimeoutMs: Annotated[int, range(1, 65536)] | None = None


MachineType = Literal["q35", "pc"]
Accelerator = Literal["kvm", "tcg"]
Video = Literal["VGA", "virtio-vga"]
Display = Literal["none", "gtk", "sdl"]
Serial = Literal["mon:stdio", "stdio", "none"]


@dataclass(frozen=True)
class Platform:
    machine: MachineType
    accelerator: Accelerator
    cpu: Token
    video: Video
    display: Display
    serial: Serial
    defaultDevices: bool
    reboot: bool


@dataclass(frozen=True)
class PlatformOverrides:
    machine: MachineType | None = None
    accelerator: Accelerator | None = None
    cpu: Token | None = None
    video: Video | None = None
    display: Display | None = None
    serial: Serial | None = None
    defaultDevices: bool | None = None
    reboot: bool | None = None


DhcpMode = Literal["http", "pxe", "ipxe"]
OptionCode = Annotated[int, range(1, 255)]
TagCondition = Annotated[str, r"!?[A-Za-z0-9_-]+"]


@dataclass(frozen=True)
class DhcpMatch:
    vendorClass: Token | None = None
    userClass: Token | None = None
    clientArch: Annotated[int, range(65536)] | None = None
    noOverride: bool = False
    forceOptions: dict[OptionCode, Token] | None = None


@dataclass(frozen=True)
class Dhcp:
    enabled: bool
    pool: list[str]
    lease: Annotated[str, r"[1-9][0-9]*[mhs]"]
    logDhcp: bool
    suppressOptions: list[OptionCode]
    matches: dict[Name, DhcpMatch]
    bootTags: dict[DhcpMode, list[TagCondition]]


@dataclass(frozen=True)
class CapabilityDhcp(Dhcp):
    bootRules: dict[DhcpMode, RelativePath]


@dataclass(frozen=True)
class PerMachineDhcp(Dhcp):
    bootFiles: dict[ResourceName, dict[DhcpMode, RelativePath]]
    macTags: dict[ResourceName, Name] | None = None

    def mac_tag(self, name: str, mac: str) -> str:
        return (self.macTags or {}).get(name, "mac-" + mac.replace(":", "").lower())


@dataclass(frozen=True)
class Network:
    bridge: DeviceName
    address: str
    httpPort: Annotated[int, range(1, 65536)]
    dhcp: CapabilityDhcp | PerMachineDhcp


@dataclass(frozen=True)
class DhcpIpv4:
    mode: Literal["dhcp"]


@dataclass(frozen=True)
class StaticIpv4:
    mode: Literal["static"]
    address: str
    gateway: str


Ipv4Config = DhcpIpv4 | StaticIpv4


@dataclass(frozen=True)
class HttpBoot:
    url: str
    ipv4: Ipv4Config


@dataclass(frozen=True)
class Nic:
    model: Literal["virtio-net-pci", "e1000"]
    tap: DeviceName
    mac: Annotated[str, r"([0-9a-fA-F]{2}:){5}[0-9a-fA-F]{2}"]
    pciSlot: Annotated[int, range(1, 31)]
    ipv4: Ipv4Config
    rom: RelativePath | None
    disableLegacy: bool | None


SmbiosText = Annotated[str, r"[A-Za-z0-9_. -]+"]


@dataclass(frozen=True)
class Smbios:
    manufacturer: SmbiosText
    product: SmbiosText
    serial: SmbiosText
    uuid: SmbiosText


@dataclass(frozen=True)
class HttpService:
    provider: Annotated[str, r"services/[A-Za-z_][A-Za-z0-9_]*\.py"]
    config: dict


@dataclass(frozen=True)
class Services:
    http: HttpService


@dataclass(frozen=True)
class Machine:
    vcpus: Size
    memoryMiB: Size
    firmware: Ovmf | SeaBios
    nic: Nic
    bootOrder: list[BootMode]
    disk: ResourceName | None
    httpBoot: HttpBoot | None = None
    smbios: Smbios | None = None
    platform: PlatformOverrides | None = None


@dataclass(frozen=True)
class Efi:
    efi: RelativePath


@dataclass(frozen=True)
class Grub:
    grub: RelativePath
    modules: list[Name] | None = None


@dataclass(frozen=True)
class File:
    file: RelativePath


@dataclass(frozen=True)
class GrubConfig:
    grubConfig: RelativePath


@dataclass(frozen=True)
class Ipxe:
    ipxe: RelativePath
    renderer: Literal["service"] | None = None


@dataclass(frozen=True)
class PrebuiltEfi:
    prebuiltEfi: RelativePath


@dataclass(frozen=True)
class BiosPxe:
    biosPxe: RelativePath


Recipe = Efi | Grub | GrubConfig | Ipxe | PrebuiltEfi | BiosPxe | File


@dataclass(frozen=True)
class BlankDisk:
    blank: Literal[True]


@dataclass(frozen=True)
class GrubDisk:
    grubEnv: dict[Annotated[str, r"[A-Za-z_][A-Za-z0-9_]*"], Token]


@dataclass(frozen=True)
class CloneDisk:
    copyOf: ResourceName
    # ESP 根目录的 UTF-8 文本文件，内容按声明原样写入。
    espFiles: dict[Annotated[str, r"[A-Za-z0-9_-]+(?:\.[A-Za-z0-9_-]+)*"], str]


Disk = BlankDisk | GrubDisk | CloneDisk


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
    label: Annotated[str, r"[A-Z0-9_-]{1,11}"]
    loader: Annotated[str, r"(/[A-Za-z0-9_-]+(?:\.[A-Za-z0-9_-]+)*)+"]
    source: RelativePath


@dataclass(frozen=True)
class SystemPartition(Partition):
    filesystem: Literal["ext4"]
    label: Annotated[str, r"[A-Za-z0-9_-]{1,16}"]
    stateFile: Annotated[str, r"(/[A-Za-z0-9_-][A-Za-z0-9_.-]*)+"]


@dataclass(frozen=True)
class Storage:
    format: Literal["raw"]
    interface: Literal["virtio"]
    snapshot: Literal[True]
    sizeMiB: Size
    partitionTable: Literal["gpt"]
    esp: Esp
    system: SystemPartition
    disks: dict[ResourceName, Disk]


@dataclass(frozen=True)
class Lab:
    lab: Name
    hostUser: Annotated[str, r"[a-z_][a-z0-9_-]*"]
    platform: Platform
    network: Network
    publish: dict[RelativePath, Recipe]
    machines: dict[ResourceName, Machine]
    storage: Storage | None = None
    services: Services | None = None

    def platform_for(self, name: str) -> Platform:
        overrides = self.machines[name].platform
        if overrides is None:
            return self.platform
        return replace(self.platform, **{k: v for k, v in asdict(overrides).items() if v is not None})
