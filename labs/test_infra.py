"""在所有实验构建后运行 python3 -B labs/test_infra.py。无需 root、网络或虚拟机。"""
from copy import deepcopy
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest

import yaml

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT / "infra"))

import build
import firmware
import lab
import model


class LabTests(unittest.TestCase):
    def setUp(self):
        self.addCleanup(os.chdir, Path.cwd())

    def open_lab(self, name):
        os.chdir(ROOT / name)
        return model.load()

    def test_all_inputs_and_images(self):
        for path in sorted(ROOT.glob("LAB-*")):
            with self.subTest(lab=path.name):
                cfg = self.open_lab(path.name)
                build.check(cfg, readback=True)
                for name, m in cfg["machines"].items():
                    args = lab.qemu(cfg, name, m["disk"], "vars.fd")
                    self.assertIn("mac=" + m["nic"]["mac"], " ".join(args))
                    self.assertEqual(args[args.index("-m") + 1], str(m["memoryMiB"]))
                    if m["disk"]:
                        self.assertIn("snapshot=on", " ".join(args))

    def test_boot_sources(self):
        cfg = self.open_lab("LAB-02")
        m = cfg["machines"]["C1"]
        self.assertEqual(firmware.boot_order(m, "pxe"), ["pxe", "uri", "http"])
        data = firmware.records(cfg["lab"], m, "pxe")
        self.assertEqual(data["BootOrder"], bytes.fromhex("020100010101"))
        self.assertIn(m["httpBootUrl"].encode(), data["Boot0100"])
        self.assertNotIn(b"http://", data["Boot0101"])
        self.assertIn("two.efi", model.target(cfg, "C1", "http"))
        self.assertIn("two.efi", model.target(cfg, "C1", "pxe"))
        cfg = self.open_lab("LAB-03")
        self.assertIn("serial=DELTA-001", " ".join(lab.qemu(cfg, "C1", None, "vars.fd")))

    def test_static_url_is_local(self):
        cfg = self.open_lab("LAB-04B")
        dhcp = model.dhcp_config(cfg)
        for forbidden in ("dhcp-mac", "dhcp-boot", "HTTPClient", "enable-tftp"):
            self.assertNotIn(forbidden, dhcp)
        for name, role in (("C1", "gamma"), ("C2", "delta")):
            url = model.target(cfg, name, "uri")
            self.assertTrue(url.endswith(f"/{role}/boot.efi"))
            self.assertEqual(cfg["publish"][role + "/boot.efi"], {"grub": f"config/{role}.cfg"})
        self.assertNotEqual(model.digest("build/www/gamma/boot.efi"), model.digest("build/www/delta/boot.efi"))
        # 仅切换 C1 的 URI，其余机器和 DHCP 都应保持不变。
        before = dict(build.boot_images(cfg, Path("build")))
        cfg["machines"]["C1"]["httpBootUrl"] = cfg["machines"]["C2"]["httpBootUrl"]
        model.validate(cfg)
        after = dict(build.boot_images(cfg, Path("build")))
        self.assertEqual([p.name for p in before if before[p] != after[p]], ["C1-uri.fd"])
        self.assertEqual(model.dhcp_config(cfg), dhcp)

    def test_invalid_inputs(self):
        with self.assertRaises(ValueError):
            yaml.load("C1: 1\nC1: 2", Loader=model.Loader)
        cfg = self.open_lab("LAB-04B")
        for path, bad in [
            ("machines.C1.nic.mac", cfg["machines"]["C2"]["nic"]["mac"]),
            ("machines.C1.memoryMib", 512),
            ("machines.C1.httpBootUrl", "http://192.0.2.1/absent.efi"),
            ("machines.C1.disk", "missing"),
            ("machines.C1.bootOrder", ["uri", "uri"]),
            ("storage.esp.endMiB", 50),
            ("storage.disks.recovery.copyOf", "recovery"),
            ("network.dhcp.pool", ["192.0.2.1", "192.0.2.255"]),
        ]:
            with self.subTest(path=path), self.assertRaises(ValueError):
                changed = deepcopy(cfg)
                obj = changed
                *parents, key = path.split(".")
                for parent in parents:
                    obj = obj[parent]
                obj[key] = bad
                model.validate(changed)

    def test_disk_contents(self):
        for lab_name in ("LAB-04", "LAB-04B"):
            s = self.open_lab(lab_name)["storage"]
            for name, spec in s["disks"].items():
                with self.subTest(lab=lab_name, disk=name):
                    path = Path("build/disks") / (name + ".img")
                    self.assertEqual(path.stat().st_size, s["sizeMiB"] * build.MIB)
                    if spec.get("blank"):
                        with path.open("rb") as stream:
                            for block in iter(lambda: stream.read(build.MIB), b""):
                                self.assertEqual(block, bytes(len(block)))
                        continue
                    esp = f"{path}@@{s['esp']['startMiB'] * build.MIB}"
                    listing = subprocess.check_output(["mdir", "-i", esp, "::/"], text=True)
                    self.assertIn(s["esp"]["label"], listing)
                    for sample in s["disks"].values():
                        if "marker" in sample:
                            marker = sample["marker"]
                            self.assertEqual(marker in listing, spec.get("marker") == marker)
                    subprocess.run(["mdir", "-i", esp, "::" + s["esp"]["loader"]],
                                   check=True, stdout=subprocess.DEVNULL)
                    state = s["disks"][spec.get("copyOf", name)]
                    system = s["system"]
                    with TemporaryDirectory() as tmp:
                        fs = Path(tmp) / "system"
                        with path.open("rb") as src, fs.open("wb") as dst:
                            src.seek(system["startMiB"] * build.MIB)
                            for _ in range(system["endMiB"] - system["startMiB"]):
                                dst.write(src.read(build.MIB))
                        actual = subprocess.check_output(
                            ["debugfs", "-R", "cat " + system["stateFile"], fs],
                            stderr=subprocess.DEVNULL, text=True).splitlines()
                    for key, field in (("device_role", "role"), ("installed_version", "version"),
                                       ("install_status", "status")):
                        self.assertIn(key + "=" + state[field], actual)


if __name__ == "__main__":
    unittest.main(verbosity=2)
