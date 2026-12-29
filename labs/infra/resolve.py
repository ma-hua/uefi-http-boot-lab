"""纯解析阶段。只使用声明，统一决定启动、发布、磁盘引用与网络需求。"""
from dataclasses import dataclass
from ipaddress import IPv4Address, IPv4Interface
from pathlib import Path
from typing import Literal
from uuid import UUID

from declarations import (BlankDisk, BootMode, CapabilityDhcp, CloneDisk, DhcpMode, Efi, File, Grub, InstalledDisk,
                          Lab, Machine, Network, Ovmf, PerMachineDhcp, Recipe, SeaBios, Storage)
from schema import require


@dataclass(frozen=True)
class Asset:
    kind: Literal["efi", "grub", "grub-config", "file", "ipxe"]
    source: Path
    directory: str

    @property
    def declaration_kind(self) -> str:
        return "file" if self.kind in ("grub-config", "ipxe") else self.kind

    @property
    def bootable(self) -> bool:
        return self.kind in ("efi", "grub")

    @property
    def requires_grub(self) -> bool:
        return self.kind in ("grub", "grub-config")


def asset(name: str, recipe: Recipe) -> Asset:
    # 仅在此处区分 file 声明下的二进制、iPXE 脚本与 GRUB 配置。
    match recipe:
        case Efi(path):
            result = Asset("efi", Path(path), "src")
            require(result.source.suffix == ".c", f"{path} 应为 C 源码")
        case Grub(path):
            result = Asset("grub", Path(path), "config")
        case File(path) if path.startswith("optional/"):
            result = Asset("file", Path(path), "optional")
        case File(path) if name.endswith(".ipxe"):
            result = Asset("ipxe", Path(path), "config")
            require(result.source.suffix == ".ipxe", f"{path} 应为 iPXE 脚本")
        case File(path):
            result = Asset("grub-config", Path(path), "config")
        case _:
            raise ValueError(f"未支持的发布资源 {recipe}")
    require(result.source.parts[0] == result.directory, f"{path} 应在 {result.directory} 目录")
    if result.requires_grub:
        require(result.source.suffix == ".cfg", f"{path} 应为 GRUB 配置")
    return result


@dataclass(frozen=True)
class DiskImage:
    parent: str
    base: BlankDisk | InstalledDisk
    marker: str | None = None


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
            require(isinstance(base, InstalledDisk), f"storage.disks.{name} 必须复制安装状态盘")
            images[name] = DiskImage(disk.copyOf, base, disk.marker)
        else:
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
    endpoint: str
    modes: list[DhcpMode]

    @property
    def requires_tftp(self) -> bool:
        return "pxe" in self.modes

    def url(self, mode: BootMode, filename: str) -> str:
        if mode == "pxe":
            return f"tftp://{self.interface.ip}/{filename}"
        return f"http://{self.endpoint}/{filename}"

    @property
    def ipxe_url(self) -> str | None:
        dhcp = self.spec.dhcp
        if isinstance(dhcp, CapabilityDhcp) and "ipxe" in dhcp.bootRules:
            return self.url("ipxe", dhcp.bootRules["ipxe"])
        return None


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
        fields = (match.vendorClass, match.userClass, match.clientArch)
        require(sum(value is not None for value in fields) == 1, f"DHCP 标签 {tag} 必须指定一个匹配条件")
    for mode, tags in dhcp.bootTags.items():
        names = {tag.removeprefix("!") for tag in tags}
        require(tags and len(names) == len(tags) and names <= dhcp.matches.keys(),
                f"bootTags.{mode} 需要已声明且不重复的标签")
    modes: list[DhcpMode]
    if isinstance(dhcp, CapabilityDhcp):
        require(dhcp.enabled and dhcp.bootRules, "bootRules 不能为空且要求启用 DHCP")
        modes = list(dhcp.bootRules)
    else:
        require(dhcp.enabled or not dhcp.bootFiles, "关闭 DHCP 后不能指定启动文件")
        require((dhcp.macTags or {}).keys() <= dhcp.bootFiles.keys(), "macTags 指向未知启动规则")
        mac_tags = {dhcp.mac_tag(name) for name in dhcp.bootFiles}
        require(len(mac_tags) == len(dhcp.bootFiles) and mac_tags.isdisjoint(dhcp.matches),
                "DHCP MAC 标签不能重复或与匹配标签冲突")
        modes = list(dict.fromkeys(mode for files in dhcp.bootFiles.values() for mode in files))
    require(set(modes) <= dhcp.bootTags.keys(), "DHCP 启动文件缺少 bootTags")
    return NetworkPlan(net, iface, endpoint, modes)


def check_policy(lab: Lab, assets: dict[str, Asset]):
    dhcp = lab.network.dhcp
    if isinstance(dhcp, PerMachineDhcp):
        require(dhcp.bootFiles.keys() <= lab.machines.keys(), "DHCP 指向未知机器")
        return
    policy = dhcp.bootRules
    scripts = []
    for mode, filename in policy.items():
        if mode == "ipxe":
            scripts.append(filename)
        else:
            loader = assets.get(filename)
            require(loader and (loader.bootable or (loader.kind == "file" and filename.endswith(".efi"))),
                    f"缺少 UEFI 加载器 {filename}")
    for name in scripts:
        require(name in assets and assets[name].kind == "ipxe", f"缺少 iPXE 脚本 {name}")


@dataclass(frozen=True)
class BootEntry:
    number: int | None
    url: str
    filename: str


