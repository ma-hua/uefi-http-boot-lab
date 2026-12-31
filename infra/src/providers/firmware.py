"""OVMF 启动项、一次性 Setup 与网卡变量检查入口。"""
from ipaddress import IPv4Address, IPv4Interface
from pathlib import Path
import struct
from uuid import UUID

if __name__ == "__main__":
    import sys
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from config.declarations import BootMode, Machine
from config.resolve import boot_ids, boot_order
from config.schema import require
from providers import ip4config, varstore
from providers.varstore import Variable


def serial_file(name: str) -> Path:
    return Path("vars") / f"{name}-sercon.bin"


def node(kind, subtype, payload=b""):
    return struct.pack("<BBH", kind, subtype, len(payload) + 4) + payload


def load_option(label, path):
    path += node(127, 255)  # End Entire
    return struct.pack("<IH", 1, len(path)) + (label + "\0").encode("utf-16le") + path


def network_option(lab, machine, mode):
    nic = machine.nic
    path = node(2, 1, struct.pack("<II", 0x0A0341D0, 0))
    path += node(1, 1, bytes([0, nic.pciSlot]))
    mac = bytes.fromhex(nic.mac.replace(":", ""))
    path += node(3, 11, mac.ljust(32, b"\0") + b"\x01")
    # 网卡静态策略不自动改变启动项。远端地址和端口仍由 URI 指定。
    ipv4 = bytes(23)
    if mode == "uri" and machine.httpBootIpv4 == "static":
        config = nic.staticIpv4
        interface = IPv4Interface(config.address)
        ipv4 = struct.pack("<4s10xB4s4s", interface.ip.packed, 1,
                           IPv4Address(config.gateway).packed, interface.netmask.packed)
    path += node(3, 12, ipv4)
    # 固定 URL 写入 URI 节点。DHCP HTTP 用空 URI 节点，PXE 无 URI 节点。
    if mode != "pxe":
        uri = machine.httpBootUrl.encode("ascii") + b"\0" if mode == "uri" else b""
        path += node(3, 24, uri)
    return load_option(lab + " " + mode.upper(), path)


def records(lab: str, machine: Machine, first: BootMode) -> list[Variable]:
    ids = boot_ids(machine)
    variables = [Variable(f"Boot{idx:04X}", network_option(lab, machine, mode))
                 for mode, idx in ids.items()]
    order = b"".join(struct.pack("<H", ids[m]) for m in boot_order(machine, first))
    variables.append(Variable("BootOrder", order))
    if machine.nic.staticIpv4:
        data = ip4config.encode_static(machine.nic.staticIpv4)
        variables.append(Variable(mac_name(machine.nic.mac), data, ip4config.GUID, ip4config.ATTR))
    return variables


def mac_name(mac):
    return mac.replace(":", "").upper()


def setup(template, image):
    # 一次性进入 OVMF UiApp，常规 BootOrder 保留。
    volume = UUID("7cb8bdc9-f8eb-4f34-aaea-3ee4af6516a1")
    application = UUID("462caa21-7614-4503-836e-8ab6f4662331")
    path = node(4, 7, volume.bytes_le) + node(4, 6, application.bytes_le)
    varstore.write(template, image, [Variable("Boot0200", load_option("UiApp", path)),
                                      Variable("BootNext", struct.pack("<H", 0x200))])


def inspect_ipv4(image, mac):
    var = varstore.read_variables(image).get((mac_name(mac), ip4config.GUID))
    require(var is not None, f"{image} 没有网卡 {mac} 的 IPv4 配置变量")
    require(var.attr == ip4config.ATTR, f"{image} 网卡 {mac} 的 IPv4 配置变量属性不符")
    config = ip4config.decode(var.data)
    print("IPv4 策略:", "静态" if config.policy == ip4config.STATIC else "DHCP")
    for address, mask in config.addresses:
        print("地址:", address, "掩码:", mask)
    for gateway in config.gateways:
        print("网关:", gateway)
    if not config.addresses:
        print("地址: 未设置")
    if not config.gateways:
        print("网关: 未设置")


if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser(description="只读检查 OVMF 网卡 IPv4 变量")
    parser.add_argument("image", help="已停止的虚拟机固件变量文件")
    parser.add_argument("mac", help="网卡 MAC 地址")
    args = parser.parse_args()
    try:
        inspect_ipv4(args.image, args.mac)
    except (ValueError, OSError) as exc:
        sys.exit(f"IPv4 检查失败 · {exc}")
