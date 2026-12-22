"""从当前目录的 lab.yaml 规划、构建和运行。所有运行态文件属于本实验。"""
import argparse
import fcntl
from ipaddress import IPv4Interface
import json
import os
from pathlib import Path
import shlex
import shutil
import signal
import subprocess
import sys
import time

import yaml

import build
import firmware
import registry
from model import dhcp_config, endpoint, load, require, target

EVIDENCE = Path("evidence")


def qemu(cfg, name, disk, var, setup=False, headless=False):
    """plan --commands 与真正的启动命令共用此函数。"""
    p = cfg["platform"]
    m = cfg["machines"][name]
    nic = m["nic"]
    fw = p["firmware"]
    display = "none" if headless else p["display"]
    args = [
        "qemu-system-x86_64", "-name", cfg["lab"] + "-" + name, "-nodefaults", "-no-reboot",
        "-machine", f"{p['machine']},accel={p['accelerator']}", "-cpu", p["cpu"],
        "-smp", str(m["vcpus"]), "-m", str(m["memoryMiB"]),
        "-device", p["video"], "-display", display,
    ]
    if setup and fw["setup"] == "paused-monitor":
        args += ["-monitor", "stdio", "-S"]
    else:
        args += ["-serial", p["serial"]]
        if setup and fw["setup"] == "paused-serial":
            args += ["-S"]
    nic_options = "romfile="
    if "bios" in m:
        args += ["-bios", m["bios"]["image"], "-boot", "order=n"]
        # 固定版本的 virtio iPXE ROM 对应现代 PCI 设备 ID 1af4:1041。
        nic_options += str(Path(m["bios"]["rom"]).resolve()) + ",disable-legacy=on"
    else:
        args += ["-drive", f"if=pflash,unit=0,format=raw,readonly=on,file={fw['code']}",
                 "-drive", f"if=pflash,unit=1,format=raw,file={var}"]
    args += [
        "-netdev", f"tap,id=lab,ifname={nic['tap']},script=no,downscript=no",
        "-device", f"{nic['model']},netdev=lab,mac={nic['mac']},{nic_options},addr={nic['pciSlot']:#x}",
    ]
    if "smbios" in m:
        args += ["-smbios", "type=1," + ",".join(k + "=" + v for k, v in m["smbios"].items())]
    if disk:
        s = cfg["storage"]
        args += ["-drive", f"file=build/disks/{disk}.img,format={s['format']},if={s['interface']},snapshot=on"]
    return args


def selection(cfg, name, args):
    m = cfg["machines"][name]
    disk = args.disk if args.disk is not None else m["disk"]
    require(disk is None or disk in cfg.get("storage", {}).get("disks", {}), f"{name} 未声明磁盘 {disk}")
    return firmware.boot_order(m, args.boot or m["bootOrder"][0]), disk


def plan(cfg, args):
    net, p = cfg["network"], cfg["platform"]
    dhcp = net["dhcp"]
    print(f"{cfg['lab']}  |  {len(cfg['machines'])} 台虚拟机  |  QEMU 用户 {cfg['hostUser']}")
    print(f"S  独立网络命名空间 · {net['bridge']} {net['address']} · HTTP http://{endpoint(cfg)}/")
    if dhcp["enabled"] and not args.no_dhcp:
        print("DHCP", " – ".join(dhcp["pool"]), dhcp["lease"],
              "按请求能力分派" if "bootRules" in dhcp else "按 MAC 指定启动文件" if dhcp["bootFiles"] else "仅分配地址，不指定启动文件")
    else:
        print("DHCP 关闭，若没有手动设置 IP，固件的 DHCP 请求不会得到应答")
    print("OVMF", p["firmware"]["code"], "＋", p["firmware"]["template"])
    for name, m in cfg["machines"].items():
        if args.machine and name != args.machine:
            continue
        order, disk = selection(cfg, name, args)
        nic = m["nic"]
        print(f"\n{name}  {p['machine']}/{p['accelerator']}  CPU {p['cpu']} × {m['vcpus']}  {m['memoryMiB']} MiB")
        print(f"  {nic['model']}  PCI {nic['pciSlot']}  {nic['mac']}  {nic['ipv4']}  {nic['tap']} → {net['bridge']}")
        if "smbios" in m:
            print("  SMBIOS", *m["smbios"].values())
        for mode in order:
            idx = 0x100 + m["bootOrder"].index(mode)
            origin = "固件 URL" if mode == "uri" else "DHCP " + mode.upper()
            label = "SeaBIOS ROM" if "bios" in m else f"Boot{idx:04X}"
            print(f"  {label}  {origin} → {target(cfg, name, mode)}")
        if "bootRules" in dhcp and "pxe" in order:
            print("  iPXE →", target(cfg, name, "ipxe"))
        if disk:
            s = cfg["storage"]
            sample = s["disks"][disk]
            parent = sample.get("copyOf", disk)
            base = s["disks"][parent]
            state = "未分区" if base.get("blank") else f"{base['role']} {base['version']} {base['status']}"
            flag = f" + ESP /{sample['marker']}" if "marker" in sample else ""
            print(f"  {disk}.img  {s['sizeMiB']} MiB 独立快照 ← {parent} ({state}){flag}")
        else:
            print("  无盘")
        if "bios" not in m:
            print(f"  固件变量 ← build/vars/{name}-{order[0]}.fd")
        if args.commands:
            print(" ", shlex.join(qemu(cfg, name, disk, "<session>/vars.fd")))
    print("\n发布路径 → 来源")
    for dest, recipe in cfg["publish"].items():
        kind, path = next(iter(recipe.items()))
        print(f"  /{dest} → {path} ({kind})")
    if args.commands and dhcp["enabled"] and not args.no_dhcp:
        print("\ndnsmasq\n" + dhcp_config(cfg), end="")


