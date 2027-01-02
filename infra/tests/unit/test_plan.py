"""比较计划输出和客户端交给 QEMU 的参数，不启动虚拟机。"""
from argparse import Namespace
from contextlib import redirect_stdout
from io import StringIO
from pathlib import Path
import shlex
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import yaml

from config.model import declaration, resolve_config
from orchestration.plan import plan
from orchestration.runtime import client

LABS = Path(__file__).resolve().parents[3] / "labs"


def preview(lab, args):
    with redirect_stdout(StringIO()) as output:
        plan(lab, args)
    return output.getvalue()


class PlanTests(unittest.TestCase):
    def test_plan_separates_nic_and_uri_addresses(self):
        data, _ = declaration(LABS / "LAB-01/lab.yaml")
        data["machines"]["C2"]["httpBoot"]["ipv4"] = dict(mode="static", address="192.0.2.42/24", gateway="192.0.2.2")
        args = Namespace(machine="C2", boot=None, disk=None, commands=False, no_dhcp=False)
        text = preview(resolve_config(data), args)
        self.assertIn("网卡静态 IPv4 192.0.2.12/24  网关 192.0.2.1", text)
        self.assertIn("IPv4 设备路径: static 192.0.2.42/24  网关 192.0.2.2", text)

    def test_network_rules_do_not_predict_a_second_boot(self):
        data, _ = declaration(LABS / "LAB-05/lab.yaml")
        data["network"]["dhcp"]["bootRules"][1]["file"] = "one.efi"
        lab = resolve_config(data)
        args = Namespace(machine="C3", boot=None, disk=None, commands=False, no_dhcp=False)
        network, machine = preview(lab, args).split("\nC3  ")
        self.assertIn("http://192.0.2.1/entry.ipxe", network)
        self.assertIn("one.efi  serverAddress=192.0.2.1", network)
        self.assertNotIn("one.efi", machine.split("发布路径")[0])
        self.assertNotIn("entry.ipxe", machine.split("发布路径")[0])
        args.no_dhcp = args.commands = True
        disabled = preview(lab, args)
        self.assertIn("DHCP 和 TFTP 均关闭", disabled)
        self.assertIn("pxe（未启用）", disabled)
        self.assertNotIn("enable-tftp", disabled)

    def test_plan_and_client_use_same_selection(self):
        cases = [("LAB-02", "C1", "pxe", None), ("LAB-04", "C1", "http-dhcp", "broken"),
                 ("LAB-05", "C2", None, None)]
        for folder, name, first, disk in cases:
            _, lab = declaration(LABS / folder / "lab.yaml")
            args = Namespace(machine=name, action="run", boot=first, disk=disk, commands=True,
                             no_dhcp=False, headless=False)
            text = preview(lab, args)
            line = next(line for line in text.splitlines() if line.strip().startswith("qemu-system-"))
            with self.subTest(lab=folder), TemporaryDirectory() as tmp:
                session = Path(tmp)
                state = {"pid": 1, "dhcp": True}
                with patch("orchestration.runtime.active_session", return_value=(state, session)), \
                        patch("orchestration.runtime.shutil.copyfile") as copy, patch("orchestration.runtime.shutil.chown"), \
                        patch("orchestration.runtime.subprocess.Popen", side_effect=InterruptedError) as launch, \
                        redirect_stdout(StringIO()), self.assertRaises(InterruptedError):
                    client(lab, args)
                record = next(session.glob("*/launch.yaml"))
                actual = yaml.safe_load(record.read_text())
                self.assertEqual(actual["disk"], disk)
                command = launch.call_args.args[0]
                self.assertEqual(command[command.index("qemu-system-x86_64"):], actual["qemu"])
                self.assertEqual(shlex.split(line.replace("<session>", str(record.parent))), actual["qemu"])
                if first is None:
                    self.assertNotIn("bootOrder", actual)
                    self.assertEqual(actual["bootDevices"], ["network"])
                    self.assertEqual(actual["rom"], lab.spec.machines[name].nic.rom)
                    copy.assert_not_called()
                else:
                    self.assertEqual(actual["bootOrder"][0], first)
                    template = Path(f"build/vars/{name}-{first}.fd")
                    self.assertIn(str(template), text)
                    copy.assert_called_once_with(template, record.parent / "vars.fd")
