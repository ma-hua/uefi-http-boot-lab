"""plan 和客户端共享的 QEMU 命令生成器。"""
from dataclasses import asdict
from pathlib import Path
from typing import get_args

from config.declarations import ComPort, Lab, Ovmf, SeaBios
from providers.firmware import serial_file
from config.resolve import Selection


def bios_boot(fw: SeaBios) -> str:
    devices = {"network": "n", "disk": "c"}
    options = ["order=" + "".join(devices[device] for device in fw.bootDevices)]
    if fw.menu != "firmware-default":
        options.append("menu=on" if fw.menu == "enabled" else "menu=off")
    if fw.menuTimeoutMs is not None:
        options.append(f"splash-time={fw.menuTimeoutMs}")
    return ",".join(options)


def command(cfg: Lab, selection: Selection, var, setup=False, headless=False):
    """plan --commands 与真正的启动命令共用此函数。"""
    name, disk, p = selection.name, selection.disk, selection.platform
    m = cfg.machines[name]
    nic = m.nic
    fw = m.firmware
    display = "none" if headless else p.display
    args = ["qemu-system-x86_64", "-name", cfg.lab + "-" + name]
    if not p.defaultDevices:
        args.append("-nodefaults")
    if not p.reboot:
        args.append("-no-reboot")
    args += [
        "-machine", f"{p.machine},accel={p.accelerator}", "-cpu", p.cpu,
        "-smp", str(m.vcpus), "-m", str(m.memoryMiB),
        "-device", p.video, "-display", display,
    ]
    if setup and isinstance(fw, Ovmf) and fw.setup == "paused-monitor":
        args += ["-monitor", "stdio", "-S"]
    else:
        if isinstance(fw, SeaBios) and fw.serialPort is not None:
            # QEMU 按 -serial 的出现顺序分配 COM1 至 COM4。
            args += ["-serial", "null"] * get_args(ComPort).index(fw.serialPort)
        args += ["-serial", p.serial]
        if setup and isinstance(fw, Ovmf) and fw.setup == "paused-serial":
            args += ["-S"]
    if isinstance(fw, SeaBios):
        args += ["-bios", fw.image, "-boot", bios_boot(fw)]
        if fw.serialPort is not None:
            args += ["-fw_cfg", f"name=etc/sercon-port,file=build/{serial_file(name).as_posix()}"]
    else:
        args += ["-drive", f"if=pflash,unit=0,format=raw,readonly=on,file={fw.code}",
                 "-drive", f"if=pflash,unit=1,format=raw,file={var}"]
    nic_options = "romfile=" + (str(Path(nic.rom).resolve()) if nic.rom else "")
    if nic.disableLegacy is not None:
        nic_options += ",disable-legacy=" + ("on" if nic.disableLegacy else "off")
    args += [
        "-netdev", f"tap,id=lab,ifname={nic.tap},script=no,downscript=no",
        "-device", f"{nic.model},netdev=lab,mac={nic.mac},{nic_options},addr={nic.pciSlot:#x}",
    ]
    if m.smbios:
        args += ["-smbios", "type=1," + ",".join(k + "=" + v for k, v in asdict(m.smbios).items())]
    if disk:
        s = cfg.storage
        args += ["-drive", f"file=build/disks/{disk}.img,format={s.format},if={s.interface},snapshot={'on' if s.snapshot else 'off'}"]
    return args