def serve(cfg, args):
    require(os.readlink("/proc/self/ns/net") != os.readlink("/proc/1/ns/net"), "请从 server 入口启动")
    net, host = cfg["network"], cfg["hostUser"]
    bridge = net["bridge"]
    enabled = net["dhcp"]["enabled"] and not args.no_dhcp
    session = EVIDENCE / (time.strftime("%Y%m%d-%H%M%S") + "-" + str(os.getpid()))
    session.mkdir(parents=True)
    for path in ("lab.yaml", "build/manifest.yaml", "build/dhcp.conf"):
        shutil.copyfile(path, session / Path(path).name)
    services = []

    def launch(label, cmd):
        with (session / (label + ".log")).open("w") as log:
            services.append(subprocess.Popen(cmd, stdout=log, stderr=subprocess.STDOUT, start_new_session=True))

    try:
        build.run("ip", "link", "set", "lo", "up")
        build.run("ip", "link", "add", bridge, "type", "bridge")
        build.run("ip", "addr", "add", net["address"], "dev", bridge)
        build.run("ip", "link", "set", bridge, "up")
        for m in cfg["machines"].values():
            tap = m["nic"]["tap"]
            build.run("ip", "tuntap", "add", tap, "mode", "tap", "user", host)
            build.run("ip", "link", "set", tap, "master", bridge, "up")
        if enabled:
            dns = ["dnsmasq", "-d", "-C", str((session / "dhcp.conf").resolve()), "--user=" + host,
                   "--dhcp-leasefile=" + str((session / "leases").resolve())]
            if "enable-tftp" in dhcp_config(cfg):
                dns.append("--tftp-root=" + str(Path("build/www").resolve()))
            launch("dhcp", dns)
        http_args = [str(IPv4Interface(net["address"]).ip), host, str(net["httpPort"])]
        if "registration" in cfg:
            (session / "registry").mkdir(mode=0o700)
            shutil.chown(session / "registry", user=host)
            launch("http", ["python3", "-Bu", registry.__file__, *http_args, str(session)])
        else:
            launch("http", ["python3", "-u", "-c", """
import os, sys, pwd, http.server
account = pwd.getpwnam(sys.argv[2])
os.chdir("build/www")
httpd = http.server.ThreadingHTTPServer((sys.argv[1], int(sys.argv[3])), http.server.SimpleHTTPRequestHandler)
os.setgroups([])
os.setgid(account.pw_gid)
os.setuid(account.pw_uid)
print("HTTP ready", httpd.server_address)
httpd.serve_forever()
""", *http_args])
        launch("capture", ["tcpdump", "-Z", "root", "-U", "-ni", bridge, "-s0", "-w", session / "boot.pcap"])
        time.sleep(1)
        require(all(p.poll() is None for p in services), f"请查看 {session} 的服务日志")
        state = dict(pid=os.getpid(), ns=os.readlink("/proc/self/ns/net"), session=str(session), dhcp=enabled,
                     dhcpPid=services[0].pid if enabled else None)
        (EVIDENCE / "latest.json").write_text(json.dumps(state))
        print("READY", session, "DHCP", enabled, flush=True)
        logs = [p.open(errors="replace") for p in session.glob("*.log")]
        while all(p.poll() is None for p in services):
            for log in logs:
                for line in log:
                    print(line, end="", flush=True)
            time.sleep(.35)
        raise SystemExit("后台服务退出，请检查日志")
    except KeyboardInterrupt:
        pass
    finally:
        for process in services:
            if process.poll() is None:
                os.killpg(process.pid, signal.SIGTERM)
        for process in services:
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


