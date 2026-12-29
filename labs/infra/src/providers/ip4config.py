"""EDK2 IP4_CONFIG2_VARIABLE 的二进制布局。"""
from dataclasses import dataclass
from ipaddress import IPv4Address, IPv4Interface
import struct

from config.schema import require

GUID = "5b446ed1-e30b-4faa-871a-3654eca36080"
ATTR = 3
HEADER = struct.Struct("<HH")
RECORD = struct.Struct("<H2xII")
POLICY, ADDRESS, GATEWAY = 1, 2, 3
STATIC, DHCP = 0, 1


@dataclass(frozen=True)
class Config:
    policy: int
    addresses: tuple[tuple[IPv4Address, IPv4Address], ...]
    gateways: tuple[IPv4Address, ...]


def checksum(data):
    padded = data + (b"\0" if len(data) % 2 else b"")
    total = sum(struct.unpack(f"<{len(padded) // 2}H", padded))
    while total >> 16:
        total = (total & 0xffff) + (total >> 16)
    return total


def encode_static(config):
    interface = IPv4Interface(config.address)
    items = [(POLICY, struct.pack("<I", STATIC)),
             (ADDRESS, interface.ip.packed + interface.netmask.packed),
             (GATEWAY, IPv4Address(config.gateway).packed)]
    # edk2 按记录顺序从缓冲区末尾向前填充。
    offset = HEADER.size + RECORD.size * len(items) + sum(len(value) for _, value in items)
    data = bytearray(offset)
    HEADER.pack_into(data, 0, 0, len(items))
    for index, (kind, value) in enumerate(items):
        offset -= len(value)
        data[offset:offset + len(value)] = value
        RECORD.pack_into(data, HEADER.size + index * RECORD.size, offset, len(value), kind)
    HEADER.pack_into(data, 0, ~checksum(data) & 0xffff, len(items))
    return bytes(data)


def decode(data):
    require(len(data) >= HEADER.size and checksum(data) == 0xffff, "IPv4 配置变量校验失败")
    _, count = HEADER.unpack_from(data)
    header_size = HEADER.size + RECORD.size * count
    require(header_size <= len(data), "IPv4 配置记录不完整")
    items = {}
    for offset, size, kind in RECORD.iter_unpack(data[HEADER.size:header_size]):
        require(offset >= header_size and offset + size <= len(data) and kind not in items,
                "IPv4 配置记录格式错误")
        items[kind] = data[offset:offset + size]
    require(len(items.get(POLICY, b"")) == 4, "IPv4 配置缺少策略")
    policy = struct.unpack("<I", items[POLICY])[0]
    require(policy in (STATIC, DHCP), f"未知 IPv4 策略 {policy}")
    addresses = items.get(ADDRESS, b"")
    gateways = items.get(GATEWAY, b"")
    require(len(addresses) % 8 == 0 and len(gateways) % 4 == 0, "IPv4 地址记录格式错误")
    return Config(policy,
                  tuple((IPv4Address(ip), IPv4Address(mask)) for ip, mask in struct.iter_unpack("4s4s", addresses)),
                  tuple(IPv4Address(ip) for ip, in struct.iter_unpack("4s", gateways)))
