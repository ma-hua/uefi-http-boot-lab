"""展示解析结果，启动项、地址和命令都与实际执行共用。"""
from dataclasses import astuple
import shlex

from declarations import BlankDisk, CapabilityDhcp, Ovmf
from network import dhcp_config
from qemu import command
from resolve import ResolvedLab


def plan(lab: ResolvedLab, args):
    cfg = lab.spec
    net = cfg.network
    dhcp = net.dhcp
    print(f"{cfg.lab}  |  {len(cfg.machines)} 台虚拟机  |  QEMU 用户 {cfg.hostUser}")
    print(f"S  独立网络命名空间 · {net.bridge} {net.address} · HTTP http://{lab.network.endpoint}/")
    if dhcp.enabled and not args.no_dhcp:
        if isinstance(dhcp, CapabilityDhcp):
            dispatch = "按请求能力分派"
        else:
            dispatch = "按 MAC 指定启动文件" if dhcp.bootFiles else "仅分配地址，不指定启动文件"
        print("DHCP", " – ".join(dhcp.pool), dhcp.lease, dispatch)
    else:
        print("DHCP 关闭，若没有手动设置 IP，固件的 DHCP 请求不会得到应答")
    for name, m in cfg.machines.items():
        if args.machine and name != args.machine:
            continue
        order, disk = lab.selection(name, args.boot, args.disk)
        p = cfg.platform_for(name)
        fw = m.firmware
        nic = m.nic
        print(f"\n{name}  {p.machine}/{p.accelerator}  CPU {p.cpu} × {m.vcpus}  {m.memoryMiB} MiB")
        print(f"  {p.video}/{p.display}  serial={p.serial}  defaultDevices={p.defaultDevices}  reboot={p.reboot}")
        if isinstance(fw, Ovmf):
            print("  OVMF", fw.code, "＋", fw.template, "setup=" + fw.setup)
        else:
            port = hex(fw.serialPort) if fw.serialPort is not None else "关闭"
            timeout = f" {fw.menuTimeoutMs} ms" if fw.menuTimeoutMs is not None else ""
            print(f"  SeaBIOS {fw.image}  {' → '.join(fw.bootDevices)}  menu={fw.menu}{timeout}  sercon={port}")
        print(f"  {nic.model}  PCI {nic.pciSlot}  {nic.mac}  {nic.ipv4}  {nic.tap} → {net.bridge}")
        if nic.staticIpv4:
            print(f"  静态 IPv4 {nic.staticIpv4.address}  网关 {nic.staticIpv4.gateway}")
        legacy = "default" if nic.disableLegacy is None else nic.disableLegacy
        print(f"  ROM={nic.rom or '禁用'}  disableLegacy={legacy}")
        if m.smbios:
            print("  SMBIOS", *astuple(m.smbios))
        for mode in order:
            entry = lab.entries[name][mode]
            origin = "固件 URL" if mode == "uri" else "DHCP " + mode.upper()
            label = "SeaBIOS ROM" if entry.number is None else f"Boot{entry.number:04X}"
            print(f"  {label}  {origin} → {entry.url}")
        if "pxe" in order and lab.network.ipxe_url:
            print("  iPXE →", lab.network.ipxe_url)
        if disk:
            s = cfg.storage
            sample = lab.disks[disk]
            parent, base = sample.parent, sample.base
            state = "未分区" if isinstance(base, BlankDisk) else f"{base.role} {base.version} {base.status}"
            flag = f" + ESP /{sample.marker}" if sample.marker else ""
            print(f"  {disk}.img  {s.sizeMiB} MiB 独立快照 ← {parent} ({state}){flag}")
        else:
            print("  无盘")
        if isinstance(fw, Ovmf):
            print(f"  固件变量 ← build/vars/{name}-{order[0]}.fd")
        if args.commands:
            print(" ", shlex.join(command(cfg, name, disk, "<session>/vars.fd")))
    print("\n发布路径 → 来源")
    for dest, asset in lab.assets.items():
        print(f"  /{dest} → {asset.source} ({asset.declaration_kind})")
    if args.commands and dhcp.enabled and not args.no_dhcp:
        print("\ndnsmasq\n" + dhcp_config(lab), end="")
