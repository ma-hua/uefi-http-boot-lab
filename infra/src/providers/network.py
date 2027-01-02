"""从同一份解析结果生成 dnsmasq 配置和隔离网络。"""
import subprocess

if __name__ == "__main__":
    import sys
    from pathlib import Path
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from config.resolve import NetworkPlan, ResolvedLab
from config.schema import require


HTTP_READY = "HTTP ready"


def dhcp_config(plan: NetworkPlan) -> str:
    net = plan.spec
    dhcp = net.dhcp
    iface = plan.interface
    pool = ",".join([*dhcp.pool, str(iface.netmask), dhcp.lease])
    lines = ["port=0", "interface=" + net.bridge, "bind-interfaces", "dhcp-range=" + pool]
    lines.extend(f"dhcp-option={code}" for code in dhcp.suppressOptions)
    if dhcp.logDhcp:
        lines.append("log-dhcp")
    lines.append("log-facility=-")
    lines.append("enable-tftp")
    if dhcp.noOverride:
        lines.append("dhcp-no-override")
    for tag, match in dhcp.matches.items():
        if match.mac is not None:
            lines.append(f"dhcp-mac=set:{tag},{match.mac}")
        elif match.vendorClass is not None:
            lines.append(f"dhcp-vendorclass=set:{tag},{match.vendorClass}")
        elif match.userClass is not None:
            lines.append(f"dhcp-userclass=set:{tag},{match.userClass}")
        else:
            lines.append(f"dhcp-match=set:{tag},option:client-arch,{match.clientArch}")
        for code, value in (match.forceOptions or {}).items():
            lines.append(f"dhcp-option-force=tag:{tag},{code},{value}")

    for rule in dhcp.bootRules:
        selectors = ",".join(f"tag:{tag}" for tag in rule.tags)
        target = rule.file if rule.serverAddress is None else f"{rule.file},,{rule.serverAddress}"
        lines.append(f"dhcp-boot={selectors},{target}")
    return "\n".join(lines) + "\n"


def configure(lab: ResolvedLab):
    net = lab.spec.network
    bridge = net.bridge

    def ip(*args):
        subprocess.run(["ip", *args], check=True)

    ip("link", "set", "lo", "up")
    ip("link", "add", bridge, "type", "bridge")
    ip("addr", "add", net.address, "dev", bridge)
    ip("link", "set", bridge, "up")
    for machine in lab.spec.machines.values():
        tap = machine.nic.tap
        ip("tuntap", "add", tap, "mode", "tap", "user", lab.spec.hostUser)
        ip("link", "set", tap, "master", bridge, "up")


def serve_http(address: str, user: str, port: int, extension: str | None = None):
    """单独的进程先绑定实验端口，再切换到普通用户提供静态文件。"""
    import http.server
    import os
    import pwd

    account = pwd.getpwnam(user)
    from functools import partial
    import json
    from providers.service import provider

    handler = partial(http.server.SimpleHTTPRequestHandler, directory="build/www")
    with http.server.ThreadingHTTPServer((address, port), handler) as httpd:
        os.setgroups([])
        os.setgid(account.pw_gid)
        os.setuid(account.pw_uid)
        if extension:
            spec = json.loads(extension)
            module = provider(spec["provider"])
            require(callable(module.get("configure_http")), "HTTP 扩展缺少 configure_http")
            module["configure_http"](httpd, spec["config"])
        print(HTTP_READY, httpd.server_address, flush=True)
        httpd.serve_forever()


if __name__ == "__main__":
    serve_http(sys.argv[1], sys.argv[2], int(sys.argv[3]), *sys.argv[4:])
