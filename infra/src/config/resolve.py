"""纯解析阶段。只使用声明，统一决定启动、发布、磁盘引用与网络需求。"""
from dataclasses import dataclass
from ipaddress import IPv4Address, IPv4Interface
from pathlib import Path
from typing import Literal
from uuid import UUID

from config.declarations import (BiosPxe, BlankDisk, BootMode, CloneDisk, Efi, File, Grub, GrubConfig,
                          GrubDisk, Ipxe, Lab, Machine, Network, Ovmf, Platform, PrebuiltEfi,
                          Recipe, SeaBios, StaticIpv4, Storage)
from config.schema import require


@dataclass(frozen=True)
class Asset:
    kind: Literal["efi", "grub", "grubConfig", "file", "prebuiltEfi", "biosPxe", "ipxe"]
    source: Path
    directory: str
    renderer: Literal["service"] | None = None
    modules: tuple[str, ...] = ()

    @property
    def requires_grub(self) -> bool:
        return self.kind in ("grub", "grubConfig")

    @property
    def copy_verbatim(self) -> bool:
        return self.kind in ("file", "prebuiltEfi", "biosPxe")


def asset(recipe: Recipe) -> Asset:
    # 目标名称只决定发布位置，处理方式由配方指定。
    match recipe:
        case Efi(path):
            result = Asset("efi", Path(path), "src")
        case Grub(path, modules):
            result = Asset("grub", Path(path), "config", modules=tuple(modules or ()))
        case GrubConfig(path):
            result = Asset("grubConfig", Path(path), "config")
        case Ipxe(path, renderer):
            result = Asset("ipxe", Path(path), "config", renderer)
        case PrebuiltEfi(path):
            result = Asset("prebuiltEfi", Path(path), "optional")
        case BiosPxe(path):
            result = Asset("biosPxe", Path(path), "optional")
        case File(path):
            result = Asset("file", Path(path), "optional")
        case _:
            raise ValueError(f"未支持的发布资源 {recipe}")
    require(result.source.parts[0] == result.directory, f"{path} 应在 {result.directory} 目录")
    return result


@dataclass(frozen=True)
class DiskImage:
    parent: str
    base: BlankDisk | GrubDisk
    esp_files: dict[str, str] | None = None


def disk_images(storage: Storage | None) -> dict[str, DiskImage]:
    if storage is None:
        return {}
    esp, system = storage.esp, storage.system
    require(esp.startMiB < esp.endMiB <= system.startMiB < system.endMiB < storage.sizeMiB,
            "分区越界或重叠，GPT 末尾需保留空间")
    require(storage.disks, "storage.disks 不能为空")
    images = {}
    for name, disk in storage.disks.items():
        if isinstance(disk, CloneDisk):
            base = storage.disks.get(disk.copyOf)
            require(isinstance(base, GrubDisk), f"storage.disks.{name} 必须直接复制 GRUB 环境盘")
            # FAT 文件名不区分大小写，加载器占用的根目录项不能被覆盖。
            names = {key.upper() for key in disk.espFiles}
            require(Path(esp.loader).parts[1].upper() not in names and len(names) == len(disk.espFiles),
                    f"storage.disks.{name}.espFiles 文件名冲突")
            images[name] = DiskImage(disk.copyOf, base, disk.espFiles)
        else:
            if isinstance(disk, GrubDisk):
                require(disk.grubEnv, f"storage.disks.{name}.grubEnv 不能为空")
            images[name] = DiskImage(name, disk)
    return images


def boot_ids(machine: Machine) -> dict[BootMode, int]:
    # 切换首选项只能改变 BootOrder，不能改变已有的 Boot#### 编号。
    return {mode: 0x100 + i for i, mode in enumerate(machine.bootOrder)}


def boot_order(machine: Machine, first: BootMode) -> list[BootMode]:
    require(first in machine.bootOrder, f"未声明首选启动项 {first}")
    return [first] + [mode for mode in machine.bootOrder if mode != first]


