"""LAB-05 的内存注册表。管理套接字仅位于当前会话的私有目录。"""
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
import os
from pathlib import Path
import re
import socket
from socketserver import StreamRequestHandler, UnixStreamServer
import sys
from threading import Lock, Thread

from schema import require


class Registry:
    def __init__(self):
        self.rows = {}
        self.lock = Lock()

    def dispatch(self, mac, product, serial, role=None):
        mac = mac.lower()
        require(re.fullmatch(r"(?:[0-9a-f]{2}:){5}[0-9a-f]{2}", mac), "invalid MAC")
        require(product in ("Gamma", "Delta"), "unknown product")
        require(re.fullmatch(r"[A-Za-z0-9_-]+", serial), "invalid serial")
        require(role is None or role == product.lower(), "conflicting role")
        with self.lock:
            row = self.rows.get(mac)
            if row:
                require(row[:2] == (product, serial), "conflicting SMBIOS")
                return row[2]
            if role is None:
                return "default"
            self.rows[mac] = (product, serial, role)
            return role

    def maintenance(self, mac):
        with self.lock:
            row = self.rows.get(mac.lower())
            require(row is not None, "MAC 尚未注册")
            self.rows[mac.lower()] = (*row[:2], "maintenance")


class Control(StreamRequestHandler):
    def handle(self):
        self.request.settimeout(3)
        try:
            self.server.registry.maintenance(self.rfile.readline(64).decode().strip())
            self.wfile.write(b"OK")
        except ValueError as exc:
            self.wfile.write(str(exc).encode())


class Handler(SimpleHTTPRequestHandler):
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
        data = f"#!ipxe\nchain http://{self.server.host}/{script}.ipxe\n".encode()
        self.send_response(200)
        self.send_header("Content-Type", "text/plain")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)


def serve(address, user, port, session):
    import pwd
    account = pwd.getpwnam(user)
    handler = partial(Handler, directory=str(Path("build/www").resolve()))
    with ThreadingHTTPServer((address, int(port)), handler) as server:
        os.setgroups([])
        os.setgid(account.pw_gid)
        os.setuid(account.pw_uid)
        # 相对路径避免长会话路径超过 Unix socket 限制。
        os.chdir(Path(session) / "registry")
        server.host = address if int(port) == 80 else f"{address}:{port}"
        with UnixStreamServer("control.sock", Control) as control:
            server.registry = control.registry = Registry()
            Thread(target=control.serve_forever, daemon=True).start()
            print("HTTP registry ready", server.server_address)
            server.serve_forever()


if __name__ == "__main__":
    if sys.argv[1] == "maintenance":
        os.chdir(sys.argv[2])
        with socket.socket(socket.AF_UNIX) as client:
            client.settimeout(3)
            client.connect("control.sock")
            client.sendall((sys.argv[3] + "\n").encode())
            result = client.makefile("rb").read().decode()
            if result != "OK":
                sys.exit(result or "管理接口未响应")
            print("MAINTENANCE", sys.argv[3])
    else:
        serve(*sys.argv[1:])
