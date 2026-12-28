"""OVMF 编码适配层。virt-fw-vars 的十六进制传输文件仅存在于系统临时目录。"""
import json
from pathlib import Path
import struct
import subprocess
from tempfile import TemporaryDirectory
from uuid import UUID

from declarations import Machine
from resolve import boot_ids, boot_order as ordered_modes
from schema import bind, require

GLOBAL = "8be4df61-93ca-11d2-aa0d-00e098032b8c"


def serial_file(name: str) -> Path:
    return Path("vars") / f"{name}-sercon.bin"


def node(kind, subtype, payload=b""):
    return struct.pack("<BBH", kind, subtype, len(payload) + 4) + payload


def load_option(label, path):
    path += node(127, 255)  # End Entire
    return struct.pack("<IH", 1, len(path)) + (label + "\0").encode("utf-16le") + path


def network_option(lab, machine, mode):
    nic = machine.nic
    # q35 PCI 根 → PCI 设备 → 以太网 → IPv4 DHCP。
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
    data = {f"Boot{idx:04X}": network_option(lab, machine, mode) for mode, idx in ids.items()}
    data["BootOrder"] = b"".join(struct.pack("<H", ids[m]) for m in boot_order(machine, first))
    return data


def verify(image, expected):
    with TemporaryDirectory() as scratch:
        result = Path(scratch) / "vars.json"
        subprocess.run(["virt-fw-vars", "-l", "warning", "-i", image, "--output-json", result], check=True)
        data = json.loads(result.read_text())["variables"]
    actual = {v["name"]: bytes.fromhex(v["data"]) for v in data
              if v["guid"] == GLOBAL and v["attr"] == 7}
    for key, value in expected.items():
        require(actual.get(key) == value, f"{image} 读回的 {key} 与声明不符")


def write(template, image, values):
    with TemporaryDirectory() as scratch:
        request = Path(scratch) / "vars.json"
        variables = [dict(name=k, guid=GLOBAL, attr=7, data=v.hex()) for k, v in values.items()]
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
