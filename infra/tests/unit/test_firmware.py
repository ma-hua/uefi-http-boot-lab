"""固件记录与真实 OVMF 模板往返。"""
from contextlib import redirect_stdout
from dataclasses import replace
from importlib.util import find_spec
from ipaddress import IPv4Address
from itertools import product
from io import StringIO
from pathlib import Path
import struct
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch
from uuid import UUID

from providers import firmware
from providers import ip4config
from config.model import declaration, resolve_config
from providers import varstore
from providers.varstore import GLOBAL, Variable

LABS = Path(__file__).resolve().parents[3] / "labs"
IP6_GUID = "937fe521-95ae-4d1a-8929-48bcd90ad31a"


class FirmwareTests(unittest.TestCase):
    def test_uri_is_encoded_independently_of_local_server(self):
        data, original = declaration(LABS / "LAB-01/lab.yaml")
        url = "http://192.0.2.42:8080/missing.efi"
        data["machines"]["C1"]["httpBoot"]["url"] = url
        lab = resolve_config(data)
        self.assertEqual(lab.assets, original.assets)
        self.assertEqual(lab.network, original.network)
        option = firmware.network_option(lab.spec.lab, lab.spec.machines["C1"], "http-uri")
        self.assertIn(url.encode() + b"\0", option)

    def test_lab01_ipv4_declarations_and_nic_records(self):
        lab = declaration(LABS / "LAB-01/lab.yaml")[1]
        for name, address, uri_static in (("C1", None, False), ("C2", "192.0.2.12", False),
                                          ("C3", "192.0.2.13", True)):
            with self.subTest(name=name):
                machine = lab.spec.machines[name]
                nic = machine.nic
                self.assertEqual(machine.httpBoot.ipv4.mode, "static" if uri_static else "dhcp")
                if uri_static:
                    self.assertEqual(machine.httpBoot.ipv4.address, "192.0.2.23/24")
                    self.assertNotEqual(machine.httpBoot.ipv4.address, nic.ipv4.address)
                values = {v.key: v for v in firmware.records(lab.spec.lab, machine, "http-uri")}
                key = (firmware.mac_name(nic.mac), ip4config.GUID)
                if address is None:
                    self.assertNotIn(key, values)
                else:
                    config = ip4config.decode(values[key].data)
                    self.assertEqual(config.policy, ip4config.STATIC)
                    self.assertEqual(config.addresses, ((IPv4Address(address), IPv4Address("255.255.255.0")),))
                    self.assertEqual(config.gateways, (IPv4Address("192.0.2.1"),))

    def test_nic_and_uri_ipv4_are_independent_across_boot_modes(self):
        for nic_static, uri_static in product((False, True), repeat=2):
            with self.subTest(nic=nic_static, uri=uri_static):
                data, _ = declaration(LABS / "LAB-02/lab.yaml")
                spec = data["machines"]["C1"]
                spec["nic"]["mac"] = "52:54:00:ab:cd:ef"
                if nic_static:
                    spec["nic"].update(ipv4=dict(mode="static", address="192.0.2.21/24", gateway="192.0.2.1"))
                if uri_static:
                    spec["httpBoot"]["ipv4"] = dict(mode="static", address="192.0.2.42/24", gateway="192.0.2.2")
                machine = resolve_config(data).spec.machines["C1"]
                values = {v.key: v.data for v in firmware.records("example", machine, "pxe")}
                key = ("525400ABCDEF", ip4config.GUID)
                self.assertEqual(key in values, nic_static)
                if nic_static:
                    config = ip4config.decode(values[key])
                    self.assertEqual(config.addresses[0][0], IPv4Address("192.0.2.21"))
                    self.assertEqual(config.gateways, (IPv4Address("192.0.2.1"),))
                for mode, number in (("http-uri", "Boot0100"), ("http-dhcp", "Boot0101"), ("pxe", "Boot0102")):
                    option = values[number, GLOBAL]
                    start = option.index(b"\x03\x0c\x1b\x00") + 4
                    expected = bytes(23)
                    if mode == "http-uri":
                        self.assertIn(machine.httpBoot.url.encode() + b"\0", option[start + 23:])
                        if uri_static:
                            expected = (IPv4Address("192.0.2.42").packed + bytes(10) + b"\x01"
                                        + IPv4Address("192.0.2.2").packed + IPv4Address("255.255.255.0").packed)
                    elif mode == "http-dhcp":
                        self.assertEqual(option[start + 23:], bytes.fromhex("03180400 7fff0400"))  # 空 URI 节点、结束节点
                    else:
                        self.assertEqual(option[start + 23:], bytes.fromhex("7fff0400"))  # PXE 直接结束
                    self.assertEqual(option[start:start + 23], expected, mode)

    def test_dhcp_template_checks_only_matching_mac_and_ipv4_guid(self):
        mac = "52:54:00:ab:cd:ef"
        name = firmware.mac_name(mac)
        variables = {(name, IP6_GUID): Variable(name, b"ipv6", IP6_GUID),
                     ("OTHER", ip4config.GUID): Variable("OTHER", b"other", ip4config.GUID)}
        with patch("providers.varstore.read_variables", return_value=variables):
            firmware.check_dhcp_template("template.fd", mac)
            var = Variable(name, b"invalid", ip4config.GUID, ip4config.ATTR)
            variables[var.key] = var
            with self.assertRaisesRegex(ValueError, "template.fd.*校验失败"):
                firmware.check_dhcp_template("template.fd", mac)
            nic = declaration(LABS / "LAB-01/lab.yaml")[1].spec.machines["C2"].nic
            variables[var.key] = replace(var, data=ip4config.encode_static(nic.ipv4))
            with self.assertRaisesRegex(ValueError, "静态 IPv4 与 DHCP"):
                firmware.check_dhcp_template("template.fd", mac)
            with patch("providers.ip4config.decode", return_value=ip4config.Config(ip4config.DHCP, (), ())):
                firmware.check_dhcp_template("template.fd", mac)
            variables[var.key] = replace(var, attr=7)
            with self.assertRaisesRegex(ValueError, "属性"):
                firmware.check_dhcp_template("template.fd", mac)

    def test_static_ipv4_firmware_records_and_readback(self):
        lab = declaration(LABS / "LAB-01/lab.yaml")[1]
        c3 = lab.spec.machines["C3"]
        records = firmware.records(lab.spec.lab, c3, "http-uri")
        key = ("525400420003", ip4config.GUID)
        var = {v.key: v for v in records}[key]
        self.assertEqual(var.attr, 3)
        variable = var.data
        self.assertEqual(ip4config.checksum(variable), 0xffff)
        self.assertEqual(struct.unpack_from("<H", variable, 2)[0], 3)
        dhcp = firmware.records(lab.spec.lab, lab.spec.machines["C1"], "http-uri")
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
        for first, index in (("http-uri", 0x100), ("http-dhcp", 0x101), ("pxe", 0x102)):
            values = firmware.records(lab.spec.lab, machine, first)
            data = {v.name: v.data for v in values}
            self.assertEqual(struct.unpack_from("<H", data.pop("BootOrder"))[0], index)
            if first == "http-uri":
                baseline = data
            self.assertEqual(data, baseline)

    def test_varstore_preserves_same_name_different_guids(self):
        template = LABS / "LAB-01/firmware/OVMF_VARS_4M.fd"
        if not template.is_file():
            template = Path("/usr/share/OVMF/OVMF_VARS_4M.fd")
        if not template.is_file() or not find_spec("virt"):
            self.skipTest("需要 OVMF 模板和 python3-virt-firmware")
        lab = declaration(LABS / "LAB-01/lab.yaml")[1]
        values = firmware.records(lab.spec.lab, lab.spec.machines["C3"], "http-uri")
        values.append(Variable("525400420003", b"ipv6", IP6_GUID, 3))
        with TemporaryDirectory() as folder:
            initial = Path(folder) / "initial.fd"
            varstore.write(template, initial, values)
            with self.assertRaisesRegex(ValueError, "静态 IPv4 与 DHCP"):
                firmware.check_dhcp_template(initial, lab.spec.machines["C3"].nic.mac)
            varstore.verify(initial, values)
