"""展示解析结果，启动项、地址和命令都与实际执行共用。"""
from dataclasses import asdict, astuple
import shlex

from config.declarations import BlankDisk, Ovmf
from providers.network import dhcp_config
from providers.qemu import command
from config.resolve import ResolvedLab, boot_ids


def plan(lab: ResolvedLab, args):
    cfg = lab.spec
    net = cfg.network
    dhcp = net.dhcp
    print(f"{cfg.lab}  |  {len(cfg.machines)} 台虚拟机  |  QEMU 用户 {cfg.hostUser}")
    print(f"S  独立网络命名空间 · {net.bridge} {net.address} · HTTP http://{lab.network.endpoint}/")
    enabled = lab.network.dnsmasq_enabled(args.no_dhcp)
    if enabled:
        print("TFTP · build/www")
        print("DHCP", " – ".join(dhcp.pool), dhcp.lease)
    else:
        print("dnsmasq 未启动，DHCP 和 TFTP 均关闭")
    if dhcp.matches or dhcp.bootRules:
        print("网络分派规则（按请求匹配）" if enabled else "网络分派规则（未启用）")
        for tag, match in dhcp.matches.items():
            conditions = [f"{k}={v}" for k, v in asdict(match).items() if v is not None]
            print(f"  {tag} ← {' '.join(conditions)}")
        for rule in dhcp.bootRules:
            server = f"  serverAddress={rule.serverAddress}" if rule.serverAddress else ""
            print(f"  {', '.join(rule.tags)} → {rule.file}{server}")
    elif enabled:
        print("仅分配地址，不指定启动文件")
    for name, m in cfg.machines.items():
        if args.machine and name != args.machine:
            continue
        selected = lab.selection(name, args.boot, args.disk)
        order, disk, p = selected.order, selected.disk, selected.platform
        fw = m.firmware
        nic = m.nic
        print(f"\n{name}  {p.machine}/{p.accelerator}  CPU {p.cpu} × {m.vcpus}  {m.memoryMiB} MiB")
        print(f"  {p.video}/{p.display}  serial={p.serial}  defaultDevices={p.defaultDevices}  reboot={p.reboot}")
        if isinstance(fw, Ovmf):
            print("  OVMF", fw.code, "＋", fw.template)
        else:
            port = hex(fw.serialPort) if fw.serialPort is not None else "关闭"
            timeout = f" {fw.menuTimeoutMs} ms" if fw.menuTimeoutMs is not None else ""
            print(f"  SeaBIOS {fw.image}  {' → '.join(fw.bootDevices)}  menu={fw.menu}{timeout}  sercon={port}")
        print(f"  {nic.model}  PCI {nic.pciSlot}  {nic.mac}  {nic.ipv4.mode}  {nic.tap} → {net.bridge}")
        if nic.ipv4.mode == "static":
            print(f"  网卡静态 IPv4 {nic.ipv4.address}  网关 {nic.ipv4.gateway}")
        legacy = "default" if nic.disableLegacy is None else nic.disableLegacy
        print(f"  ROM={nic.rom or '禁用'}  disableLegacy={legacy}")
        if m.smbios:
            print("  SMBIOS", *astuple(m.smbios))
        numbers = boot_ids(m) if isinstance(fw, Ovmf) else {}
        for mode in order:
            origin = "固件 URL" if mode == "uri" else "DHCP " + mode.upper()
            if mode == "uri":
                config = m.httpBoot.ipv4
                ipv4 = f"static {config.address}  网关 {config.gateway}" if config.mode == "static" else "dhcp"
                origin += f"（IPv4 设备路径: {ipv4}） → {m.httpBoot.url}"
            if mode != "uri" and not enabled:
                origin += "（未启用）"
            label = f"Boot{numbers[mode]:04X}" if mode in numbers else "SeaBIOS ROM"
            print(f"  {label}  {origin}")
        if disk:
            s = cfg.storage
            sample = lab.disks[disk]
            parent, base = sample.parent, sample.base
            print(f"  {disk}.img  {s.sizeMiB} MiB 独立快照 ← {parent}")
            if isinstance(base, BlankDisk):
                print("  未分区")
            else:
                print("  GRUB", s.system.stateFile, *(f"{k}={v}" for k, v in base.grubEnv.items()))
                for filename in sample.esp_files or {}:
                    print(f"  ESP /{filename}")
        else:
            print("  无盘")
        if isinstance(fw, Ovmf):
            print(f"  固件变量 ← build/{selected.vars_file}")
        if args.commands:
            print(" ", shlex.join(command(cfg, selected, "<session>/vars.fd")))
    print("\n发布路径 → 来源")
    for dest, asset in lab.assets.items():
        renderer = f", renderer={asset.renderer}" if asset.renderer else ""
        modules = f", modules={' '.join(asset.modules)}" if asset.modules else ""
        print(f"  /{dest} → {asset.source} ({asset.kind}{renderer}{modules})")
    if args.commands and enabled:
        print("\ndnsmasq\n" + dhcp_config(lab.network), end="")
