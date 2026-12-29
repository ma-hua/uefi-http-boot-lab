"""OVMF 原始 VARS 镜像。按名称和 GUID 区分变量，未修改的活动记录保留原始字节。"""
from dataclasses import dataclass
from pathlib import Path
import struct
from uuid import UUID

from config.schema import require

GLOBAL = "8be4df61-93ca-11d2-aa0d-00e098032b8c"
# AUTHENTICATED_VARIABLE_HEADER 中跳过计数器、时间戳和公钥索引。
HEADER = struct.Struct("<HBxI28xII16s")


@dataclass(frozen=True)
class Variable:
    name: str
    data: bytes
    guid: str = GLOBAL
    attr: int = 7

    @property
    def key(self):
        return self.name, self.guid


def _open(image):
    from virt.firmware.varstore.edk2 import Edk2VarStore

    require(Edk2VarStore.probe(image), f"{image} 不是支持的 OVMF 变量存储")
    return Edk2VarStore(image)


def active_records(data, start, end):
    # virt-firmware 24.1.1 的 get_varlist() 仅按名称索引，会覆盖同名网卡变量。
    require(0 <= start <= end <= len(data), "OVMF 变量存储越界")
    pos = start
    while pos < end and data[pos:pos + 2] != b"\xff\xff":
        require(pos + HEADER.size <= end, "OVMF 变量记录不完整")
        magic, state, attr, nsize, size, guid = HEADER.unpack_from(data, pos)
        require(magic == 0x55aa and nsize >= 2 and nsize % 2 == 0, "OVMF 变量记录格式错误")
        name_start = pos + HEADER.size
        payload = name_start + nsize
        next_pos = (payload + size + 3) & ~3
        require(next_pos <= end, "OVMF 变量记录越界")
        if state == 0x3f:
            name = data[name_start:payload].decode("utf-16le")
            require(name.endswith("\0"), "OVMF 变量名未终止")
            var = Variable(name[:-1], data[payload:payload + size], str(UUID(bytes_le=guid)), attr)
            yield var, data[pos:next_pos]
        pos = next_pos


def read_variables(image):
    store = _open(image)
    return {v.key: v for v, _ in active_records(store.filedata, store.start, store.end)}


def verify(image, expected):
    actual = read_variables(image)
    for var in expected:
        found = actual.get(var.key)
        require(found is not None, f"{image} 缺少变量 {var.key}")
        require(found.attr == var.attr, f"{image} 变量 {var.key} 属性不符")
        require(found.data == var.data, f"{image} 变量 {var.key} 数据不符")


def write(template, image, values: list[Variable]):
    from virt.firmware.efi import efivar, ucs16

    store = _open(template)
    data, start, end = store.filedata, store.start, store.end
    records = {v.key: raw for v, raw in active_records(data, start, end)}
    for v in values:
        item = efivar.EfiVar(ucs16.from_string(v.name), guid=UUID(v.guid), attr=v.attr, data=v.data)
        records[v.key] = store.bytes_var(item)
    blob = b"".join(records[key] for key in sorted(records))
    require(len(blob) <= end - start, "OVMF 变量存储空间不足")
    Path(image).write_bytes(data[:start] + blob.ljust(end - start, b"\xff") + data[end:])
    verify(image, values)
