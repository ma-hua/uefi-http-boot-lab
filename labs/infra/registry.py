"""按实验声明提供内存注册、iPXE 脚本分派和本机维护。"""
from functools import partial
from http.client import HTTPConnection
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
import json
import os
from pathlib import Path
import re
import sys
from threading import Lock

from declarations import Registration
from schema import bind, require

MAC = re.compile(r"(?:[0-9a-f]{2}:){5}[0-9a-f]{2}", re.IGNORECASE)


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


def serve(address, user, port, policy):
    import pwd
    account = pwd.getpwnam(user)
    handler = partial(Handler, directory=str(Path("build/www").resolve()))
    with ThreadingHTTPServer((address, int(port)), handler) as server:
        os.setgroups([])
        os.setgid(account.pw_gid)
        os.setuid(account.pw_uid)
        server.host = address if int(port) == 80 else f"{address}:{port}"
        server.registry = Registry(bind(Registration, json.loads(policy)))
        print("HTTP registry ready", server.server_address)
        server.serve_forever()


if __name__ == "__main__":
    if sys.argv[1] == "maintenance":
        address, port, mac = sys.argv[2:]
        if not MAC.fullmatch(mac):
            sys.exit("MAC 格式错误")
        client = HTTPConnection(address, int(port), timeout=3)
        try:
            client.request("POST", f"/maintenance/{mac}")
            response = client.getresponse()
            if response.status == 404:
                sys.exit("MAC 尚未注册")
            if response.status != 204:
                sys.exit(f"改派失败：HTTP {response.status} {response.reason}")
            print("MAINTENANCE", mac)
        finally:
            client.close()
    else:
        serve(*sys.argv[1:])
