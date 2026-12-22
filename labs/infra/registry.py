"""隔离网络中的 iPXE 脚本分派。注册表只属于当前 server 会话。"""
from contextlib import closing
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
import os
from pathlib import Path
import sqlite3
import sys

from model import endpoint, load, require


def identities(cfg):
    return {m["nic"]["mac"].lower(): (m["smbios"]["product"], m["smbios"]["serial"])
            for name, m in cfg["machines"].items() if "ipxe" in cfg["network"]["dhcp"]["bootFiles"].get(name, {})}


def initialize(db):
    with closing(sqlite3.connect(db)) as conn:
        conn.execute("CREATE TABLE registrations (mac TEXT PRIMARY KEY, script TEXT NOT NULL)")


def dispatch(db, clients, mac, product, serial, role=None):
    mac = mac.lower()
    require(clients.get(mac) == (product, serial), "unknown MAC or conflicting SMBIOS")
    require(product in ("Gamma", "Delta"), "unknown product")
    with closing(sqlite3.connect(db)) as conn, conn:
        if role is not None:
            require(role == product.lower(), "conflicting role")
            conn.execute("INSERT OR IGNORE INTO registrations VALUES (?, ?)", (mac, role))
        row = conn.execute("SELECT script FROM registrations WHERE mac = ?", (mac,)).fetchone()
        return row[0] if row else "default"


def maintenance(db, mac):
    with closing(sqlite3.connect(f"file:{db}?mode=rw", uri=True)) as conn, conn:
        result = conn.execute("UPDATE registrations SET script='maintenance' WHERE mac=?", (mac.lower(),))
        require(result.rowcount == 1, "MAC 尚未注册")


class Handler(SimpleHTTPRequestHandler):
    def do_GET(self):
        parts = self.path.split("/")
        if parts[1] not in ("lookup", "register"):
            return super().do_GET()
        try:
            require(len(parts) == (5 if parts[1] == "lookup" else 6), "invalid identity")
            script = dispatch(self.server.db, self.server.clients, *parts[2:])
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
    cfg = load()
    db = Path(session).resolve() / "registry" / "boot.db"
    os.chdir("build/www")
    with ThreadingHTTPServer((address, int(port)), Handler) as server:
        os.setgroups([])
        os.setgid(account.pw_gid)
        os.setuid(account.pw_uid)
        server.db = db
        server.clients = identities(cfg)
        server.host = endpoint(cfg)
        initialize(db)
        print("HTTP registry ready", server.server_address)
        server.serve_forever()


if __name__ == "__main__":
    if sys.argv[1] == "maintenance":
        try:
            maintenance(*sys.argv[2:])
            print("MAINTENANCE", sys.argv[3])
        except (sqlite3.Error, ValueError) as exc:
            sys.exit(str(exc))
    else:
        serve(*sys.argv[1:])