@dataclass(frozen=True)
class NetworkPlan:
    spec: Network
    interface: IPv4Interface
    pool: tuple[IPv4Address, IPv4Address]
    endpoint: str

    def dnsmasq_enabled(self, no_dhcp: bool) -> bool:
        # TFTP 与 DHCP 由同一个进程提供。
        return self.spec.dhcp.enabled and not no_dhcp



def resolve_network(net: Network) -> NetworkPlan:
    iface = IPv4Interface(net.address)
    endpoint = str(iface.ip) if net.httpPort == 80 else f"{iface.ip}:{net.httpPort}"
    dhcp = net.dhcp
    require(len(dhcp.pool) == 2, "地址池需要首尾两个地址")
    start, end = map(IPv4Address, dhcp.pool)
    subnet = iface.network
    require(subnet.network_address < start <= end < subnet.broadcast_address
            and subnet.network_address < iface.ip < subnet.broadcast_address
            and not start <= iface.ip <= end, "地址池越界或包含服务器地址")
    for tag, match in dhcp.matches.items():
        fields = (match.mac, match.vendorClass, match.userClass, match.clientArch)
        require(sum(value is not None for value in fields) == 1, f"DHCP 标签 {tag} 必须指定一个匹配条件")
    require(dhcp.enabled or not dhcp.bootRules, "关闭 DHCP 后不能指定启动文件")
    for index, rule in enumerate(dhcp.bootRules):
        if rule.serverAddress is not None:
            IPv4Address(rule.serverAddress)
        names = {tag.removeprefix("!") for tag in rule.tags}
        require(names and len(names) == len(rule.tags) and names <= dhcp.matches.keys(),
                f"bootRules[{index}].tags 需要已声明且不重复的标签")
    return NetworkPlan(net, iface, (start, end), endpoint)


@dataclass(frozen=True)
class Selection:
    name: str
    platform: Platform
    order: list[BootMode]
    disk: str | None

    @property
    def vars_file(self) -> Path:
        return Path("vars") / f"{self.name}-{self.order[0]}.fd"


@dataclass(frozen=True)
class ResolvedLab:
    spec: Lab
    network: NetworkPlan
    assets: dict[str, Asset]
    disks: dict[str, DiskImage]

    def selection(self, name: str, first: BootMode | None = None, disk: str | None = None) -> Selection:
        require(name in self.spec.machines, f"未知机器 {name}")
        machine = self.spec.machines[name]
        disk = disk if disk is not None else machine.disk
        require(disk is None or disk in self.disks, f"machines.{name}.disk 未声明磁盘 {disk}")
        order = machine.bootOrder or []
        if first is not None:
            require(order, f"{name} SeaBIOS 不支持 --boot")
            order = boot_order(machine, first)
        return Selection(name, self.spec.platform_for(name), order, disk)


def check_boot_order(name: str, machine: Machine):
    order = machine.bootOrder
    if isinstance(machine.firmware, SeaBios):
        require(order is None, f"machines.{name}.bootOrder 仅适用于 OVMF")
        require(machine.httpBoot is None, f"machines.{name}.httpBoot 仅适用于 OVMF")
        return
    require(order and len(order) == len(set(order)), f"machines.{name}.bootOrder 必须非空且不能重复")
    require(("http-uri" in order) == (machine.httpBoot is not None),
            f"machines.{name}.httpBoot 与 http-uri 启动项不对应")
    if machine.httpBoot:
        url = machine.httpBoot.url
        require(url and url.isascii() and "\0" not in url,
                f"machines.{name}.httpBoot.url 需要非空且不含 NUL 的 ASCII 字符串")