def client(cfg, args):
    name, host = args.action, cfg["hostUser"]
    order, disk = selection(cfg, name, args)
    state, session = active_session()
    pid = str(state["pid"])
    run_dir = session / (name + "-" + str(time.time_ns()))
    run_dir.mkdir()
    stem = f"{name}-{order[0]}"
    template = Path("build/vars") / (stem + ".fd")
    var = session / (stem + "-manual.fd") if args.setup or args.resume else run_dir / "vars.fd"
    if "bios" in cfg["machines"][name]:
        require(not (args.setup or args.resume), "SeaBIOS 不使用 OVMF 设置")
    elif args.resume:
        require(var.exists(), "请先在本次 server 会话中执行 --setup")
    elif args.setup and cfg["platform"]["firmware"]["setup"] == "ui-app":
        firmware.setup(template, var)
    else:
        shutil.copyfile(template, var)
    if "bios" not in cfg["machines"][name]:
        shutil.chown(var, user=host)
    command = qemu(cfg, name, disk, var, args.setup, args.headless)
    record = dict(machine=name, bootOrder=order, disk=disk, setup=args.setup, resume=args.resume,
                  dhcp=state["dhcp"], qemu=command)
    (run_dir / "launch.yaml").write_text(yaml.safe_dump(record, sort_keys=False))
    print(cfg["lab"], name, order, disk, run_dir, flush=True)
    cmd = ["nsenter", "-t", pid, "-n", "runuser", "-G", "kvm", "-u", host, "--", "env",
           "GDK_BACKEND=x11", "DISPLAY=" + os.environ.get("DISPLAY", ":0"), *command]
    with subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT) as process:
        subprocess.run(["tee", run_dir / "console.log"], stdin=process.stdout, check=True)
        raise SystemExit(process.wait())


def main():
    cfg = load()
    machines = cfg["machines"]
    parser = argparse.ArgumentParser()
    parser.add_argument("action", choices=["plan", "build", "check", "server", "inside", "maintenance", *machines])
    parser.add_argument("--mac")
    parser.add_argument("--machine", choices=machines)
    parser.add_argument("--commands", action="store_true")
    parser.add_argument("--boot", choices=["uri", "http", "pxe", "ipxe"])
    parser.add_argument("--disk")
    manual = parser.add_mutually_exclusive_group()
    manual.add_argument("--setup", action="store_true")
    manual.add_argument("--resume", action="store_true")
    parser.add_argument("--headless", action="store_true")
    parser.add_argument("--no-dhcp", action="store_true")
    args = parser.parse_args()
    action = args.action
    require((action == "maintenance") == (args.mac is not None), "maintenance 需要且仅接受 --mac")
    if action == "plan":
        require(not (args.setup or args.resume or args.headless), "固件交互和显示参数仅适用于客户端")
        plan(cfg, args)
        return
    require(not (args.commands or args.machine), "--commands 和 --machine 用于 plan")
    require(not args.no_dhcp or action in ("server", "inside"), "--no-dhcp 用于 server")
    if action not in machines:
        require(not (args.setup or args.resume or args.headless or args.boot or args.disk), "客户端参数不适用")
    if action == "server":
        require(os.geteuid() == 0, "请使用 wsl -u root 启动")
        os.execvp("unshare", ["unshare", "-n", "python3", "-B", __file__, "inside", *sys.argv[2:]])
    # 直接锁住实验目录，不产生锁文件。server 独占，客户端通过会话与它绑定。
    lock = os.open(".", os.O_RDONLY)
    try:
        if action in ("build", "inside", "check"):
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        if action == "build":
            build.build(cfg)
            print(cfg["lab"], "BUILD OK")
            return
        build.check(cfg, readback=action == "check")
        if action == "check":
            print(cfg["lab"], "CHECK OK")
            return
        require(os.geteuid() == 0, "请使用 wsl -u root 启动")
        if action == "maintenance":
            require("registration" in cfg, "本实验没有注册服务")
            state, session = active_session()
            build.run("runuser", "-u", cfg["hostUser"], "--", "python3", "-B", registry.__file__,
                      "maintenance", session / "registry", args.mac)
            print("DHCP PID", state["dhcpPid"])
        elif action == "inside":
            serve(cfg, args)
        else:
            client(cfg, args)
    finally:
        os.close(lock)


if __name__ == "__main__":
    try:
        main()
    except BlockingIOError:
        sys.exit("实验正在构建、检查或运行")
    except (ValueError, KeyError, TypeError, OSError, yaml.YAMLError, subprocess.CalledProcessError) as exc:
        sys.exit(f"实验错误 · {exc}")
