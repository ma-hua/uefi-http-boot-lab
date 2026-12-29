"""管理隔离网络中的服务进程、客户端与实验会话。"""
import errno
import json
from dataclasses import asdict
import os
from pathlib import Path
import shutil
import signal
import subprocess
import sys
import time

import yaml

from providers import firmware
from providers import network
from providers import qemu
from providers import service
from config.declarations import SeaBios
from config.model import DEFAULTS
from config.resolve import ResolvedLab
from config.schema import require

EVIDENCE = Path("evidence")


def forward_log(log):
    while True:
        for attempt in range(5):
            try:
                line = log.readline()
                break
            except OSError as exc:
                if exc.errno != errno.ENODATA or attempt == 4:
                    raise
                if attempt == 0:
                    print(f"日志 {log.name} 暂时无法读取：{exc}；正在重试", file=sys.stderr, flush=True)
                time.sleep(.05)
        if not line:
            return
        print(line, end="", flush=True)


def wait_ready(session: Path, services, ports: set[int], timeout=10):
    """只在独立网络命名空间内检查 dnsmasq 端口、HTTP 扩展初始化和抓包文件头。"""
    deadline = time.monotonic() + timeout
    capture = session / "boot.pcap"
    while True:
        for label, process in services.items():
            require(process.poll() is None, f"{label} 提前退出，请查看 {session}/{label}.log")
        pending = []
        if ports:
            rows = Path("/proc/net/udp").read_text().splitlines()[1:]
            bound = {int(row.split()[1].split(":")[1], 16) for row in rows}
            if not ports <= bound:
                pending.append("dnsmasq")
        if not any(line.startswith(network.HTTP_READY + " ") for line in
                   (session / "http.log").read_text(errors="replace").splitlines()):
            pending.append("HTTP")
        # tcpdump -U 在开始抓包时刷新 pcap 全局文件头，无需先收到报文。
        if not capture.exists() or capture.stat().st_size < 24:
            pending.append("tcpdump")
        if not pending:
            return
        require(time.monotonic() < deadline, f"{', '.join(pending)} 就绪超时，请查看 {session}")
        time.sleep(.05)


def serve(lab: ResolvedLab, args):
    cfg = lab.spec
    require(os.readlink("/proc/self/ns/net") != os.readlink("/proc/1/ns/net"), "请从 server 入口启动")
    net, host = cfg.network, cfg.hostUser
    bridge = net.bridge
    enabled = lab.network.dnsmasq_enabled(args.no_dhcp)
    session = EVIDENCE / (time.strftime("%Y%m%d-%H%M%S") + "-" + str(os.getpid()))
    session.mkdir(parents=True)
    for path in (DEFAULTS, "lab.yaml", "build/resolved.yaml", "build/manifest.yaml", "build/dhcp.conf"):
        shutil.copyfile(path, session / Path(path).name)
    services = {}

    def launch(label, cmd):
        with (session / (label + ".log")).open("w") as log:
            services[label] = subprocess.Popen(cmd, stdout=log, stderr=subprocess.STDOUT, start_new_session=True)

    try:
        network.configure(lab)
        ports = set()
        if enabled:
            ports.add(67)  # DHCP server
            dns = ["dnsmasq", "-d", "-C", str((session / "dhcp.conf").resolve()), "--user=" + host,
                   "--dhcp-leasefile=" + str((session / "leases").resolve())]
            if lab.network.requires_tftp:
                ports.add(69)  # TFTP
                dns.append("--tftp-root=" + str(Path("build/www").resolve()))
            launch("dhcp", dns)
        http_args = [str(lab.network.interface.ip), host, str(net.httpPort)]
        if cfg.services:
            http_args.append(json.dumps(asdict(cfg.services.http)))
        launch("http", ["python3", "-Bu", network.__file__, *http_args])
        launch("capture", ["tcpdump", "-Z", "root", "-U", "-ni", bridge, "-s0", "-w", session / "boot.pcap"])
        wait_ready(session, services, ports)
        state = dict(pid=os.getpid(), ns=os.readlink("/proc/self/ns/net"), session=str(session), dhcp=enabled,
                     dhcpPid=services["dhcp"].pid if enabled else None)
        (EVIDENCE / "latest.json").write_text(json.dumps(state))
        print("READY", session, "DHCP", enabled, flush=True)
        logs = [p.open(errors="replace") for p in session.glob("*.log")]
        while all(p.poll() is None for p in services.values()):
            for log in logs:
                forward_log(log)
            time.sleep(.35)
        raise SystemExit("后台服务退出，请检查日志")
    except KeyboardInterrupt:
        pass
    finally:
        for process in services.values():
            if process.poll() is None:
                os.killpg(process.pid, signal.SIGTERM)
        for process in services.values():
            process.wait()


