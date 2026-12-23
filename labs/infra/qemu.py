"""plan 和客户端共享的 QEMU 命令生成器。"""
from dataclasses import asdict
from pathlib import Path

from declarations import Lab


def command(cfg: Lab, name, disk, var, setup=False, headless=False):
    """plan --commands 与真正的启动命令共用此函数。"""
    p = cfg.platform
    m = cfg.machines[name]
    nic = m.nic
    fw = p.firmware
    display = "none" if headless else p.display
    args = [
        "qemu-system-x86_64", "-name", cfg.lab + "-" + name, "-nodefaults", "-no-reboot",
        "-machine", f"{p.machine},accel={p.accelerator}", "-cpu", p.cpu,
        "-smp", str(m.vcpus), "-m", str(m.memoryMiB),
        "-device", p.video, "-display", display,
    ]
    if setup and fw.setup == "paused-monitor":
        args += ["-monitor", "stdio", "-S"]
    else:
        args += ["-serial", p.serial]
        if setup and fw.setup == "paused-serial":
            args += ["-S"]
    nic_options = "romfile="
    if m.bios:
        args += ["-bios", m.bios.image, "-boot", "order=n",
                 "-fw_cfg", "name=etc/sercon-port,file=build/sercon-port.bin"]
        # 固定版本的 virtio iPXE ROM 对应现代 PCI 设备 ID 1af4:1041。
        nic_options += str(Path(m.bios.rom).resolve()) + ",disable-legacy=on"
    else:
        args += ["-drive", f"if=pflash,unit=0,format=raw,readonly=on,file={fw.code}",
                 "-drive", f"if=pflash,unit=1,format=raw,file={var}"]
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
