"""OVMF 编码适配层。virt-fw-vars 的十六进制传输文件仅存在于系统临时目录。"""
import json
from ipaddress import IPv4Address, IPv4Interface
from pathlib import Path
import struct
import subprocess
from tempfile import TemporaryDirectory
from uuid import UUID

from declarations import Machine
from resolve import boot_ids, boot_order as ordered_modes
from schema import bind, require

GLOBAL = "8be4df61-93ca-11d2-aa0d-00e098032b8c"
IP4_CONFIG = "5b446ed1-e30b-4faa-871a-3654eca36080"


def serial_file(name: str) -> Path:
    return Path("vars") / f"{name}-sercon.bin"


def node(kind, subtype, payload=b""):
    return struct.pack("<BBH", kind, subtype, len(payload) + 4) + payload


def load_option(label, path):
    path += node(127, 255)  # End Entire
    return struct.pack("<IH", 1, len(path)) + (label + "\0").encode("utf-16le") + path


def network_option(lab, machine, mode):
    nic = machine.nic
    # OVMF HTTP Boot 虚拟网卡使用零初始化的 IPv4 设备路径；静态配置另存网卡变量。
    path = node(2, 1, struct.pack("<II", 0x0A0341D0, 0))
    path += node(1, 1, bytes([0, nic.pciSlot]))
    mac = bytes.fromhex(nic.mac.replace(":", ""))
    path += node(3, 11, mac.ljust(32, b"\0") + b"\x01")
    path += node(3, 12, bytes(23))
    # 固定 URL 写入 URI 节点。DHCP HTTP 用空 URI 节点，PXE 无 URI 节点。
    if mode != "pxe":
        uri = machine.httpBootUrl.encode("ascii") + b"\0" if mode == "uri" else b""
        path += node(3, 24, uri)
    return load_option(lab + " " + mode.upper(), path)


def boot_order(machine, first):
    if isinstance(machine, dict):
        machine = bind(Machine, machine)
    return ordered_modes(machine, first)


def records(lab, machine, first):
    if isinstance(machine, dict):
        machine = bind(Machine, machine)
    ids = boot_ids(machine)
    data: dict[str | tuple[str, str, int], bytes] = {
        f"Boot{idx:04X}": network_option(lab, machine, mode) for mode, idx in ids.items()
    }
    data["BootOrder"] = b"".join(struct.pack("<H", ids[m]) for m in boot_order(machine, first))
    if machine.nic.staticIpv4:
        key = (machine.nic.mac.replace(":", "").upper(), IP4_CONFIG, 3)
        data[key] = static_ipv4(machine.nic.staticIpv4)
    return data


def checksum(data):
    padded = data + (b"\0" if len(data) % 2 else b"")
    total = sum(struct.unpack(f"<{len(padded) // 2}H", padded))
    while total >> 16:
        total = (total & 0xffff) + (total >> 16)
    return total


def static_ipv4(config):
    interface = IPv4Interface(config.address)
    # edk2 IP4_CONFIG2_VARIABLE 使用 12 字节记录，并从末尾向前存放数据。
    items = [(1, struct.pack("<I", 0)),
             (2, interface.ip.packed + interface.netmask.packed),
             (3, IPv4Address(config.gateway).packed)]
    header_size = 4 + 12 * len(items)
    payload = b""
    records_data = b""
    for kind, value in items:
        payload = value + payload
        offset = header_size + sum(len(item) for _, item in items) - len(payload)
        records_data += struct.pack("<H2xII", offset, len(value), kind)
    data = struct.pack("<HH", 0, len(items)) + records_data + payload
    return struct.pack("<H", (~checksum(data)) & 0xffff) + data[2:]


def variable_key(key: str | tuple[str, str, int]) -> tuple[str, str, int]:
    return (key, GLOBAL, 7) if isinstance(key, str) else key


def read_variables(image):
    from virt.firmware.varstore.edk2 import Edk2VarStore

    require(Edk2VarStore.probe(image), f"{image} 不是支持的 OVMF 变量存储")
    store = Edk2VarStore(image)
    return parse_edk2_variables(store.filedata, store.start, store.end)


