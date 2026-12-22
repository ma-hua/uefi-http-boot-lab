"""从同一份解析结果生成 dnsmasq 配置和隔离网络。"""
import subprocess

from declarations import CapabilityDhcp, Machine
from resolve import NetworkPlan, ResolvedLab


def dhcp_config(lab: ResolvedLab) -> str:
    return render_dhcp(lab.network, lab.spec.machines)


def render_dhcp(plan: NetworkPlan, machines: dict[str, Machine]) -> str:
    net = plan.spec
    dhcp = net.dhcp
    iface = plan.interface
    pool = ",".join([*dhcp.pool, str(iface.netmask), dhcp.lease])
    lines = ["port=0", "interface=" + net.bridge, "bind-interfaces", "dhcp-range=" + pool,
             "dhcp-option=3", "dhcp-option=6", "log-dhcp", "log-facility=-"]
    if isinstance(dhcp, CapabilityDhcp):
        # 优先识别已经运行的 iPXE，防止再次下发第一阶段的引导程序。
        lines += ["enable-tftp", "dhcp-userclass=set:ipxe,iPXE",
                  "dhcp-vendorclass=set:pxe,PXEClient",
                  "dhcp-match=set:x64,option:client-arch,7",
                  f"dhcp-boot=tag:ipxe,{plan.ipxe_url}",
                  f"dhcp-boot=tag:pxe,tag:x64,tag:!ipxe,{dhcp.bootRules.uefiX64Pxe},,{iface.ip}"]
        return "\n".join(lines) + "\n"
    rules = dhcp.bootFiles
    if not rules.keys() <= machines.keys():
        raise ValueError("按 MAC 分派需要对应的机器声明")
    if any("http" in rule for rule in rules.values()):
        lines += ["dhcp-no-override", "dhcp-vendorclass=set:web,HTTPClient",
                  "dhcp-option-force=tag:web,60,HTTPClient"]
    if plan.requires_tftp:
        lines += ["enable-tftp", "dhcp-vendorclass=set:pxe,PXEClient"]
    for name, rule in rules.items():
        lines.append(f"dhcp-mac=set:{name},{machines[name].nic.mac}")
        if "http" in rule:
            lines.append(f"dhcp-boot=tag:web,tag:{name},{plan.url('http', rule['http'])}")
        if "pxe" in rule:
            lines.append(f"dhcp-boot=tag:pxe,tag:{name},{rule['pxe']},,{iface.ip}")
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


def serve_http(address: str, user: str, port: int):
    """单独的进程先绑定实验端口，再切换到普通用户提供静态文件。"""
    import http.server
    import os
    import pwd

    account = pwd.getpwnam(user)
    os.chdir("build/www")
    with http.server.ThreadingHTTPServer((address, port), http.server.SimpleHTTPRequestHandler) as httpd:
        os.setgroups([])
        os.setgid(account.pw_gid)
        os.setuid(account.pw_uid)
        print("HTTP ready", httpd.server_address, flush=True)
        httpd.serve_forever()


if __name__ == "__main__":
    import sys

    serve_http(sys.argv[1], sys.argv[2], int(sys.argv[3]))
