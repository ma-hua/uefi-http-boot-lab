"""固件记录与真实 OVMF 模板往返。"""
from contextlib import redirect_stdout
from dataclasses import replace
from importlib.util import find_spec
from io import StringIO
from pathlib import Path
import struct
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch
from uuid import UUID

from providers import firmware
from providers import ip4config
from config.model import declaration
from providers import varstore
from providers.varstore import GLOBAL, Variable

LABS = Path(__file__).resolve().parents[3] / "labs"
IP6_GUID = "937fe521-95ae-4d1a-8929-48bcd90ad31a"


class FirmwareTests(unittest.TestCase):
    def test_uri_device_path_and_nic_policy(self):
        lab = declaration(LABS / "LAB-01/lab.yaml")[1]
        for name, machine in lab.spec.machines.items():
            with self.subTest(name=name):
                values = {v.name: v.data for v in firmware.records(lab.spec.lab, machine, "uri")}
                option = values["Boot0100"]
                start = option.index(b"\x03\x0c\x1b\x00") + 4
                local, remote, src, dst, protocol, static, gateway, mask = struct.unpack_from(
                    "<4s4sHHHB4s4s", option, start)
                self.assertEqual((remote, src, dst, protocol), (bytes(4), 0, 0, 0))
                self.assertIn(machine.httpBootUrl.encode() + b"\0", option[start + 23:])
                if name != "C3":
                    self.assertEqual((local, static, gateway, mask), (bytes(4), 0, bytes(4), bytes(4)))
                    continue
                config = ip4config.decode(values["525400420003"])
                self.assertEqual(config.policy, ip4config.STATIC)
                ip, netmask = config.addresses[0]
                self.assertEqual(str(ip), "192.0.2.13")
                self.assertEqual((local, static, gateway, mask),
                                 (ip.packed, 1, config.gateways[0].packed, netmask.packed))

    def test_static_ipv4_firmware_records_and_readback(self):
        lab = declaration(LABS / "LAB-01/lab.yaml")[1]
        c3 = lab.spec.machines["C3"]
        records = firmware.records(lab.spec.lab, c3, "uri")
        key = ("525400420003", ip4config.GUID)
        var = {v.key: v for v in records}[key]
        self.assertEqual(var.attr, 3)
        variable = var.data
        self.assertEqual(ip4config.checksum(variable), 0xffff)
        self.assertEqual(struct.unpack_from("<H", variable, 2)[0], 3)
        dhcp = firmware.records(lab.spec.lab, lab.spec.machines["C1"], "uri")
        self.assertTrue(all(v.guid == GLOBAL and v.attr == 7 for v in dhcp))
        with patch("providers.varstore.read_variables", return_value={key: var}), redirect_stdout(StringIO()) as out:
            firmware.inspect_ipv4("unused", c3.nic.mac)
        self.assertIn("静态", out.getvalue())
        self.assertIn("192.0.2.13", out.getvalue())
        self.assertIn("255.255.255.0", out.getvalue())
        self.assertIn("192.0.2.1", out.getvalue())
        with patch("providers.varstore.read_variables", return_value={key: replace(var, attr=7)}):
            with self.assertRaisesRegex(ValueError, "属性"):
                firmware.inspect_ipv4("unused", c3.nic.mac)
            with self.assertRaisesRegex(ValueError, "属性"):
                varstore.verify("unused", [var])
        corrupt = replace(var, data=variable[:-1] + bytes([variable[-1] ^ 1]))
        with patch("providers.varstore.read_variables", return_value={key: corrupt}):
            with self.assertRaisesRegex(ValueError, "校验失败"):
                firmware.inspect_ipv4("unused", c3.nic.mac)

    def test_readback_preserves_same_name_different_guids(self):
        name = "525400420003"

        def record(guid, data, state=0x3f):
            encoded = (name + "\0").encode("utf-16le")
            header = struct.pack("<HBBIQ16sIII16s", 0x55aa, state, 0, 3, 0, bytes(16),
                                 0, len(encoded), len(data), UUID(guid).bytes_le)
            result = header + encoded + data
            return result + b"\xff" * (-len(result) % 4)

        raw = (record(ip4config.GUID, b"ipv4") + record(ip4config.GUID, b"deleted", 0x3c)
               + record(IP6_GUID, b"ipv6") + b"\xff" * 60)
        variables = {v.key: v.data for v, _ in varstore.active_records(raw, 0, len(raw))}
        self.assertEqual(variables[(name, ip4config.GUID)], b"ipv4")
        self.assertEqual(variables[(name, IP6_GUID)], b"ipv6")
        with self.assertRaisesRegex(ValueError, "越界"):
            list(varstore.active_records(raw, 0, 70))

    def test_boot_entries_do_not_change_with_preference(self):
        lab = declaration(LABS / "LAB-02/lab.yaml")[1]
        machine = lab.spec.machines["C1"]
        for first, index in (("uri", 0x100), ("http", 0x101), ("pxe", 0x102)):
            values = firmware.records(lab.spec.lab, machine, first)
            data = {v.name: v.data for v in values}
            self.assertEqual(struct.unpack_from("<H", data.pop("BootOrder"))[0], index)
            if first == "uri":
                baseline = data
            self.assertEqual(data, baseline)

    def test_setup_preserves_same_name_different_guids(self):
        template = LABS / "LAB-01/firmware/OVMF_VARS_4M.fd"
        if not template.is_file():
            template = Path("/usr/share/OVMF/OVMF_VARS_4M.fd")
        if not template.is_file() or not find_spec("virt"):
            self.skipTest("需要 OVMF 模板和 python3-virt-firmware")
        lab = declaration(LABS / "LAB-01/lab.yaml")[1]
        values = firmware.records(lab.spec.lab, lab.spec.machines["C3"], "uri")
        values.append(Variable("525400420003", b"ipv6", IP6_GUID, 3))
        with TemporaryDirectory() as folder:
            initial = Path(folder) / "initial.fd"
            setup = Path(folder) / "setup.fd"
            varstore.write(template, initial, values)
            firmware.setup(initial, setup)
            varstore.verify(setup, values + [Variable("BootNext", b"\x00\x02")])
            ui = varstore.read_variables(setup)["Boot0200", GLOBAL]
            self.assertEqual(ui.attr, 7)
            self.assertIn("UiApp".encode("utf-16le"), ui.data)