def parse_edk2_variables(data, start, end):
    require(0 <= start <= end <= len(data), "OVMF 变量存储越界")
    position = start
    variables = {}
    # virt-fw-vars 的变量表以名称为键，会丢失同名但 GUID 不同的 IPv4/IPv6 配置。
    while position + 2 <= end:
        magic = struct.unpack_from("<H", data, position)[0]
        if magic == 0xffff:
            break
        require(position + 60 <= end, "OVMF 变量记录不完整")
        magic, state, _, attr, _, _, _, name_size, data_size, guid_bytes = struct.unpack_from(
            "<HBBIQ16sIII16s", data, position
        )
        require(magic == 0x55aa and name_size >= 2 and name_size % 2 == 0,
                "OVMF 变量记录格式错误")
        name_start = position + 60
        record_end = name_start + name_size + data_size
        require(record_end <= end, "OVMF 变量记录越界")
        name = data[name_start:name_start + name_size].decode("utf-16le")
        require(name.endswith("\0"), "OVMF 变量名未终止")
        if state == 0x3f:
            key = (name[:-1], str(UUID(bytes_le=guid_bytes)), attr)
            variables[key] = data[name_start + name_size:record_end]
        position = (record_end + 3) & ~3
    return variables


def verify(image, expected):
    actual = read_variables(image)
    for key, value in expected.items():
        require(actual.get(variable_key(key)) == value, f"{image} 读回的 {key} 与声明不符")


def write(template, image, values):
    with TemporaryDirectory() as scratch:
        request = Path(scratch) / "vars.json"
        variables = []
        for key, value in values.items():
            name, guid, attr = variable_key(key)
            variables.append(dict(name=name, guid=guid, attr=attr, data=value.hex()))
        request.write_text(json.dumps(dict(version=2, variables=variables)))
        subprocess.run(["virt-fw-vars", "-l", "warning", "-i", template, "--set-json", request,
                        "-o", image], check=True)
    verify(image, values)


def setup(template, image):
    # 一次性进入 OVMF UiApp，常规 BootOrder 保留。
    volume = UUID("7cb8bdc9-f8eb-4f34-aaea-3ee4af6516a1")
    application = UUID("462caa21-7614-4503-836e-8ab6f4662331")
    path = node(4, 7, volume.bytes_le) + node(4, 6, application.bytes_le)
    write(template, image, {"Boot0200": load_option("UiApp", path), "BootNext": struct.pack("<H", 0x200)})


def inspect_ipv4(image, mac):
    key = (mac.replace(":", "").upper(), IP4_CONFIG, 3)
    data = read_variables(image).get(key)
    if data is None:
        raise ValueError(f"{image} 没有网卡 {mac} 的 IPv4 配置变量")
    require(len(data) >= 4 and checksum(data) == 0xffff, "IPv4 配置变量校验失败")
    count = struct.unpack_from("<H", data, 2)[0]
    header_size = 4 + 12 * count
    require(header_size <= len(data), "IPv4 配置记录不完整")
    items = {}
    for index in range(count):
        offset, size, kind = struct.unpack_from("<H2xII", data, 4 + index * 12)
        require(offset >= header_size and offset + size <= len(data) and kind not in items,
                "IPv4 配置记录格式错误")
        items[kind] = data[offset:offset + size]
    require(len(items.get(1, b"")) == 4, "IPv4 配置缺少策略")
    policy = struct.unpack("<I", items[1])[0]
    require(policy in (0, 1), f"未知 IPv4 策略 {policy}")
    print("IPv4 策略:", "静态" if policy == 0 else "DHCP")
    addresses = items.get(2, b"")
    gateways = items.get(3, b"")
    require(len(addresses) % 8 == 0 and len(gateways) % 4 == 0, "IPv4 地址记录格式错误")
    for index in range(0, len(addresses), 8):
        print("地址:", IPv4Address(addresses[index:index + 4]),
              "掩码:", IPv4Address(addresses[index + 4:index + 8]))
    for index in range(0, len(gateways), 4):
        print("网关:", IPv4Address(gateways[index:index + 4]))
    if not addresses:
        print("地址: 未设置")
    if not gateways:
        print("网关: 未设置")


if __name__ == "__main__":
    import argparse
    import sys

    parser = argparse.ArgumentParser(description="只读检查 OVMF 网卡 IPv4 变量")
    parser.add_argument("image", help="已停止的虚拟机固件变量文件")
    parser.add_argument("mac", help="网卡 MAC 地址")
    args = parser.parse_args()
    try:
        inspect_ipv4(args.image, args.mac)
    except (ValueError, OSError, subprocess.CalledProcessError) as exc:
        sys.exit(f"IPv4 检查失败 · {exc}")