@dataclass(frozen=True)
class ResolvedLab:
    spec: Lab
    network: NetworkPlan
    assets: dict[str, Asset]
    disks: dict[str, DiskImage]
    entries: dict[str, dict[BootMode, BootEntry]]

    def selection(self, name: str, first: BootMode | None, disk: str | None) -> tuple[list[BootMode], str | None]:
        machine = self.spec.machines[name]
        disk = disk if disk is not None else machine.disk
        require(disk is None or disk in self.disks, f"{name} 未声明磁盘 {disk}")
        return boot_order(machine, first or machine.bootOrder[0]), disk


def boot_entries(name: str, machine: Machine, net: NetworkPlan, assets: dict[str, Asset]) -> dict[BootMode, BootEntry]:
    order = machine.bootOrder
    require(order and len(order) == len(set(order)), name + " 启动顺序错误")
    bios = isinstance(machine.firmware, SeaBios)
    require(order == ["ipxe"] if bios else "ipxe" not in order, name + " 启动项与固件不匹配")
    require(("uri" in order) == (machine.httpBootUrl is not None), name + " 固件 URL 与启动项不对应")
    dhcp = net.spec.dhcp
    expected = set(order) - {"uri"}
    if isinstance(dhcp, CapabilityDhcp):
        files = dhcp.bootRules
        require(expected <= files.keys(), name + " 缺少对应的 DHCP bootRules")
    else:
        files = dhcp.bootFiles.get(name, {})
        require((name in dhcp.bootFiles) == bool(expected) and set(files) == expected,
                name + " DHCP 文件与启动项不对应")

    entries = {}
    for mode, number in boot_ids(machine).items():
        if mode == "uri":
            url = machine.httpBootUrl or ""
            prefix = net.url(mode, "")
            require(url.startswith(prefix), f"{name} 固件 URL 未指向本实验服务器 {url}")
            filename = url.removeprefix(prefix)
        else:
            filename = files[mode]
            url = net.url(mode, filename)
        # 按能力分派的资源已经在 check_policy 中统一验证。
        if mode == "uri" or isinstance(dhcp, PerMachineDhcp):
            require(filename in assets and assets[filename].bootable,
                    f"{name} {mode} 的启动地址没有对应的 EFI 资源 {url}")
        entries[mode] = BootEntry(None if bios else number, url, filename)
    return entries


def resolve(lab: Lab) -> ResolvedLab:
    require(lab.hostUser != "root", "客户机应由普通用户运行")
    require(lab.publish and lab.machines, "publish 和 machines 不能为空")
    assets = {name: asset(name, recipe) for name, recipe in lab.publish.items()}
    disks = disk_images(lab.storage)
    network = resolve_network(lab.network)
    check_policy(lab, assets)
    entries = {}
    taps, macs, addresses = {lab.network.bridge, "lo"}, set(), set()
    for name, machine in lab.machines.items():
        nic = machine.nic
        platform = lab.platform_for(name)
        require(platform.accelerator != "tcg" or platform.cpu != "host", name + " TCG 不能使用 host CPU")
        require(nic.disableLegacy is None or nic.model == "virtio-net-pci",
                name + " disableLegacy 仅适用于 virtio 网卡")
        fw = machine.firmware
        require((nic.ipv4 == "static") == (nic.staticIpv4 is not None),
                name + " staticIpv4 与 ipv4 模式不匹配")
        if nic.staticIpv4:
            require(isinstance(fw, Ovmf) and machine.bootOrder == ["uri"],
                    name + " 静态 IPv4 仅支持 OVMF 固定 URI 启动")
            interface = IPv4Interface(nic.staticIpv4.address)
            gateway = IPv4Address(nic.staticIpv4.gateway)
            subnet = network.interface.network
            start, end = map(IPv4Address, network.spec.dhcp.pool)
            require(interface.network == subnet and subnet.network_address < interface.ip < subnet.broadcast_address,
                    name + " 静态地址必须是实验子网内的主机地址")
            require(subnet.network_address < gateway < subnet.broadcast_address and gateway != interface.ip,
                    name + " 静态网关必须是实验子网内的其他主机地址")
            require(interface.ip != network.interface.ip and not start <= interface.ip <= end
                    and interface.ip not in addresses, name + " 静态地址与服务器、DHCP 地址池或其他客户机冲突")
            addresses.add(interface.ip)
        if isinstance(fw, Ovmf):
            require(fw.code != fw.template, name + " 固件代码与变量模板不可相同")
        else:
            require("network" in fw.bootDevices and len(set(fw.bootDevices)) == len(fw.bootDevices),
                    name + " bootDevices 需包含 network 且不可重复")
            require(fw.menuTimeoutMs is None or fw.menu == "enabled", name + " menuTimeoutMs 需要启用菜单")
            require(fw.serialPort is None or platform.serial != "none", name + " serialPort 需要串口")
            require(nic.rom, name + " iPXE 网络启动需要网卡 ROM")
        require(nic.tap not in taps and nic.mac.lower() not in macs, name + " 网卡名或 MAC 重复")
        taps.add(nic.tap)
        macs.add(nic.mac.lower())
        require(machine.disk is None or machine.disk in disks, name + " 未声明磁盘")
        if machine.smbios:
            UUID(machine.smbios.uuid)
        entries[name] = boot_entries(name, machine, network, assets)
    return ResolvedLab(lab, network, assets, disks, entries)
