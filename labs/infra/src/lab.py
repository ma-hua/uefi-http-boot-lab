"""lab.sh 的命令行入口，负责参数、权限与实验目录锁。"""
import argparse
import fcntl
import os
import subprocess
import sys
from typing import get_args

import yaml

from orchestration import build
from providers import service
from config.model import declaration, resolved_yaml, verify_sources
from config.declarations import BootMode
from orchestration.plan import plan
from orchestration.runtime import client, service_command, serve
from config.schema import require


COMMANDS = ("plan", "build", "check", "server", "service", "run")


def parse_args(argv=None):
    parser = argparse.ArgumentParser()
    parser.add_argument("action", metavar="|".join((*COMMANDS, "<machine>")))
    parser.add_argument("--machine", help="plan 筛选机器，run 启动指定机器")
    parser.add_argument("--commands", action="store_true")
    parser.add_argument("--resolved", action="store_true", help="plan：仅输出合并后的完整 YAML，无需导入固件")
    parser.add_argument("--boot", choices=get_args(BootMode))
    parser.add_argument("--disk")
    manual = parser.add_mutually_exclusive_group()
    manual.add_argument("--setup", action="store_true")
    manual.add_argument("--resume", action="store_true")
    parser.add_argument("--headless", action="store_true")
    parser.add_argument("--no-dhcp", action="store_true")
    args, extra = parser.parse_known_args(argv)
    # 保留原有机器名简写，显式 run --machine 可启动与命令同名的机器。
    if args.action not in (*COMMANDS, "inside"):
        require(args.machine is None, "机器名不能重复指定")
        args.machine, args.action = args.action, "run"
    if args.action == "run":
        require(args.machine, "run 需要 --machine 指定机器")
    elif args.action != "plan":
        require(args.machine is None, "--machine 仅用于 plan 或 run")
    if args.action != "service" and extra:
        parser.error(f"未知参数 {extra}")
    return args, extra


def main():
    args, extra = parse_args()
    if args.resolved:
        options = (args.commands, args.machine, args.boot, args.disk,
                   args.setup, args.resume, args.headless, args.no_dhcp)
        require(args.action == "plan" and not any(options), "请单独使用 plan --resolved")
    data, cfg = declaration()
    service.validate(cfg, data)
    if args.resolved:
        print(resolved_yaml(data), end="")
        return
    verify_sources(cfg)
    machines = cfg.spec.machines
    action = args.action
    if action == "service":
        require(cfg.spec.services and extra, "需要已声明的 HTTP 扩展和服务命令")
    require(args.machine is None or args.machine in machines, f"未知机器 {args.machine}")
    if action == "plan":
        require(not (args.setup or args.resume or args.headless), "固件交互和显示参数仅适用于客户端")
        plan(cfg, args)
        return
    require(not args.commands, "--commands 用于 plan")
    require(not args.no_dhcp or action in ("server", "inside"), "--no-dhcp 用于 server")
    if action != "run":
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
