"""公共能力应允许替换样例名、命令同名资源和不同的加载器。"""
from pathlib import Path
import unittest
from unittest.mock import patch

from orchestration.build import boot_images
from lab import parse_args
from config.model import declaration, read_yaml, resolve_config
from providers.network import dhcp_config
from providers.qemu import command
from config.schema import bind
from config.declarations import ResourceName

LABS = Path(__file__).resolve().parents[3] / "labs"


class ResourceTests(unittest.TestCase):
    def test_ipxe_target_uses_declared_tags(self):
        data = read_yaml(LABS / "LAB-06/lab.yaml")
        data["network"]["dhcp"]["bootTags"]["ipxe"] = ["ipxe"]
        self.assertIn("dhcp-boot=tag:ipxe,http://192.0.2.1/preboot.efi",
                      dhcp_config(resolve_config(data)).splitlines())
        for resource in ("report-state.cfg", "undeclared"):
            data["network"]["dhcp"]["bootRules"]["ipxe"] = resource
            with self.assertRaisesRegex(ValueError, "iPXE"):
                resolve_config(data)

    def test_bios_ipxe_rejects_efi(self):
        data = read_yaml(LABS / "LAB-05/lab.yaml")
        data["network"]["dhcp"]["bootRules"]["ipxe"] = "snponly.efi"
        with self.assertRaisesRegex(ValueError, "SeaBIOS"):
            resolve_config(data)

    def test_rename_preserves_dispatch_and_changes_artifact_names(self):
        data, original = declaration(LABS / "LAB-02/lab.yaml")
        name = "edge-Node.01"
        for table in (data["machines"], data["network"]["dhcp"]["bootFiles"]):
            table[name] = table.pop("C1")
        lab = resolve_config(data)
        self.assertCountEqual(dhcp_config(lab).splitlines(), dhcp_config(original).splitlines())
        self.assertEqual(lab.entries[name], original.entries["C1"])
        self.assertIn("LAB-02-" + name, command(lab.spec, lab.selection(name), "vars.fd"))
        paths = {p.name for p, _, _ in boot_images(lab, Path("build"))}
        self.assertIn(name + "-pxe.fd", paths)
        self.assertNotIn("C1-pxe.fd", paths)

    def test_commands_and_machine_names_do_not_shadow_each_other(self):
        for name in ("build", "server", "plan", "service", "inside", "run", "maintenance"):
            args, _ = parse_args(["run", "--machine", name, "--headless"])
            self.assertEqual((args.action, args.machine), ("run", name))
        for name in ("C1", "设备甲", "client_02"):
            args, _ = parse_args([name])
            self.assertEqual((args.action, args.machine), ("run", name))
            self.assertEqual(bind(ResourceName, name), name)
        self.assertIsNone(parse_args(["build"])[0].machine)
        with self.assertRaises(ValueError):
            parse_args(["run"])
        for name in ("", ".", "..", "../escape", "-flag", "a,b", "a/b", "a b"):
            with self.subTest(name=name), self.assertRaises(ValueError):
                bind(ResourceName, name)

    def test_disk_and_loader_use_declared_names(self):
        data = read_yaml(LABS / "LAB-04/lab.yaml")
        data["storage"]["esp"]["loader"] = "/Tools/Start.EFI"
        data["storage"]["disks"] = {
            "Base": {"grubEnv": {"stage": "canary"}},
            "DataDisk.V2": {"copyOf": "Base", "espFiles": {"EFI": "note"}},
        }
        data["machines"]["C1"]["disk"] = "DataDisk.V2"
        lab = resolve_config(data)
        self.assertEqual(lab.disks["DataDisk.V2"].parent, "Base")
        self.assertIn("DataDisk.V2.img", " ".join(command(lab.spec, lab.selection("C1"), "vars.fd")))
        data["storage"]["disks"]["DataDisk.V2"]["espFiles"] = {"tools": "conflict"}
        with self.assertRaisesRegex(ValueError, "冲突"):
            resolve_config(data)

    def test_bios_pxe_requires_a_bios_loader(self):
        data = read_yaml(LABS / "LAB-05/lab.yaml")
        del data["machines"]["C3"]
        data["machines"]["C2"]["bootOrder"] = ["pxe"]
        data["publish"]["legacy"] = {"biosPxe": "optional/loader"}
        data["network"]["dhcp"]["bootRules"]["pxe"] = "legacy"
        lab = resolve_config(data)
        self.assertEqual(lab.entries["C2"]["pxe"].filename, "legacy")
        self.assertTrue(lab.assets["legacy"].copy_verbatim)
        data["machines"]["C1"]["bootOrder"].append("pxe")
        with self.assertRaisesRegex(ValueError, "C1"):
            resolve_config(data)

    def test_model_never_executes_experiment_code(self):
        with patch("subprocess.run", side_effect=AssertionError):
            data, lab = declaration(LABS / "LAB-05/lab.yaml")
            self.assertEqual(resolve_config(data), lab)

    def test_recipe_controls_modules_and_source_language(self):
        data = read_yaml(LABS / "LAB-04/lab.yaml")
        recipe = data["publish"]["grubx64.efi"]
        recipe.update(grub="config/bootstrap", modules=["normal", "echo"])
        lab = resolve_config(data)
        self.assertEqual(lab.assets["grubx64.efi"].modules, ("normal", "echo"))
        data["publish"]["other"] = {"efi": "src/payload"}
        self.assertEqual(resolve_config(data).assets["other"].kind, "efi")
