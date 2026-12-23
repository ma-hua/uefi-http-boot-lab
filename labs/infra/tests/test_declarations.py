"""在 labs/infra 中运行 python3 -B -m unittest discover -s tests。无需构建或 root。"""
from pathlib import Path
import unittest

import yaml

from declarations import CloneDisk, InstalledDisk, Lab
from network import dhcp_config
from qemu import command
from resolve import resolve
from schema import Loader, bind

LABS = Path(__file__).resolve().parents[2]


def declaration(name):
    return yaml.load((LABS / name / "lab.yaml").read_text(encoding="utf-8"), Loader=Loader)


class DeclarationTests(unittest.TestCase):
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
            resolve(bind(Lab, data))
        data = declaration("LAB-05")
        del data["publish"]["maintenance.ipxe"]
        with self.assertRaisesRegex(ValueError, "maintenance.ipxe"):
            resolve(bind(Lab, data))

    def test_bios_cannot_use_uefi_entry(self):
        data = declaration("LAB-05")
        data["machines"]["C2"]["bootOrder"] = ["pxe"]
        with self.assertRaisesRegex(ValueError, "C2"):
            resolve(bind(Lab, data))

    def test_bios_uses_serial_console(self):
        cfg = resolve(bind(Lab, declaration("LAB-05"))).spec
        bios = command(cfg, "C2", None, None)
        self.assertIn("name=etc/sercon-port,file=build/sercon-port.bin", bios)
        uefi = command(cfg, "C1", None, "vars.fd")
        self.assertNotIn("-fw_cfg", uefi)

    def test_dhcp_policy_is_exclusive(self):
        data = declaration("LAB-05")
        dhcp = data["network"]["dhcp"]
        dhcp["bootFiles"] = {}
        with self.assertRaisesRegex(ValueError, "network.dhcp"):
            bind(Lab, data)
        del dhcp["bootFiles"], dhcp["bootRules"]
        with self.assertRaisesRegex(ValueError, "network.dhcp"):
            bind(Lab, data)
