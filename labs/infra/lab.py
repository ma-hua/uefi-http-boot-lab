"""lab.sh 的命令行入口，负责参数、权限与实验目录锁。"""
import argparse
import fcntl
import os
import subprocess
import sys
from typing import get_args

import yaml

import build
from model import declaration, resolved, resolved_yaml, verify_sources
from declarations import BootMode
from plan import plan
from qemu import command
from runtime import client, service_command, serve
from schema import require


def qemu(cfg, *args, **kwargs):
    """兼容使用原始声明的调用者。"""
    return command(resolved(cfg).spec, *args, **kwargs)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("action", metavar="plan|build|check|server|service|C1|…")
    parser.add_argument("--machine")
    parser.add_argument("--commands", action="store_true")
    parser.add_argument("--resolved", action="store_true", help="plan：仅输出合并后的完整 YAML，无需导入固件")
    parser.add_argument("--boot", choices=get_args(BootMode))
    parser.add_argument("--disk")
    manual = parser.add_mutually_exclusive_group()
    manual.add_argument("--setup", action="store_true")
    manual.add_argument("--resume", action="store_true")
    parser.add_argument("--headless", action="store_true")
    parser.add_argument("--no-dhcp", action="store_true")
    args, extra = parser.parse_known_args()
    if args.action != "service" and extra:
        parser.error(f"未知参数 {extra}")
    if args.resolved:
        options = (args.commands, args.machine, args.boot, args.disk,
                   args.setup, args.resume, args.headless, args.no_dhcp)
        require(args.action == "plan" and not any(options), "请单独使用 plan --resolved")
        data, _ = declaration()
        print(resolved_yaml(data), end="")
        return
    data, cfg = declaration()
    verify_sources(cfg)
    machines = cfg.spec.machines
    action = args.action
    if action == "service":
        require(cfg.spec.services and extra, "需要已声明的 HTTP 扩展和服务命令")
    if action not in ("plan", "build", "check", "server", "inside", "service") and action not in machines:
        parser.error(f"未知命令或机器 {action}")
    if args.machine is not None and args.machine not in machines:
        parser.error(f"未知机器 {args.machine}")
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
            build.build(cfg, resolved_yaml(data))
            print(cfg.spec.lab, "BUILD OK")
            return
        build.check(cfg, readback=action == "check")
        if action == "check":
            print(cfg.spec.lab, "CHECK OK")
            return
        require(os.geteuid() == 0, "请使用 wsl -u root 启动")
        if action == "service":
            service_command(cfg, extra)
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
