"""在所有实验构建后运行 python3 -B labs/test_infra.py。无需 root、网络或虚拟机。"""
from copy import deepcopy
from http.client import HTTPConnection
from http.server import ThreadingHTTPServer
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
from threading import Thread
import unittest

import yaml

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT / "infra"))

import build
import firmware
import lab
import model
import service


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
                preview = subprocess.check_output(["bash", "lab.sh", "plan", "--resolved"])
                self.assertEqual(preview, Path("build/resolved.yaml").read_bytes())
                self.assertEqual(yaml.safe_load(preview), cfg)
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

    def test_mixed_boot(self):
        cfg = self.open_lab("LAB-05")
        lines = model.dhcp_config(cfg).splitlines()
        self.assertFalse(any("dhcp-mac" in line or "tag:C" in line for line in lines))
        self.assertIn("dhcp-userclass=set:ipxe,iPXE", lines)
        self.assertIn("dhcp-vendorclass=set:pxe,PXEClient", lines)
        self.assertIn("dhcp-match=set:x64,option:client-arch,7", lines)
        self.assertNotIn("dhcp-match=set:x64,option:client-arch,9", lines)
        self.assertEqual([line for line in lines if line.startswith("dhcp-boot=")], [
            "dhcp-boot=tag:ipxe,http://192.0.2.1/entry.ipxe",
            "dhcp-boot=tag:pxe,tag:x64,tag:!ipxe,snponly.efi,,192.0.2.1"])
        self.assertEqual(model.dhcp_config(cfg), model.dhcp_config({"network": cfg["network"]}))
        mixed = deepcopy(cfg)
        mixed["network"]["dhcp"]["bootFiles"] = {}
        with self.assertRaises(ValueError):
            model.validate(mixed)
        bios = " ".join(lab.qemu(cfg, "C2", None, None))
        self.assertNotIn("pflash", bios)
        self.assertIn("-boot order=n ", bios)
        self.assertEqual(Path("build/vars/C2-sercon.bin").read_bytes(),
                         cfg["machines"]["C2"]["firmware"]["serialPort"].to_bytes(2, "little"))
        self.assertIn("pxe-virtio.rom,disable-legacy=on", bios)
        self.assertIn("romfile=,", " ".join(lab.qemu(cfg, "C3", None, "vars.fd")))
        self.assertEqual({path.name for path, _, _ in build.boot_images(cfg, Path("build"))},
                         {"C1-uri.fd", "C3-pxe.fd"})

    def test_registration(self):
        cfg = self.open_lab("LAB-05")
        clients = {m["nic"]["mac"]: (m["smbios"]["product"], m["smbios"]["serial"])
                   for m in cfg["machines"].values() if "smbios" in m}
        mac = cfg["machines"]["C2"]["nic"]["mac"]
        http = cfg["services"]["http"]
        module = service.provider(http["provider"])
        policy = module["policy"](http["config"])
        rendered = (Path("build/www") / policy.initialScript).read_text()
        for product, assignment in policy.products.items():
            self.assertIn(f"iseq ${{product}} {product} && set role {assignment.role} && goto register", rendered)
        with ThreadingHTTPServer(("127.0.0.1", 0), module["Handler"]) as server:
            module["configure_http"](server, http["config"])
            worker = Thread(target=server.serve_forever)
            worker.start()

            def request(path, status=200, method="GET", source="127.0.0.1"):
                conn = HTTPConnection(*server.server_address, timeout=3, source_address=(source, 0))
                try:
                    conn.request(method, path)
                    response = conn.getresponse()
                    self.assertEqual(response.status, status)
                    return response.read().decode()
                finally:
                    conn.close()

            try:
                self.assertEqual(request("/default.ipxe"), rendered)
                maintenance = f"/maintenance/{mac}"
                request(maintenance, 404, "POST")
                request("/maintenance/invalid", 400, "POST")
                for address, (product, serial) in clients.items():
                    identity = f"{address}/{product}/{serial}"
                    role = product.lower()
                    self.assertIn("/default.ipxe", request("/lookup/" + identity))
                    self.assertIn(f"/{role}.ipxe", request(f"/register/{identity}/{role}"))
                    self.assertIn(f"/{role}.ipxe", request("/lookup/" + identity))
                request(f"/lookup/{mac}/Delta/GAMMA-002", 403)
                request(f"/lookup/{mac}/Gamma/WRONG", 403)
                request(f"/register/{mac}/Gamma/GAMMA-002/delta", 403)
                request(maintenance, 403, "POST", "127.0.0.2")
                self.assertIn("/gamma.ipxe", request(f"/lookup/{mac}/Gamma/GAMMA-002"))
                subprocess.run([sys.executable, "-B", service.__file__, http["provider"], "command",
                                *map(str, server.server_address), "maintenance", "--mac", mac], check=True)
                self.assertIn("/maintenance.ipxe", request(f"/register/{mac}/Gamma/GAMMA-002/gamma"))
                self.assertIn("/maintenance.ipxe", request(f"/lookup/{mac}/Gamma/GAMMA-002"))
                self.assertIn("/delta.ipxe", request("/lookup/52:54:00:42:00:03/Delta/DELTA-003"))
                module["configure_http"](server, http["config"])
                request(f"/register/{mac}/Unknown/TEST/unknown", 403)
                self.assertIn("/default.ipxe", request(f"/lookup/{mac}/Gamma/GAMMA-002"))
                self.assertIn("/delta.ipxe", request(f"/register/{mac}/Delta/TEST/delta"))
                module["configure_http"](server, {
                    "initialScript": "first.ipxe", "maintenanceScript": "repair.ipxe",
                    "products": {"Omega": {"role": "worker", "script": "new/os.ipxe"}},
                })
                self.assertIn("/first.ipxe", request(f"/lookup/{mac}/Omega/TEST"))
                request(f"/register/{mac}/Omega/TEST/omega", 403)
                self.assertIn("/new/os.ipxe", request(f"/register/{mac}/Omega/TEST/worker"))
                request(maintenance, 204, "POST")
                self.assertIn("/repair.ipxe", request(f"/lookup/{mac}/Omega/TEST"))
            finally:
                server.shutdown()
                worker.join()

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
        before = {p: records for p, _, records in build.boot_images(cfg, Path("build"))}
        cfg["machines"]["C1"]["httpBootUrl"] = cfg["machines"]["C2"]["httpBootUrl"]
        model.validate(cfg)
        after = {p: records for p, _, records in build.boot_images(cfg, Path("build"))}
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
