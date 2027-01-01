"""使用临时实验验证发布契约，不依赖实际 EFI、编译器或虚拟机。"""
import os
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

import yaml

from config.model import expand, resolve_config, verify_sources
from providers.publish import publish, render_ipxe
from config.schema import Loader
from providers.service import validate


class PublishingTests(unittest.TestCase):
    def setUp(self):
        defaults = Path(__file__).resolve().parents[3] / "labs" / "defaults.yaml"
        common = yaml.load(defaults.read_text(), Loader=Loader)
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.addCleanup(os.chdir, Path.cwd())
        os.chdir(temp.name)
        for folder in ("services", "firmware", "optional", "config"):
            Path(folder).mkdir()
        self.script = Path("config/next.ipxe")
        self.script.write_text("#!ipxe\necho @SERVER@\n")
        self.provider = Path("services/site.py")
        self.provider.write_text("def configure_http(server, config): pass\n")
        firmware = common["machineDefaults"]["firmware"]
        files = [firmware["code"], firmware["template"], "optional/loader.efi", "optional/data.bin"]
        for name in files:
            Path(name).write_bytes(b"fixture\x00" + name.encode())
        self.data = expand(common, {
            "lab": "example",
            "network": {"dhcp": {"bootFiles": {}}},
            "machines": {"C1": {"nic": {"tap": "tap1", "mac": "52:54:00:00:00:01", "ipv4": {"mode": "dhcp"}},
                                "bootOrder": ["uri"], "httpBoot": {"url": "http://192.0.2.1/boot", "ipv4": {"mode": "dhcp"}}}},
            "publish": {"boot": {"prebuiltEfi": "optional/loader.efi"},
                        "next": {"ipxe": str(self.script)},
                        "data.efi": {"file": "optional/data.bin"}},
        })

    def enable_http(self):
        self.data["services"] = {"http": {"provider": str(self.provider), "config": {}}}

    def test_copy_and_rename(self):
        lab = resolve_config(self.data)
        verify_sources(lab)
        publish(lab, Path("www"), Path("."))
        for name in ("boot", "data.efi"):
            self.assertEqual(Path("www", name).read_bytes(), lab.assets[name].source.read_bytes())
        self.assertEqual(Path("www/next").read_text(), "#!ipxe\necho 192.0.2.1\n")
        self.data["publish"]["renamed.cfg"] = self.data["publish"].pop("next")
        self.assertEqual(resolve_config(self.data).assets["renamed.cfg"], lab.assets["next"])
        Path("optional/loader.efi").unlink()
        with self.assertRaisesRegex(ValueError, "找不到"):
            verify_sources(lab)

    def test_file_suffix_never_grants_boot_capability(self):
        machine = self.data["machines"]["C1"]
        machine["httpBoot"]["url"] += ".efi"
        self.data["publish"]["boot.efi"] = {"file": "optional/loader.efi"}
        with self.assertRaisesRegex(ValueError, "EFI"):
            resolve_config(self.data)
        del machine["httpBoot"]
        machine["bootOrder"] = ["pxe"]
        for rule in ({"bootRules": {"pxe": "boot.efi"}}, {"bootFiles": {"C1": {"pxe": "boot.efi"}}}):
            dhcp = self.data["network"]["dhcp"]
            dhcp.pop("bootRules", None)
            dhcp.pop("bootFiles", None)
            dhcp.update(rule)
            with self.assertRaisesRegex(ValueError, "EFI"):
                resolve_config(self.data)
            self.data["publish"]["boot.efi"] = {"prebuiltEfi": "optional/loader.efi"}
            self.assertEqual(resolve_config(self.data).entries["C1"]["pxe"].filename, "boot.efi")
            self.data["publish"]["boot.efi"] = {"file": "optional/loader.efi"}

    def test_invalid_scripts_fail_before_publication(self):
        lab = resolve_config(self.data)
        self.script.write_text("echo bad\n")
        with self.assertRaisesRegex(ValueError, "脚本头"):
            verify_sources(lab)
        self.script.write_text("#!ipxe\necho @UNRESOLVED@\n")
        with self.assertRaisesRegex(ValueError, "@UNRESOLVED@"):
            render_ipxe(lab, lab.assets["next"])
        self.data["publish"]["next"] = {"file": str(self.script)}
        with self.assertRaisesRegex(ValueError, "optional"):
            resolve_config(self.data)

    def test_http_only_and_required_hooks(self):
        self.enable_http()
        lab = resolve_config(self.data)
        self.assertIn("192.0.2.1", render_ipxe(lab, lab.assets["next"]))
        self.data["publish"]["next"]["renderer"] = "service"
        with self.assertRaisesRegex(ValueError, "未实现 render_ipxe"):
            validate(resolve_config(self.data), self.data)
        self.provider.write_text("def render_ipxe(config, template): return template\n")
        with self.assertRaisesRegex(ValueError, "未实现 configure_http"):
            validate(resolve_config(self.data), self.data)

    def test_only_selected_script_uses_renderer_after_server_substitution(self):
        self.enable_http()
        self.data["publish"]["special"] = {"ipxe": str(self.script), "renderer": "service"}
        with self.provider.open("a") as stream:
            stream.write("def render_ipxe(config, template): return template.replace('192.0.2.1', 'custom')\n")
        publish(resolve_config(self.data), Path("www"), Path("."))
        self.assertEqual(Path("www/next").read_text(), "#!ipxe\necho 192.0.2.1\n")
        self.assertEqual(Path("www/special").read_text(), "#!ipxe\necho custom\n")