def check_machine(name: str, machine: Machine, platform: Platform, disks: dict[str, DiskImage]):
    path = f"machines.{name}"
    nic, fw = machine.nic, machine.firmware
    require(platform.accelerator != "tcg" or platform.cpu != "host", f"{path}.platform.cpu TCG 不能使用 host CPU")
    require(nic.disableLegacy is None or nic.model == "virtio-net-pci",
            f"{path}.nic.disableLegacy 仅适用于 virtio 网卡")
    if isinstance(fw, Ovmf):
        require(fw.code != fw.template, f"{path}.firmware.template 固件代码与变量模板不可相同")
    else:
        require("network" in fw.bootDevices and len(set(fw.bootDevices)) == len(fw.bootDevices),
                f"{path}.firmware.bootDevices 需包含 network 且不可重复")
        require(fw.menuTimeoutMs is None or fw.menu == "enabled", f"{path}.firmware.menuTimeoutMs 需要启用菜单")
        require(fw.serialPort is None or platform.serial != "none", f"{path}.firmware.serialPort 需要串口")
        require(nic.rom, f"{path}.nic.rom SeaBIOS 网络启动需要网卡 ROM")
    require(machine.disk is None or machine.disk in disks, f"{path}.disk 未声明磁盘 {machine.disk}")
    if machine.smbios:
        try:
            UUID(machine.smbios.uuid)
        except ValueError as exc:
            raise ValueError(f"{path}.smbios.uuid 格式错误") from exc


def static_address(path: str, config: StaticIpv4, net: NetworkPlan) -> IPv4Address:
    try:
        interface = IPv4Interface(config.address)
    except ValueError as exc:
        raise ValueError(f"{path}.address 静态地址格式错误") from exc
    try:
        gateway = IPv4Address(config.gateway)
    except ValueError as exc:
        raise ValueError(f"{path}.gateway 网关格式错误") from exc
    subnet = net.interface.network
    ip = interface.ip
    require(interface.network == subnet and subnet.network_address < ip < subnet.broadcast_address,
            f"{path}.address 静态地址必须是实验子网内的主机地址")
    require(subnet.network_address < gateway < subnet.broadcast_address and gateway != ip,
            f"{path}.gateway 静态网关必须是实验子网内的其他主机地址")
    start, end = net.pool
    require(ip != net.interface.ip and not start <= ip <= end,
            f"{path}.address 静态地址与服务器或 DHCP 地址池冲突")
    return ip


def check_interfaces(machines: dict[str, Machine], net: NetworkPlan):
    taps, macs = {net.spec.bridge, "lo"}, set()
    addresses: dict[IPv4Address, str] = {}
    for name, machine in machines.items():
        nic = machine.nic
        path = f"machines.{name}.nic"
        require(nic.tap not in taps, f"{path}.tap 网卡名重复")
        require(nic.mac.lower() not in macs, f"{path}.mac MAC 重复")
        taps.add(nic.tap)
        macs.add(nic.mac.lower())
        require(nic.ipv4.mode != "static" or isinstance(machine.firmware, Ovmf),
                f"{path}.ipv4 需要 OVMF 固件")
        # 同一台机器的网卡和启动项可以使用相同地址，跨机器则必须唯一。
        local = {}
        for field, config in ((f"{path}.ipv4", nic.ipv4),
                              (f"machines.{name}.httpBoot.ipv4", machine.httpBoot.ipv4 if machine.httpBoot else None)):
            if isinstance(config, StaticIpv4):
                ip = static_address(field, config, net)
                if ip in addresses:
                    raise ValueError(f"{field}.address 与 {addresses[ip]}.address 静态地址冲突 {ip}")
                local[ip] = field
        addresses.update(local)


def resolve(lab: Lab) -> ResolvedLab:
    require(lab.hostUser != "root", "客户机应由普通用户运行")
    require(lab.machines, "machines 不能为空")
    assets = {name: asset(recipe) for name, recipe in lab.publish.items()}
    for name, item in assets.items():
        require(not item.renderer or lab.services, f"{name} 的 renderer 需要声明 services.http")
    disks = disk_images(lab.storage)
    network = resolve_network(lab.network)
    check_interfaces(lab.machines, network)
    for name, machine in lab.machines.items():
        check_machine(name, machine, lab.platform_for(name), disks)
        check_boot_order(name, machine)
    return ResolvedLab(lab, network, assets, disks)
