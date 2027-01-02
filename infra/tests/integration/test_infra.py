"""在所有实验构建后运行 python3 -B infra/tests/integration/test_infra.py。无需 root、网络或虚拟机。"""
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

ROOT = Path(__file__).resolve().parents[3]
LABS = ROOT / "labs"
sys.path.insert(0, str(ROOT / "infra" / "src"))

from orchestration import build
from providers import firmware
from providers import qemu
from providers.network import dhcp_config, render_dhcp
from config import model
from providers import service


class LabTests(unittest.TestCase):
    def setUp(self):
        self.addCleanup(os.chdir, Path.cwd())

    def open_lab(self, name):
        os.chdir(LABS / name)
        data, lab = model.declaration()
        service.validate(lab, data)
        model.verify_sources(lab)
        return data, lab

    def test_all_inputs_and_images(self):
        for path in sorted(LABS.glob("LAB-*")):
            with self.subTest(lab=path.name):
                cfg, lab = self.open_lab(path.name)
                build.check(lab, readback=True)
                preview = subprocess.check_output(["bash", "lab.sh", "plan", "--resolved"])
                self.assertEqual(preview, Path("build/resolved.yaml").read_bytes())
                self.assertEqual(yaml.safe_load(preview), cfg)
                for name, m in cfg["machines"].items():
                    args = qemu.command(lab.spec, lab.selection(name), "vars.fd")
                    self.assertIn("mac=" + m["nic"]["mac"], " ".join(args))
                    self.assertEqual(args[args.index("-m") + 1], str(m["memoryMiB"]))
                    if m["disk"]:
                        self.assertIn("snapshot=on", " ".join(args))

    def test_boot_sources(self):
        cfg, lab = self.open_lab("LAB-02")
        m = lab.spec.machines["C1"]
        self.assertEqual(lab.selection("C1", "pxe").order, ["pxe", "uri", "http"])
        data = {v.name: v.data for v in firmware.records(cfg["lab"], m, "pxe")}
        self.assertEqual(data["BootOrder"], bytes.fromhex("020100010101"))
        self.assertIn(m.httpBoot.url.encode(), data["Boot0100"])
        self.assertNotIn(b"http://", data["Boot0101"])
        self.assertEqual(lab.entries["C1"]["http"].url, "http://192.0.2.1/http.efi")
        self.assertEqual(lab.entries["C1"]["pxe"].url, "tftp://192.0.2.1/pxe.efi")
        _, lab = self.open_lab("LAB-03")
        self.assertIn("serial=DELTA-001", " ".join(qemu.command(lab.spec, lab.selection("C1"), "vars.fd")))

    def test_lab_02_c2_fallback_configuration(self):
        cfg, lab = self.open_lab("LAB-02")
        machine = lab.spec.machines["C2"]
        selected = lab.selection("C2")
        self.assertEqual(selected.order, ["uri", "http", "pxe"])
        self.assertEqual([lab.entries["C2"][mode].filename for mode in selected.order],
                         ["uri-failed.efi", "http.efi", "pxe.efi"])
        data = {v.name: v.data for v in firmware.records(cfg["lab"], machine, selected.order[0])}
        self.assertEqual(data["BootOrder"], bytes.fromhex("000101010201"))
        self.assertIn(b"/uri-failed.efi", data["Boot0100"])
        self.assertNotIn(b"http://", data["Boot0101"])
        self.assertIn("dhcp-boot=tag:web,tag:mac-525400420002,http://192.0.2.1/http.efi",
                      dhcp_config(lab).splitlines())

    def test_mixed_boot(self):
        cfg, lab = self.open_lab("LAB-05")
        lines = dhcp_config(lab).splitlines()
        self.assertFalse(any("dhcp-mac" in line or "tag:C" in line for line in lines))
        self.assertIn("dhcp-userclass=set:ipxe,iPXE", lines)
        self.assertIn("dhcp-vendorclass=set:pxe,PXEClient", lines)
        self.assertIn("dhcp-match=set:x64,option:client-arch,7", lines)
        self.assertNotIn("dhcp-match=set:x64,option:client-arch,9", lines)
        self.assertEqual([line for line in lines if line.startswith("dhcp-boot=")], [
            "dhcp-boot=tag:ipxe,http://192.0.2.1/entry.ipxe",
            "dhcp-boot=tag:pxe,tag:x64,tag:!ipxe,snponly.efi,,192.0.2.1"])
        self.assertEqual(dhcp_config(lab), render_dhcp(lab.network, {}))
        mixed = deepcopy(cfg)
        mixed["network"]["dhcp"]["bootFiles"] = {}
        with self.assertRaises(ValueError):
            model.validate(mixed)
        bios = " ".join(qemu.command(lab.spec, lab.selection("C2"), None))
        self.assertNotIn("pflash", bios)
        self.assertIn("-boot order=n ", bios)
        self.assertEqual(Path("build/vars/C2-sercon.bin").read_bytes(),
                         cfg["machines"]["C2"]["firmware"]["serialPort"].to_bytes(2, "little"))
        self.assertIn("pxe-virtio.rom,disable-legacy=on", bios)
        self.assertIn("romfile=,", " ".join(qemu.command(lab.spec, lab.selection("C3"), "vars.fd")))
        self.assertEqual({path.name for path, _, _ in build.boot_images(lab, Path("build"))},
                         {"C1-uri.fd", "C3-pxe.fd"})

    def test_lab_06_deployment_decision(self):
        cfg, lab = self.open_lab("LAB-06")
        self.assertEqual([line for line in dhcp_config(lab).splitlines() if line.startswith("dhcp-boot=")], [
            "dhcp-boot=tag:ipxe,tag:x64,http://192.0.2.1/preboot.efi",
            "dhcp-boot=tag:pxe,tag:x64,tag:!ipxe,snponly.efi,,192.0.2.1"])
        state = yaml.safe_load(Path("deployment-manifest.yaml").read_text())
        http = cfg["services"]["http"]
        module = service.provider(http["provider"])
        handler = module["DeploymentRequestHandler"]
        with TemporaryDirectory() as folder, ThreadingHTTPServer(("127.0.0.1", 0), handler) as server:
            os.chdir(folder)
            module["configure_http"](server, http["config"])
            worker = Thread(target=server.serve_forever)
            worker.start()

            def request(path, method="GET", expected=200):
                conn = HTTPConnection(*server.server_address, timeout=3)
                try:
                    conn.request(method, path)
                    response = conn.getresponse()
                    self.assertEqual(response.status, expected)
                    return response.getheader("Content-Length"), response.read().decode()
                finally:
                    conn.close()

            try:
                manifest = Path("deployment-manifest.yaml")
                groups = state["productAssignments"]
                manifest.write_text(yaml.safe_dump(state))
                discovery = "/api/product-discovery/GAMMA-001"
                length, body = request(discovery)
                self.assertEqual(request(discovery, "HEAD"), (length, ""))
                self.assertEqual(body, "set product=gamma\n")
                self.assertIn("UNKNOWN_DEVICE", request("/api/product-discovery/UNKNOWN")[1])
                def gamma_report(disk):
                    record = cfg["storage"]["disks"][disk]["grubEnv"]
                    return (f"/api/deployment-decision/GAMMA-001/gamma/{record['device_role']}/"
                            f"{record['installed_version']}/{record['install_status']}/present")

                uninstalled = gamma_report(cfg["machines"]["C1"]["disk"])
                installed = gamma_report("gamma-v1")
                _, body = request(uninstalled)
                self.assertIn("set desired_version=1.0.0", body)
                self.assertIn("set action=INSTALL", body)
                self.assertIn("set image=/images/gamma-1.0.0.img", body)
                self.assertIn("set action=STOP", request(uninstalled.replace("001", "002"))[1])
                self.assertIn("set action=STOP", request(uninstalled.replace("uninstalled", "complete"))[1])
                self.assertIn("set action=LOCAL", request(installed)[1])
                state["desiredVersions"]["gamma"] = "2.0.0"
                manifest.write_text(yaml.safe_dump(state))
                self.assertIn("set action=INSTALL", request(uninstalled)[1])
                _, body = request(installed)
                self.assertIn("set action=UPDATE", body)
                self.assertIn("set image=/images/gamma-2.0.0.img", body)

                groups["delta"].append("GAMMA-001")
                manifest.write_text(yaml.safe_dump(state))
                request(discovery, expected=503)
                groups["gamma"].clear()
                manifest.write_text(yaml.safe_dump(state))
                self.assertEqual(request(discovery)[1], "set product=delta\n")
                self.assertIn("ASSIGNMENT_CHANGED", request(installed)[1])
                self.assertIn("PRODUCT_MISMATCH", request(installed.replace("/gamma/gamma/", "/delta/gamma/"))[1])
                report = "/api/deployment-decision/DELTA-002/delta/delta/3.0.0/complete/present"
                length, body = request(report)
                self.assertEqual(request(report, "HEAD"), (length, ""))
                self.assertIn("set action=LOCAL", body)
                state["desiredVersions"]["delta"] = "3.1.0"
                manifest.write_text(yaml.safe_dump(state))
                _, body = request(report)
                self.assertIn("set action=UPDATE", body)
                self.assertIn("set image=/images/delta-3.1.0.img", body)
                self.assertIn("set action=STOP", request(report.replace("present", "missing"))[1])
                state["desiredVersions"]["delta"] = "4.0.0"
                manifest.write_text(yaml.safe_dump(state))
                request(report, expected=503)
            finally:
                server.shutdown()
                worker.join()
                os.chdir(LABS)

    def test_registration(self):
        cfg, _ = self.open_lab("LAB-05")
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
        cfg, lab = self.open_lab("LAB-04B")
        dhcp = dhcp_config(lab)
        for forbidden in ("dhcp-mac", "dhcp-boot", "HTTPClient", "enable-tftp"):
            self.assertNotIn(forbidden, dhcp)
        for name, role in (("C1", "gamma"), ("C2", "delta")):
            url = lab.entries[name]["uri"].url
            self.assertTrue(url.endswith(f"/{role}/boot.efi"))
            self.assertEqual(cfg["publish"][role + "/boot.efi"]["grub"], f"config/{role}.cfg")
            self.assertIn("loadenv", lab.assets[role + "/boot.efi"].modules)
        self.assertNotEqual(model.digest("build/www/gamma/boot.efi"), model.digest("build/www/delta/boot.efi"))
        # 仅切换 C1 的 URI，其余机器和 DHCP 都应保持不变。
        before = {p: records for p, _, records in build.boot_images(lab, Path("build"))}
        cfg["machines"]["C1"]["httpBoot"]["url"] = cfg["machines"]["C2"]["httpBoot"]["url"]
        lab = model.validate(cfg)
        after = {p: records for p, _, records in build.boot_images(lab, Path("build"))}
        self.assertEqual([p.name for p in before if before[p] != after[p]], ["C1-uri.fd"])
        self.assertEqual(dhcp_config(lab), dhcp)

    def test_invalid_inputs(self):
        with self.assertRaises(ValueError):
            yaml.load("C1: 1\nC1: 2", Loader=model.Loader)
        cfg, _ = self.open_lab("LAB-04B")
        for path, bad in [
            ("machines.C1.nic.mac", cfg["machines"]["C2"]["nic"]["mac"]),
            ("machines.C1.memoryMib", 512),
            ("machines.C1.httpBoot.url", "http://192.0.2.1/absent.efi"),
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
            s = self.open_lab(lab_name)[0]["storage"]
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
                    expected_files = spec.get("espFiles", {})
                    for filename in {f for sample in s["disks"].values() for f in sample.get("espFiles", {})}:
                        result = subprocess.run(["mtype", "-i", esp, "::/" + filename], capture_output=True)
                        self.assertEqual(result.returncode == 0, filename in expected_files, filename)
                        if filename in expected_files:
                            self.assertEqual(result.stdout, expected_files[filename].encode("utf-8"))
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
                    entries = [line for line in actual if not line.startswith("#") and "=" in line]
                    self.assertCountEqual(entries, [f"{k}={v}" for k, v in state["grubEnv"].items()])


if __name__ == "__main__":
    unittest.main(verbosity=2)
