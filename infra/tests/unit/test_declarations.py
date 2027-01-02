"""在 infra 中运行 PYTHONPATH=src python3 -B -m unittest discover -s tests/unit。无需构建或 root。"""
from pathlib import Path
import shutil
from tempfile import TemporaryDirectory
import unittest

import yaml

from config.declarations import CloneDisk, GrubDisk, Lab, Storage
from config.model import expand, read_yaml, resolve_config
from providers.network import dhcp_config
from providers.qemu import command
from providers.service import hook, validate
from config.resolve import boot_ids, disk_images, resolve
from config.schema import Loader, bind

LABS = Path(__file__).resolve().parents[3] / "labs"


def declaration(name):
    return read_yaml(LABS / name / "lab.yaml")


def checked_lab(data, root):
    lab = resolve_config(data)
    validate(lab, data, root)
    return lab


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
        original = defaults["machineDefaults"]["firmware"]["template"]
        data["machines"]["C2"]["firmware"]["template"] = "firmware/other.fd"
        self.assertEqual(data["machines"]["C1"]["firmware"]["template"], original)
        self.assertEqual(defaults["machineDefaults"]["firmware"]["template"], original)

    def test_firmware_switch_drops_old_fields(self):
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
        self.assertIsInstance(image.base, GrubDisk)
        self.assertEqual(image.base.grubEnv["installed_version"], "1.0.0")
        self.assertEqual(image.esp_files, {"recovery.flag": "recovery.flag\n"})

    def test_disk_content_constraints(self):
        storage = declaration("LAB-04B")["storage"]
        disks = storage["disks"]
        for recipe in (
            {"grubEnv": {}}, {"grubEnv": {"bad=key": "a"}}, {"grubEnv": {"key": "a\nb"}},
            {"copyOf": "empty", "espFiles": {}}, {"copyOf": "factory-reset", "espFiles": {}},
            {"copyOf": "current", "espFiles": {"a": "", "A": ""}},
            {"copyOf": "current", "espFiles": {"../outside": ""}},
            {"copyOf": "current", "espFiles": {"efi": ""}},
        ):
            with self.subTest(recipe=recipe), self.assertRaises(ValueError):
                disks["recovery"] = recipe
                disk_images(bind(Storage, storage))
        disks["recovery"] = {"copyOf": "current", "espFiles": {}}
        self.assertEqual(disk_images(bind(Storage, storage))["recovery"].esp_files, {})
        for path in ("relative", "/../file", "/etc/../../file", "//file"):
            with self.subTest(path=path), self.assertRaisesRegex(ValueError, "stateFile"):
                storage["system"]["stateFile"] = path
                bind(Storage, storage)

    def test_custom_disk_content(self):
        storage = declaration("LAB-04")["storage"]
        storage["esp"]["label"] = "BOOT"
        storage["system"].update(label="DATA", stateFile="/config/build.env")
        storage["disks"] = {
            "copy": {"copyOf": "base", "espFiles": {"note.txt": "ok", "region": "north\n"}},
            "base": {"grubEnv": {"build_id": "v3"}},
        }
        copy = disk_images(bind(Storage, storage))["copy"]
        self.assertEqual(copy.base.grubEnv, {"build_id": "v3"})
        self.assertEqual(copy.esp_files, {"note.txt": "ok", "region": "north\n"})

    def test_publish_interpretation(self):
        lab = resolve(bind(Lab, declaration("LAB-04")))
        self.assertTrue(lab.assets["grub.cfg"].requires_grub)
        self.assertEqual(lab.assets["grubx64.efi"].kind, "grub")
        mixed = resolve(bind(Lab, declaration("LAB-05")))
        self.assertEqual(mixed.assets["snponly.efi"].kind, "prebuiltEfi")
        self.assertTrue(mixed.assets["snponly.efi"].copy_verbatim)
        self.assertEqual(mixed.assets["entry.ipxe"].kind, "ipxe")
        self.assertFalse(mixed.assets["entry.ipxe"].requires_grub)

    def test_boot_targets_and_overrides(self):
        lab = resolve(bind(Lab, declaration("LAB-02")))
        self.assertIn("enable-tftp", dhcp_config(lab.network))
        selected = lab.selection("C1", "pxe")
        self.assertEqual(selected.order, ["pxe", "http-uri", "http-dhcp"])
        self.assertIsNone(selected.disk)
        machine = lab.spec.machines["C1"]
        self.assertEqual(boot_ids(machine)["pxe"], 0x102)
        self.assertEqual(machine.httpBoot.url, "http://192.0.2.1/uri.efi")
        with self.assertRaises(ValueError):
            lab.selection("C1", None, "missing")

    def test_dhcp_without_boot_files(self):
        lab = resolve(bind(Lab, declaration("LAB-04B")))
        self.assertIn("enable-tftp", dhcp_config(lab.network))
        self.assertNotIn("dhcp-boot", dhcp_config(lab.network))

    def test_ipv4_requires_explicit_mode_and_matching_parameters(self):
        for owner in ("nic", "httpBoot"):
            for invalid in (None, {}, {"mode": "static"}, {"mode": "static", "address": "192.0.2.21/24"},
                            {"mode": "dhcp", "address": "192.0.2.21/24", "gateway": "192.0.2.1"}):
                data = declaration("LAB-01")
                target = data["machines"]["C1"][owner]
                if invalid is None:
                    del target["ipv4"]
                else:
                    target["ipv4"] = invalid
                with self.subTest(owner=owner, invalid=invalid), self.assertRaisesRegex(ValueError, owner):
                    resolve_config(data)

    def test_uri_static_ipv4_requires_uri_and_valid_network_parameters(self):
        data = declaration("LAB-05")
        data["machines"]["C3"]["httpBoot"] = data["machines"]["C1"]["httpBoot"]
        with self.assertRaisesRegex(ValueError, r"machines\.C3\.httpBoot.*uri"):
            resolve_config(data)
        for key, value in (("address", "192.0.2.12/24"), ("address", "192.0.2.150/24"),
                           ("gateway", "192.0.3.1")):
            data = declaration("LAB-01")
            config = dict(mode="static", address="192.0.2.22/24", gateway="192.0.2.1")
            config[key] = value
            data["machines"]["C1"]["httpBoot"]["ipv4"] = config
            with self.subTest(value=value), self.assertRaisesRegex(
                    ValueError, rf"machines\.C1\.httpBoot\.ipv4\.{key}"):
                resolve_config(data)

    def test_static_nic_requires_ovmf_but_not_uri(self):
        data = declaration("LAB-05")
        data["machines"]["C3"]["nic"].update(
            ipv4=dict(mode="static", address="192.0.2.23/24", gateway="192.0.2.1"))
        resolve_config(data)
        data["machines"]["C2"]["nic"].update(
            ipv4=dict(mode="static", address="192.0.2.22/24", gateway="192.0.2.1"))
        with self.assertRaisesRegex(ValueError, r"machines\.C2\.nic\.ipv4.*OVMF"):
            resolve_config(data)

    def test_static_ipv4_rejects_conflicting_or_unsupported_configuration(self):
        bad_addresses = ["192.0.2.1/24", "192.0.2.101/24", "192.0.2.255/24",
                         "192.0.3.13/24", "192.0.2.13/25"]
        for address in bad_addresses:
            with self.subTest(address=address), self.assertRaises(ValueError):
                data = declaration("LAB-01")
                data["machines"]["C3"]["nic"]["ipv4"]["address"] = address
                resolve(bind(Lab, data))
        data = declaration("LAB-01")
        data["machines"]["C3"]["nic"]["ipv4"]["gateway"] = "192.0.3.1"
        with self.assertRaisesRegex(ValueError, "网关"):
            resolve(bind(Lab, data))
        data = declaration("LAB-01")
        data["machines"]["C3"]["nic"]["ipv4"]["mode"] = "dhcp"
        with self.assertRaisesRegex(ValueError, r"nic\.ipv4\.mode"):
            resolve(bind(Lab, data))
        data = declaration("LAB-01")
        data["machines"]["C2"]["nic"].update(data["machines"]["C3"]["nic"])
        data["machines"]["C2"]["nic"].update(tap="tap2", mac="52:54:00:42:00:02")
        with self.assertRaisesRegex(ValueError, "冲突"):
            resolve(bind(Lab, data))

    def test_static_errors_identify_machine_and_field(self):
        for key, value in (("address", "invalid"), ("gateway", "invalid"),
                           ("gateway", "192.0.2.13"), ("address", "192.0.2.150/24")):
            data = declaration("LAB-01")
            data["machines"]["C3"]["nic"]["ipv4"][key] = value
            with self.subTest(field=key, value=value), self.assertRaisesRegex(
                    ValueError, rf"machines\.C3\.nic\.ipv4\.{key}"):
                resolve(bind(Lab, data))

    def test_dhcp_targets_are_independent_of_publication(self):
        data = declaration("LAB-04")
        original = resolve(bind(Lab, data))
        for filename in ("grub.cfg", "missing.efi"):
            with self.subTest(filename=filename):
                data["network"]["dhcp"]["bootRules"][0]["file"] = f"http://192.0.2.1/{filename}"
                lab = resolve(bind(Lab, data))
                self.assertEqual(lab.assets, original.assets)
                self.assertIn(f"dhcp-boot=tag:web,http://192.0.2.1/{filename}",
                              dhcp_config(lab.network).splitlines())

    def test_explicit_boot_targets(self):
        data = declaration("LAB-02")
        web, pxe = data["network"]["dhcp"]["bootRules"]
        web["file"] = "http://192.0.2.99:8080/path/missing.efi"
        pxe["serverAddress"] = "192.0.2.77"
        lines = dhcp_config(resolve(bind(Lab, data)).network).splitlines()
        self.assertIn("dhcp-boot=tag:web,http://192.0.2.99:8080/path/missing.efi", lines)
        self.assertIn("dhcp-boot=tag:pxe,pxe.efi,,192.0.2.77", lines)
        del pxe["serverAddress"]
        self.assertIn("dhcp-boot=tag:pxe,pxe.efi", dhcp_config(resolve(bind(Lab, data)).network).splitlines())
        web["mode"] = "http"
        with self.assertRaisesRegex(ValueError, "mode"):
            resolve(bind(Lab, data))

    def test_capability_dispatch(self):
        data = declaration("LAB-05")
        data["network"]["httpPort"] = 8080
        data["machines"]["C1"]["httpBoot"]["url"] = "http://192.0.2.1:8080/one.efi"
        lab = resolve(bind(Lab, data))
        self.assertEqual(lab.selection("C2").order, [])
        with self.assertRaisesRegex(ValueError, "--boot"):
            lab.selection("C2", "pxe")
        self.assertEqual(lab.selection("C3").order, ["pxe"])
        self.assertIn("dhcp-boot=tag:ipxe,http://192.0.2.1/entry.ipxe", dhcp_config(lab.network))
        for name in ("C1", "C999"):
            with self.assertRaises(ValueError):
                lab.selection(name, "ipxe")

    def test_registry_requires_identity_and_scripts(self):
        data = declaration("LAB-05")
        del data["machines"]["C2"]["smbios"]
        with self.assertRaisesRegex(ValueError, "SMBIOS"):
            checked_lab(data, LABS / "LAB-05")
        data = declaration("LAB-05")
        del data["publish"]["maintenance.ipxe"]
        with self.assertRaisesRegex(ValueError, "maintenance.ipxe"):
            checked_lab(data, LABS / "LAB-05")

    def test_http_provider_is_local_and_optional(self):
        data = declaration("LAB-05")
        http = data["services"]["http"]
        http["provider"] = "../other.py"
        with self.assertRaisesRegex(ValueError, "provider"):
            checked_lab(data, LABS / "LAB-05")
        http["provider"] = "services/missing.py"
        with self.assertRaisesRegex(ValueError, "missing.py"):
            checked_lab(data, LABS / "LAB-05")
        del data["services"]
        with self.assertRaisesRegex(ValueError, "renderer"):
            resolve_config(data)
        del data["publish"]["default.ipxe"]["renderer"]
        self.assertIsNone(resolve_config(data).spec.services)

    def test_bios_cannot_use_uefi_entry(self):
        data = declaration("LAB-05")
        for order in (["pxe"], ["http-dhcp"], []):
            data["machines"]["C2"]["bootOrder"] = order
            with self.assertRaisesRegex(ValueError, "C2.bootOrder"):
                resolve(bind(Lab, data))

    def test_ovmf_requires_boot_order(self):
        data = declaration("LAB-02")
        del data["machines"]["C1"]["bootOrder"]
        with self.assertRaisesRegex(ValueError, "C1.bootOrder"):
            resolve(bind(Lab, data))

    def test_bios_options_are_independent(self):
        data = declaration("LAB-05")
        cfg = resolve(bind(Lab, data))
        bios = command(cfg.spec, cfg.selection("C2"), None)
        self.assertIn("name=etc/sercon-port,file=build/vars/C2-sercon.bin", bios)
        self.assertEqual(bios[bios.index("-boot") + 1], "order=n")
        uefi = command(cfg.spec, cfg.selection("C1"), "vars.fd")
        machine = data["machines"]["C2"]
        machine["firmware"].update(serialPort=None, menu="enabled", menuTimeoutMs=5000,
                                   bootDevices=["disk", "network"])
        machine["nic"]["disableLegacy"] = False
        machine["platform"] = {"reboot": True, "accelerator": "tcg", "cpu": "max"}
        cfg = resolve(bind(Lab, data))
        changed = command(cfg.spec, cfg.selection("C2"), None)
        self.assertIn("order=cn,menu=on,splash-time=5000", changed)
        self.assertIn("q35,accel=tcg", changed)
        self.assertIn("disable-legacy=off", " ".join(changed))
        self.assertNotIn("-fw_cfg", changed)
        self.assertNotIn("-no-reboot", changed)
        self.assertEqual(command(cfg.spec, cfg.selection("C1"), "vars.fd"), uefi)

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
            checked_lab(data, LABS / "LAB-05")
        policy = data["services"]["http"]["config"]
        del policy["products"]["Gamma"]
        policy["products"]["Omega"] = {"role": "worker", "script": "new/os.ipxe"}
        policy["initialScript"] = "first.ipxe"
        policy["maintenanceScript"] = "repair.ipxe"
        for old, new in (("gamma.ipxe", "new/os.ipxe"), ("default.ipxe", "first.ipxe"),
                         ("maintenance.ipxe", "repair.ipxe")):
            data["publish"][new] = data["publish"].pop(old)
        lab = checked_lab(data, LABS / "LAB-05")
        template = LABS / "LAB-05" / lab.assets["first.ipxe"].source
        rendered = hook(lab.spec, "render_ipxe", {"template": template.read_text()}, LABS / "LAB-05")
        self.assertIn("Omega && set role worker", rendered)
        self.assertNotIn("Gamma", rendered)

    def test_capability_tags_and_files_are_declared(self):
        data = declaration("LAB-05")
        dhcp = data["network"]["dhcp"]
        dhcp["matches"] = {"stage2": {"userClass": "Custom"}, "efi": {"clientArch": 9}}
        dhcp["bootRules"] = [
            {"tags": ["efi", "!stage2"], "serverAddress": "192.0.2.1", "file": "one.efi"},
            {"tags": ["stage2"], "file": "http://192.0.2.1/default.ipxe"},
        ]
        lab = resolve(bind(Lab, data))
        lines = dhcp_config(lab.network).splitlines()
        self.assertIn("dhcp-userclass=set:stage2,Custom", lines)
        self.assertIn("dhcp-match=set:efi,option:client-arch,9", lines)
        self.assertEqual([line for line in lines if line.startswith("dhcp-boot=")], [
            "dhcp-boot=tag:efi,tag:!stage2,one.efi,,192.0.2.1",
            "dhcp-boot=tag:stage2,http://192.0.2.1/default.ipxe"])
        del dhcp["bootRules"][0]
        lab = resolve(bind(Lab, data))
        self.assertIn("enable-tftp", dhcp_config(lab.network))
        self.assertIn("client-arch", dhcp_config(lab.network))

    def test_mac_tags_and_options(self):
        data = declaration("LAB-03")
        dhcp = data["network"]["dhcp"]
        dhcp.update(noOverride=False, logDhcp=False, suppressOptions=[6])
        dhcp["matches"] = {"desk": {"mac": "52:54:00:42:00:01"},
                           "custom": {"vendorClass": "Boot", "forceOptions": {60: "Custom"}}}
        dhcp["bootRules"][0]["tags"] = ["custom", "desk"]
        lines = dhcp_config(resolve(bind(Lab, data)).network).splitlines()
        self.assertIn("dhcp-mac=set:desk,52:54:00:42:00:01", lines)
        self.assertIn("dhcp-vendorclass=set:custom,Boot", lines)
        self.assertIn("dhcp-option-force=tag:custom,60,Custom", lines)
        self.assertIn("dhcp-boot=tag:custom,tag:desk,http://192.0.2.1/gamma.efi", lines)
        self.assertNotIn("dhcp-no-override", lines)
        self.assertNotIn("dhcp-option=3", lines)
        self.assertNotIn("log-dhcp", lines)
        dhcp["matches"]["desk"]["mac"] = "invalid"
        with self.assertRaisesRegex(ValueError, "mac"):
            resolve(bind(Lab, data))

    def test_client_and_server_mac_are_independent(self):
        data = declaration("LAB-03")
        dhcp = data["network"]["dhcp"]
        dhcp["matches"]["desk"] = {"mac": "52:54:00:42:00:01"}
        dhcp["bootRules"][0]["tags"].append("desk")
        original = resolve_config(data)
        data["machines"]["C1"]["nic"]["mac"] = "52:54:00:42:00:99"
        changed = resolve_config(data)
        self.assertEqual(dhcp_config(original.network), dhcp_config(changed.network))
        self.assertNotEqual(original.spec.machines, changed.spec.machines)

        dhcp["matches"]["desk"]["mac"] = "52:54:00:42:00:55"
        remote = resolve_config(data)
        self.assertIn("dhcp-mac=set:desk,52:54:00:42:00:55", dhcp_config(remote.network))
        self.assertEqual(command(changed.spec, changed.selection("C1"), "vars.fd"),
                         command(remote.spec, remote.selection("C1"), "vars.fd"))

    def test_two_http_rules_can_target_different_files(self):
        data = declaration("LAB-02")
        dhcp = data["network"]["dhcp"]
        dhcp["matches"]["first"] = {"mac": "52:54:00:42:00:01"}
        dhcp["matches"]["second"] = {"mac": "52:54:00:42:00:02"}
        dhcp["bootRules"] = [
            {"tags": ["web", "first"], "file": "http://192.0.2.1/http.efi"},
            {"tags": ["web", "second"], "file": "http://192.0.2.1/uri.efi"},
        ]
        lab = resolve_config(data)
        lines = dhcp_config(lab.network).splitlines()
        self.assertIn("dhcp-boot=tag:web,tag:first,http://192.0.2.1/http.efi", lines)
        self.assertIn("dhcp-boot=tag:web,tag:second,http://192.0.2.1/uri.efi", lines)
        self.assertIn("pxe", lab.selection("C1").order)
        self.assertIn("enable-tftp", lines)

    def test_invalid_dhcp_matches(self):
        data = declaration("LAB-05")
        dhcp = data["network"]["dhcp"]
        for tags in ([], ["missing"], ["pxe", "!pxe"], ["!unknown"]):
            dhcp["bootRules"][1]["tags"] = tags
            with self.subTest(tags=tags), self.assertRaisesRegex(ValueError, "bootRules"):
                resolve(bind(Lab, data))
        dhcp["bootRules"][1]["tags"] = ["x64"]
        dhcp["matches"]["x64"]["userClass"] = "other"
        with self.assertRaisesRegex(ValueError, "x64"):
            resolve(bind(Lab, data))

    def test_boot_rules_required_and_legacy_fields_rejected(self):
        data = declaration("LAB-05")
        dhcp = data["network"]["dhcp"]
        dhcp["bootFiles"] = {}
        with self.assertRaisesRegex(ValueError, "network.dhcp"):
            bind(Lab, data)
        del dhcp["bootFiles"], dhcp["bootRules"]
        with self.assertRaisesRegex(ValueError, "network.dhcp"):
            bind(Lab, data)
