"""基于普通文件生成磁盘，不挂载宿主机块设备。"""
from pathlib import Path
import shutil
import subprocess

from config.declarations import BlankDisk, Storage
from providers.publish import compile_efi
from config.resolve import DiskImage
from config.schema import require

MIB = 1024**2


def run(*args):
    subprocess.run(args, check=True)


def image(path, size):
    with path.open("wb") as f:
        f.truncate(size * MIB)


def embed(disk, part, offset):
    with disk.open("r+b") as dst, part.open("rb") as src:
        dst.seek(offset * MIB)
        shutil.copyfileobj(src, dst)


def disks(s: Storage, images: dict[str, DiskImage], dest: Path, temp: Path):
    """只处理普通文件，全程不需要挂载、loop 设备或物理磁盘。"""
    dest.mkdir()
    esp, system = s.esp, s.system
    base, fat, loader = temp / "base", temp / "fat", temp / "loader.efi"
    image(base, s.sizeMiB)
    run("parted", "-s", base, "mklabel", s.partitionTable,
        "mkpart", "ESP", esp.filesystem, f"{esp.startMiB}MiB", f"{esp.endMiB}MiB",
        "set", "1", "esp", "on", "mkpart", "system", system.filesystem,
        f"{system.startMiB}MiB", f"{system.endMiB}MiB")
    compile_efi(esp.source, loader)
    image(fat, esp.size_mib)
    run("mformat", "-i", fat, "-v", esp.label, "::")
    for parent in reversed(Path(esp.loader).parents):
        if parent != Path("/"):
            run("mmd", "-i", fat, "::" + str(parent))
    run("mcopy", "-i", fat, loader, "::" + esp.loader)
    embed(base, fat, esp.startMiB)

    root = temp / "root"
    env = root / system.stateFile.lstrip("/")
    env.parent.mkdir(parents=True)
    for name, sample in images.items():
        disk = dest / (name + ".img")
        require(not disk.exists(), f"磁盘输出路径冲突 {disk}")
        spec = sample.base
        if isinstance(spec, BlankDisk):
            image(disk, s.sizeMiB)
        elif sample.esp_files is None:
            run("grub-editenv", env, "create")
            run("grub-editenv", env, "set", *(f"{k}={v}" for k, v in spec.grubEnv.items()))
            fs = temp / "system"
            image(fs, system.size_mib)
            run("mkfs." + system.filesystem, "-q", "-F", "-L", system.label, "-d", root, fs)
            shutil.copyfile(base, disk)
            embed(disk, fs, system.startMiB)

    # 所有父盘就绪后再克隆。空映射表示仅复制，不写附加文件。
    for name, sample in images.items():
        if sample.esp_files is None:
            continue
        disk = dest / (name + ".img")
        require(not disk.exists(), f"磁盘输出路径冲突 {disk}")
        shutil.copyfile(dest / (sample.parent + ".img"), disk)
        source = temp / "esp-file"
        for filename, content in sample.esp_files.items():
            source.write_bytes(content.encode("utf-8"))
            run("mcopy", "-i", f"{disk}@@{esp.startMiB * MIB}", source, "::/" + filename)
