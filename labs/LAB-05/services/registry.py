"""按实验声明提供内存注册、iPXE 脚本分派和本机维护。"""
import argparse
from dataclasses import dataclass
from functools import partial
from http.client import HTTPConnection
from http.server import SimpleHTTPRequestHandler
from pathlib import Path
import re
from threading import Lock

from config.declarations import Name, RelativePath
from config.schema import bind, require

MAC = re.compile(r"(?:[0-9a-f]{2}:){5}[0-9a-f]{2}", re.IGNORECASE)


@dataclass(frozen=True)
class Assignment:
    role: Name
    script: RelativePath


@dataclass(frozen=True)
class Registration:
    initialScript: RelativePath
    maintenanceScript: RelativePath
    products: dict[Name, Assignment]


def policy(config):
    return bind(Registration, config, "services.http.config")


def validate(config, machines, dhcp, assets):
    registration = policy(config)
    require("ipxe" in dhcp.get("bootRules", {}), "注册服务需要 iPXE 启动规则")
    require(registration.products, "products 不能为空")
    scripts = [registration.initialScript, registration.maintenanceScript]
    scripts.extend(item.script for item in registration.products.values())
    for script in scripts:
        require(assets.get(script) == "ipxe", f"缺少 iPXE 脚本 {script}")
    for name, machine in machines.items():
        if not {"ipxe", "pxe"}.intersection(machine["bootOrder"]):
            continue
        identity = machine.get("smbios")
        require(identity, name + " 注册需要 SMBIOS")
        product = identity["product"]
        require(product in registration.products, name + " 未声明的 SMBIOS 产品 " + product)
        require(re.fullmatch(r"[A-Za-z0-9_-]+", identity["serial"]), name + " 注册标识格式错误")


def render_ipxe(config, template):
    registration = policy(config)
    lines = []
    for line in template.splitlines(keepends=True):
        if "@PRODUCT@" not in line and "@ROLE@" not in line:
            lines.append(line)
            continue
        require("@PRODUCT@" in line and "@ROLE@" in line, "iPXE 产品模板需在同一行声明产品与角色")
        for product, assignment in registration.products.items():
            lines.append(line.replace("@PRODUCT@", product).replace("@ROLE@", assignment.role))
    return "".join(lines)


class Registry:
    def __init__(self, policy: Registration):
        self.policy = policy
        self.rows = {}
        self.lock = Lock()

    def dispatch(self, mac, product, serial, role=None):
        mac = mac.lower()
        require(MAC.fullmatch(mac), "invalid MAC")
        assignment = self.policy.products.get(product)
        if assignment is None:
            raise ValueError("unknown product")
        require(re.fullmatch(r"[A-Za-z0-9_-]+", serial), "invalid serial")
        require(role is None or role == assignment.role, "conflicting role")
        with self.lock:
            row = self.rows.get(mac)
            if row:
                require(row[:2] == (product, serial), "conflicting SMBIOS")
                return row[2]
            if role is None:
                return self.policy.initialScript
            self.rows[mac] = (product, serial, assignment.script)
            return assignment.script

    def maintenance(self, mac):
        with self.lock:
            row = self.rows.get(mac.lower())
            require(row is not None, "MAC 尚未注册")
            self.rows[mac.lower()] = (*row[:2], self.policy.maintenanceScript)


class Handler(SimpleHTTPRequestHandler):
    def do_POST(self):
        if not self.path.startswith("/maintenance/"):
            self.send_error(404)
            return
        # 只有实验网络命名空间内从服务自身地址发出的请求可以改派。
        if self.client_address[0] != self.server.server_address[0]:
            self.send_error(403)
            return
        mac = self.path.removeprefix("/maintenance/")
        if not MAC.fullmatch(mac):
            self.send_error(400, "invalid MAC")
            return
        try:
            self.server.registry.maintenance(mac)
        except ValueError as exc:
            self.send_error(404, "not registered", str(exc))
            return
        self.send_response(204)
        self.end_headers()

    def do_GET(self):
        parts = self.path.split("/")
        if parts[1] not in ("lookup", "register"):
            return super().do_GET()
        try:
            require(len(parts) == (5 if parts[1] == "lookup" else 6), "invalid identity")
            script = self.server.registry.dispatch(*parts[2:])
        except ValueError as error:
            self.send_error(403, str(error))
            return
        self.log_message("%s %s -> %s", parts[1], parts[2], script)
        data = f"#!ipxe\nchain http://{self.server.host}/{script}\n".encode()
        self.send_response(200)
        self.send_header("Content-Type", "text/plain")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)


def configure_http(server, config):
    address, port = server.server_address
    server.RequestHandlerClass = partial(Handler, directory=str(Path("build/www").resolve()))
    server.host = address if port == 80 else f"{address}:{port}"
    server.registry = Registry(policy(config))


def command(address, port, *args):
    parser = argparse.ArgumentParser(prog="lab.sh")
    parser.add_argument("action", choices=["maintenance"])
    parser.add_argument("--mac", required=True)
    mac = parser.parse_args(args).mac
    require(MAC.fullmatch(mac), "MAC 格式错误")
    client = HTTPConnection(address, int(port), timeout=3)
    try:
        client.request("POST", f"/maintenance/{mac}")
        response = client.getresponse()
        require(response.status != 404, "MAC 尚未注册")
        require(response.status == 204, f"改派失败：HTTP {response.status} {response.reason}")
        print("MAINTENANCE", mac)
    finally:
        client.close()
