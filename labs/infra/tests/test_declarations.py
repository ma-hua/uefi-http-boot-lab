"""在 labs/infra 中运行 python3 -B -m unittest discover -s tests。无需构建或 root。"""
from pathlib import Path
from contextlib import redirect_stdout
from io import StringIO
import shutil
import struct
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch
from uuid import UUID

import yaml

import firmware
from declarations import CloneDisk, InstalledDisk, Lab
from model import expand, read_yaml, resolve_config
from network import dhcp_config
from qemu import command
from service import hook
from resolve import resolve
from schema import Loader, bind

LABS = Path(__file__).resolve().parents[2]


def declaration(name):
    return read_yaml(LABS / name / "lab.yaml")


class DeclarationTests(unittest.TestCase):
    def test_inheritance_and_explicit_overrides(self):
        defaults = yaml.load((LABS / "defaults.yaml").read_text(), Loader=Loader)
        local = yaml.load((LABS / "LAB-04B" / "lab.yaml").read_text(), Loader=Loader)
        local["platform"] = {"reboot": True}
        local["network"]["dhcp"]["pool"] = ["192.0.2.40", "192.0.2.50"]
        local["machines"]["C2"].update(memoryMiB=2048, disk=None, platform={"reboot": False})
        data = expand(defaults, local)
        lab = resolve(bind(Lab, data))
        self.assertEqual(lab.network.spec.dhcp.pool, ["192.0.2.40", "192.0.2.50"])
        self.assertEqual(lab.spec.machines["C1"].memoryMiB, 1024)
        self.assertEqual(lab.spec.machines["C2"].memoryMiB, 2048)
        self.assertEqual(lab.spec.machines["C1"].disk, "recovery")
        self.assertIsNone(lab.spec.machines["C2"].disk)
        self.assertTrue(lab.spec.platform_for("C1").reboot)
        self.assertFalse(lab.spec.platform_for("C2").reboot)
        data["machines"]["C2"]["firmware"]["setup"] = "ui-app"
        self.assertEqual(data["machines"]["C1"]["firmware"]["setup"], "paused-monitor")
        self.assertEqual(defaults["machineDefaults"]["firmware"]["setup"], "paused-serial")

    def test_firmware_switch_drops_old_fields_and_unreferenced_pins(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "defaults.yaml").write_bytes((LABS / "defaults.yaml").read_bytes())
            path = root / "lab" / "lab.yaml"
            path.parent.mkdir()
            shutil.copytree(LABS / "LAB-05" / "services", path.parent / "services")
            local = yaml.load((LABS / "LAB-05" / "lab.yaml").read_text(), Loader=Loader)
            local["machines"] = {"C2": local["machines"]["C2"]}
            path.write_text(yaml.safe_dump(local))
            data = read_yaml(path)
            self.assertEqual(data["machines"]["C2"]["firmware"], local["machines"]["C2"]["firmware"])
            self.assertEqual(data["sha256"], local["sha256"])
            local["sha256"]["firmware/unused.bin"] = "a" * 64
            path.write_text(yaml.safe_dump(local))
            with self.assertRaisesRegex(ValueError, "sha256"):
                read_yaml(path)

    def test_unknown_machine_default_rejected(self):
        data = declaration("LAB-03")
        data["machineDefaults"] = {"memoryMib": 1024}
        with self.assertRaisesRegex(ValueError, "memoryMib"):
            bind(Lab, expand({}, data))

    def test_strict_scalar_and_path(self):
        data = declaration("LAB-02")
        for bad in (True, "512", 0, 2**31, None):
            with self.subTest(bad=bad), self.assertRaisesRegex(ValueError, "machines.C1.memoryMiB"):
                data["machines"]["C1"]["memoryMiB"] = bad
                bind(Lab, data)

    def test_required_nullable_disk(self):
        data = declaration("LAB-02")
        self.assertIsNone(bind(Lab, data).machines["C1"].disk)
        del data["machines"]["C1"]["disk"]
        with self.assertRaisesRegex(ValueError, "disk"):
            bind(Lab, data)

    def test_reject_ambiguous_recipes(self):
        data = declaration("LAB-04")
        data["publish"]["grub.cfg"]["grub"] = "config/grub.cfg"
        with self.assertRaisesRegex(ValueError, "publish.grub.cfg"):
            bind(Lab, data)

    def test_copy_may_precede_parent(self):
        data = declaration("LAB-04B")
        disks = data["storage"]["disks"]
        disks["outdated"] = disks.pop("outdated")
        spec = bind(Lab, data)
        self.assertIsInstance(spec.storage.disks["recovery"], CloneDisk)
        image = resolve(spec).disks["recovery"]
        self.assertIsInstance(image.base, InstalledDisk)
        self.assertEqual(image.base.version, "1.0.0")
        self.assertEqual(image.marker, "recovery.flag")

    def test_publish_interpretation(self):
        lab = resolve(bind(Lab, declaration("LAB-04")))
        self.assertTrue(lab.assets["grub.cfg"].requires_grub)
        self.assertFalse(lab.assets["grub.cfg"].bootable)
        self.assertTrue(lab.assets["grubx64.efi"].bootable)
        mixed = resolve(bind(Lab, declaration("LAB-05")))
        self.assertEqual(mixed.assets["snponly.efi"].kind, "file")
        self.assertEqual(mixed.assets["entry.ipxe"].kind, "ipxe")
        self.assertFalse(mixed.assets["entry.ipxe"].requires_grub)

    def test_boot_targets_and_overrides(self):
        lab = resolve(bind(Lab, declaration("LAB-02")))
        self.assertTrue(lab.network.requires_tftp)
        self.assertIn("enable-tftp", dhcp_config(lab))
        self.assertEqual(lab.selection("C1", "pxe", None), (["pxe", "uri", "http"], None))
        self.assertEqual(lab.entries["C1"]["pxe"].number, 0x102)
        self.assertEqual(lab.entries["C1"]["uri"].filename, "one.efi")
        self.assertEqual(lab.entries["C1"]["http"].filename, "two.efi")
        with self.assertRaises(ValueError):
            lab.selection("C1", None, "missing")

    def test_dhcp_without_boot_files(self):
        lab = resolve(bind(Lab, declaration("LAB-04B")))
        self.assertFalse(lab.network.requires_tftp)
        self.assertNotIn("dhcp-boot", dhcp_config(lab))

    def test_static_ipv4_firmware_records_and_readback(self):
        lab = resolve(bind(Lab, declaration("LAB-01")))
        c3 = lab.spec.machines["C3"]
        records = firmware.records(lab.spec.lab, c3, "uri")
        key = ("525400420003", firmware.IP4_CONFIG, 3)
        variable = records[key]
        self.assertEqual(firmware.checksum(variable), 0xffff)
        self.assertEqual(struct.unpack_from("<H", variable, 2)[0], 3)
        self.assertNotIn(key, firmware.records(lab.spec.lab, lab.spec.machines["C1"], "uri"))
        with patch("firmware.read_variables", return_value={key: variable}), redirect_stdout(StringIO()) as out:
            firmware.inspect_ipv4("unused", c3.nic.mac)
        self.assertIn("静态", out.getvalue())
        self.assertIn("192.0.2.13", out.getvalue())
        self.assertIn("255.255.255.0", out.getvalue())
        self.assertIn("192.0.2.1", out.getvalue())
        with patch("firmware.read_variables", return_value={key: variable[:-1] + bytes([variable[-1] ^ 1])}):
            with self.assertRaisesRegex(ValueError, "校验失败"):
                firmware.inspect_ipv4("unused", c3.nic.mac)

    def test_readback_preserves_same_name_different_guids(self):
        name = "525400420003"
        ipv6_guid = "937fe521-95ae-4d1a-8929-48bcd90ad31a"

        def record(guid, data, state=0x3f):
            encoded = (name + "\0").encode("utf-16le")
            header = struct.pack("<HBBIQ16sIII16s", 0x55aa, state, 0, 3, 0, bytes(16),
                                 0, len(encoded), len(data), UUID(guid).bytes_le)
            result = header + encoded + data
            return result + b"\xff" * (-len(result) % 4)

        raw = (record(firmware.IP4_CONFIG, b"old", 0x3c) + record(firmware.IP4_CONFIG, b"ipv4")
               + record(ipv6_guid, b"ipv6") + b"\xff" * 60)
        variables = firmware.parse_edk2_variables(raw, 0, len(raw))
        self.assertEqual(variables[(name, firmware.IP4_CONFIG, 3)], b"ipv4")
        self.assertEqual(variables[(name, ipv6_guid, 3)], b"ipv6")
        with self.assertRaisesRegex(ValueError, "越界"):
            firmware.parse_edk2_variables(raw, 0, 70)

    def test_static_ipv4_rejects_conflicting_or_unsupported_configuration(self):
        bad_addresses = ["192.0.2.1/24", "192.0.2.101/24", "192.0.2.255/24",
                         "192.0.3.13/24", "192.0.2.13/25"]
        for address in bad_addresses:
            with self.subTest(address=address), self.assertRaises(ValueError):
                data = declaration("LAB-01")
                data["machines"]["C3"]["nic"]["staticIpv4"]["address"] = address
                resolve(bind(Lab, data))
        data = declaration("LAB-01")
        data["machines"]["C3"]["nic"]["staticIpv4"]["gateway"] = "192.0.3.1"
        with self.assertRaisesRegex(ValueError, "网关"):
            resolve(bind(Lab, data))
        data = declaration("LAB-01")
        data["machines"]["C3"]["nic"]["ipv4"] = "dhcp"
        with self.assertRaisesRegex(ValueError, "不匹配"):
            resolve(bind(Lab, data))
        data = declaration("LAB-01")
        data["machines"]["C2"]["nic"].update(data["machines"]["C3"]["nic"])
        data["machines"]["C2"]["nic"].update(tap="tap2", mac="52:54:00:42:00:02")
        with self.assertRaisesRegex(ValueError, "冲突"):
            resolve(bind(Lab, data))

    def test_reject_non_bootable_reference(self):
        data = declaration("LAB-04")
        data["network"]["dhcp"]["bootFiles"]["C1"]["http"] = "grub.cfg"
        with self.assertRaisesRegex(ValueError, "EFI"):
            resolve(bind(Lab, data))

    def test_capability_dispatch(self):
        data = declaration("LAB-05")
        data["network"]["httpPort"] = 8080
        data["machines"]["C1"]["httpBootUrl"] = "http://192.0.2.1:8080/one.efi"
        lab = resolve(bind(Lab, data))
        self.assertTrue(lab.network.requires_tftp)
        self.assertIsNone(lab.entries["C2"]["ipxe"].number)
        self.assertEqual(lab.entries["C3"]["pxe"].url, "tftp://192.0.2.1/snponly.efi")
        self.assertEqual(lab.network.ipxe_url, "http://192.0.2.1:8080/entry.ipxe")
        self.assertEqual(lab.entries["C2"]["ipxe"].url, lab.network.ipxe_url)
        self.assertIn(lab.network.ipxe_url, dhcp_config(lab))

    def test_registry_requires_identity_and_scripts(self):
        data = declaration("LAB-05")
        del data["machines"]["C2"]["smbios"]
        with self.assertRaisesRegex(ValueError, "SMBIOS"):
            resolve_config(data, LABS / "LAB-05")
        data = declaration("LAB-05")
        del data["publish"]["maintenance.ipxe"]
        with self.assertRaisesRegex(ValueError, "maintenance.ipxe"):
            resolve_config(data, LABS / "LAB-05")

    def test_http_provider_is_local_and_optional(self):
        data = declaration("LAB-05")
        http = data["services"]["http"]
        http["provider"] = "../other.py"
        with self.assertRaisesRegex(ValueError, "provider"):
            resolve_config(data, LABS / "LAB-05")
        http["provider"] = "services/missing.py"
        with self.assertRaisesRegex(ValueError, "missing.py"):
            resolve_config(data, LABS / "LAB-05")
        del data["services"]
        self.assertIsNone(resolve_config(data).spec.services)

    def test_bios_cannot_use_uefi_entry(self):
        data = declaration("LAB-05")
        data["machines"]["C2"]["bootOrder"] = ["pxe"]
        with self.assertRaisesRegex(ValueError, "C2"):
            resolve(bind(Lab, data))

    def test_bios_options_are_independent(self):
        data = declaration("LAB-05")
        cfg = resolve(bind(Lab, data)).spec
        bios = command(cfg, "C2", None, None)
        self.assertIn("name=etc/sercon-port,file=build/vars/C2-sercon.bin", bios)
        self.assertEqual(bios[bios.index("-boot") + 1], "order=n")
        uefi = command(cfg, "C1", None, "vars.fd")
        machine = data["machines"]["C2"]
        machine["firmware"].update(serialPort=None, menu="enabled", menuTimeoutMs=5000,
                                   bootDevices=["disk", "network"])
        machine["nic"]["disableLegacy"] = False
        machine["platform"] = {"reboot": True, "accelerator": "tcg", "cpu": "max"}
        cfg = resolve(bind(Lab, data)).spec
        changed = command(cfg, "C2", None, None)
        self.assertIn("order=cn,menu=on,splash-time=5000", changed)
        self.assertIn("q35,accel=tcg", changed)
        self.assertIn("disable-legacy=off", " ".join(changed))
        self.assertNotIn("-fw_cfg", changed)
        self.assertNotIn("-no-reboot", changed)
        self.assertEqual(command(cfg, "C1", None, "vars.fd"), uefi)

    def test_bios_rejects_ignored_timeout(self):
        data = declaration("LAB-05")
        data["machines"]["C2"]["firmware"]["menuTimeoutMs"] = 5000
        with self.assertRaisesRegex(ValueError, "menuTimeoutMs"):
            resolve(bind(Lab, data))

    def test_registration_uses_declared_products_and_paths(self):
        data = declaration("LAB-05")
        client = data["machines"]["C2"]
        client["smbios"]["product"] = "Omega"
        with self.assertRaisesRegex(ValueError, "Omega"):
            resolve_config(data, LABS / "LAB-05")
        policy = data["services"]["http"]["config"]
        del policy["products"]["Gamma"]
        policy["products"]["Omega"] = {"role": "worker", "script": "new/os.ipxe"}
        policy["initialScript"] = "first.ipxe"
        policy["maintenanceScript"] = "repair.ipxe"
        for old, new in (("gamma.ipxe", "new/os.ipxe"), ("default.ipxe", "first.ipxe"),
                         ("maintenance.ipxe", "repair.ipxe")):
            data["publish"][new] = data["publish"].pop(old)
        lab = resolve_config(data, LABS / "LAB-05")
        template = LABS / "LAB-05" / lab.assets["first.ipxe"].source
        rendered = hook(lab.spec, "render_ipxe", {"template": template.read_text()}, LABS / "LAB-05")
        self.assertIn("Omega && set role worker", rendered)
        self.assertNotIn("Gamma", rendered)

    def test_capability_tags_and_files_are_declared(self):
        data = declaration("LAB-05")
        dhcp = data["network"]["dhcp"]
        dhcp["matches"] = {"stage2": {"userClass": "Custom"}, "efi": {"clientArch": 9}}
        dhcp["bootTags"] = {"ipxe": ["stage2"], "pxe": ["efi", "!stage2"]}
        dhcp["bootRules"] = {"pxe": "one.efi", "ipxe": "default.ipxe"}
        lab = resolve(bind(Lab, data))
        lines = dhcp_config(lab).splitlines()
        self.assertIn("dhcp-userclass=set:stage2,Custom", lines)
        self.assertIn("dhcp-match=set:efi,option:client-arch,9", lines)
        self.assertEqual([line for line in lines if line.startswith("dhcp-boot=")], [
            "dhcp-boot=tag:efi,tag:!stage2,one.efi,,192.0.2.1",
            "dhcp-boot=tag:stage2,http://192.0.2.1/default.ipxe"])
        self.assertEqual(lab.entries["C3"]["pxe"].filename, "one.efi")
        del data["machines"]["C3"], dhcp["bootRules"]["pxe"]
        lab = resolve(bind(Lab, data))
        self.assertFalse(lab.network.requires_tftp)
        self.assertNotIn("enable-tftp", dhcp_config(lab))
        self.assertNotIn("client-arch", dhcp_config(lab))

    def test_mac_tags_and_options(self):
        data = declaration("LAB-03")
        dhcp = data["network"]["dhcp"]
        dhcp.update(macTags={"C1": "desk"}, logDhcp=False, suppressOptions=[6])
        dhcp["matches"]["custom"] = {"vendorClass": "Boot", "forceOptions": {60: "Custom"}}
        dhcp["bootTags"]["http"] = ["custom"]
        lines = dhcp_config(resolve(bind(Lab, data))).splitlines()
        self.assertIn("dhcp-mac=set:desk,52:54:00:42:00:01", lines)
        self.assertIn("dhcp-vendorclass=set:custom,Boot", lines)
        self.assertIn("dhcp-option-force=tag:custom,60,Custom", lines)
        self.assertIn("dhcp-boot=tag:custom,tag:desk,http://192.0.2.1/gamma.efi", lines)
        self.assertNotIn("dhcp-no-override", lines)
        self.assertNotIn("dhcp-option=3", lines)
        self.assertNotIn("log-dhcp", lines)
        dhcp["macTags"]["C1"] = "custom"
        with self.assertRaisesRegex(ValueError, "MAC"):
            resolve(bind(Lab, data))

    def test_invalid_dhcp_matches(self):
        data = declaration("LAB-05")
        dhcp = data["network"]["dhcp"]
        for tags in ([], ["missing"], ["pxe", "!pxe"], ["!unknown"]):
            dhcp["bootTags"]["pxe"] = tags
            with self.subTest(tags=tags), self.assertRaisesRegex(ValueError, "bootTags"):
                resolve(bind(Lab, data))
        dhcp["bootTags"]["pxe"] = ["x64"]
        dhcp["matches"]["x64"]["userClass"] = "other"
        with self.assertRaisesRegex(ValueError, "x64"):
            resolve(bind(Lab, data))

    def test_dhcp_policy_is_exclusive(self):
        data = declaration("LAB-05")
        dhcp = data["network"]["dhcp"]
        dhcp["bootFiles"] = {}
        with self.assertRaisesRegex(ValueError, "network.dhcp"):
            bind(Lab, data)
        del dhcp["bootFiles"], dhcp["bootRules"]
        with self.assertRaisesRegex(ValueError, "network.dhcp"):
            bind(Lab, data)