def active_session():
    latest = EVIDENCE / "latest.json"
    require(latest.exists(), "请先启动本实验 server")
    state = json.loads(latest.read_text())
    pid = str(state["pid"])
    proc = Path("/proc") / pid
    require(proc.exists() and (proc / "cwd").resolve() == Path.cwd()
            and os.readlink(proc / "ns/net") == state["ns"], "本实验 server 未运行")
    session = Path(state["session"])
    require(session.resolve().parent == EVIDENCE.resolve(), "会话目录异常")
    require((session / "manifest.yaml").read_bytes() == Path("build/manifest.yaml").read_bytes(),
            "构建产物与运行中的 server 不一致")
    return state, session


def service_command(lab: ResolvedLab, args: list[str]):
    if not lab.spec.services:
        raise ValueError("本实验没有 HTTP 扩展")
    state, _ = active_session()
    subprocess.run(["nsenter", "-t", str(state["pid"]), "-n", "runuser", "-u", lab.spec.hostUser,
                    "--", "python3", "-B", service.__file__, lab.spec.services.http.provider, "command",
                    str(lab.network.interface.ip), str(lab.spec.network.httpPort), *args], check=True)
    print("DHCP PID", state["dhcpPid"])


def client(lab: ResolvedLab, args):
    cfg = lab.spec
    name, host = args.machine, cfg.hostUser
    selected = lab.selection(name, args.boot, args.disk)
    order, disk = selected.order, selected.disk
    state, session = active_session()
    pid = str(state["pid"])
    run_dir = session / (name + "-" + str(time.time_ns()))
    run_dir.mkdir()
    template = Path("build") / selected.vars_file
    var = session / (template.stem + "-manual.fd") if args.setup or args.resume else run_dir / "vars.fd"
    fw = cfg.machines[name].firmware
    if isinstance(fw, SeaBios):
        require(not (args.setup or args.resume), "SeaBIOS 不使用 OVMF 设置")
    elif args.resume:
        require(var.exists(), "请先在本次 server 会话中执行 --setup")
    elif args.setup and fw.setup == "ui-app":
        firmware.setup(template, var)
    else:
        shutil.copyfile(template, var)
    if not isinstance(fw, SeaBios):
        shutil.chown(var, user=host)
    command = qemu.command(cfg, selected, var, args.setup, args.headless)
    record = dict(machine=name, bootOrder=order, disk=disk, setup=args.setup, resume=args.resume,
                  dhcp=state["dhcp"], qemu=command)
    (run_dir / "launch.yaml").write_text(yaml.safe_dump(record, sort_keys=False))
    print(cfg.lab, name, order, disk, run_dir, flush=True)
    groups = ["-G", "kvm"] if selected.platform.accelerator == "kvm" else []
    cmd = ["nsenter", "-t", pid, "-n", "runuser", *groups, "-u", host, "--", "env",
           "GDK_BACKEND=x11", "DISPLAY=" + os.environ.get("DISPLAY", ":0"), *command]
    with subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT) as process:
        subprocess.run(["tee", run_dir / "console.log"], stdin=process.stdout, check=True)
        raise SystemExit(process.wait())
