"""从一个实验目录构建。仅在全部校验成功后替换该实验的 build/。"""
from pathlib import Path
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory

import yaml

import firmware
from model import dhcp_config, digest, endpoint, require

OUT = Path("build")
MIB = 1024**2


def run(*args):
    subprocess.run(args, check=True)


def compile_efi(source, dest):
    run("x86_64-w64-mingw32-gcc-posix", "-std=c11", "-Os", "-Wall", "-ffreestanding",
        "-mno-red-zone", "-fno-stack-protector", "-fno-asynchronous-unwind-tables",
        "-nostdlib", "-s", "-Isrc",
        "-Wl,--subsystem,10,--image-base,0x400000,--no-insert-timestamp,-e,entry",
        source, "-o", dest)


def publish(cfg, www, temp):
    for name, recipe in cfg["publish"].items():
        dest = www / name
        dest.parent.mkdir(parents=True, exist_ok=True)
        kind, path = next(iter(recipe.items()))
        if kind == "efi":
            compile_efi(path, dest)
        elif path.startswith("optional/"):
            shutil.copyfile(path, dest)
        else:
            rendered = temp / Path(path).name
            rendered.write_text(Path(path).read_text().replace("@SERVER@", endpoint(cfg)))
            if not name.endswith(".ipxe"):
                run("grub-script-check", rendered)
            if kind == "file":
                shutil.copyfile(rendered, dest)
                continue
            modules = ("sleep true serial normal efinet net http part_gpt fat ext2 search "
                       "search_label loadenv test chain linux cat configfile echo halt reboot")
            run("grub-mkstandalone", "-O", "x86_64-efi", "--locales=", "--fonts=", "--themes=",
                "--modules=" + modules, "-o", dest, f"boot/grub/grub.cfg={rendered}")
            run("grub-file", "--is-x86_64-efi", dest)


def image(path, size):
    with path.open("wb") as f:
        f.truncate(size * MIB)


def embed(disk, part, offset):
    with disk.open("r+b") as dst, part.open("rb") as src:
        dst.seek(offset * MIB)
        shutil.copyfileobj(src, dst)


def disks(s, dest, temp):
    """只处理普通文件，全程不需要挂载、loop 设备或物理磁盘。"""
    dest.mkdir()
    esp, system = s["esp"], s["system"]
    base, fat, loader = temp / "base", temp / "fat", temp / "loader.efi"
    image(base, s["sizeMiB"])
    run("parted", "-s", base, "mklabel", s["partitionTable"],
        "mkpart", "ESP", esp["filesystem"], f"{esp['startMiB']}MiB", f"{esp['endMiB']}MiB",
        "set", "1", "esp", "on", "mkpart", "system", system["filesystem"],
        f"{system['startMiB']}MiB", f"{system['endMiB']}MiB")
    compile_efi(esp["source"], loader)
    image(fat, esp["endMiB"] - esp["startMiB"])
    run("mformat", "-i", fat, "-v", esp["label"], "::")
    run("mmd", "-i", fat, "::/EFI", "::/EFI/BOOT")
    run("mcopy", "-i", fat, loader, "::" + esp["loader"])
    embed(base, fat, esp["startMiB"])

    root = temp / "root"
    env = root / system["stateFile"].lstrip("/")
    env.parent.mkdir(parents=True)
    for name, spec in s["disks"].items():
        disk = dest / (name + ".img")
        if spec.get("blank"):
            image(disk, s["sizeMiB"])
        elif "copyOf" not in spec:
            run("grub-editenv", env, "create")
            run("grub-editenv", env, "set", "device_role=" + spec["role"],
                "installed_version=" + spec["version"], "install_status=" + spec["status"])
            fs = temp / "system"
            image(fs, system["endMiB"] - system["startMiB"])
            run("mkfs." + system["filesystem"], "-q", "-F", "-L", system["label"], "-d", root, fs)
            shutil.copyfile(base, disk)
            embed(disk, fs, system["startMiB"])

    # 第二遍复制完整父盘，只往 ESP 写标记。YAML 中样本顺序不影响结果。
    for name, spec in s["disks"].items():
        if "copyOf" in spec:
            disk = dest / (name + ".img")
            shutil.copyfile(dest / (spec["copyOf"] + ".img"), disk)
            marker = spec["marker"]
            flag = temp / "flag"
            flag.write_text(marker + "\n")
            run("mcopy", "-i", f"{disk}@@{esp['startMiB'] * MIB}", flag, "::/" + marker)


def inputs():
    paths = [Path("lab.yaml"), Path("lab.sh"), Path("../infra/toolchain.lock"), *Path("../infra").glob("*.py")]
    for folder in ("src", "config", "firmware", "optional"):
        paths.extend(p for p in Path(folder).rglob("*") if p.is_file())
    return {str(p): digest(p) for p in sorted(paths)}


def outputs(folder):
    return {str(p.relative_to(folder)): digest(p) for p in sorted(folder.rglob("*"))
            if p.is_file() and p != folder / "manifest.yaml"}


def toolchain(cfg):
    lock = yaml.safe_load(Path("../infra/toolchain.lock").read_text())
    expected = dict(lock["base"])
    if any("grub" in recipe for recipe in cfg["publish"].values()):
        expected.update(lock["grub"])
    if "storage" in cfg:
        expected.update(lock["storage"])
    info = subprocess.check_output(["dpkg-query", "-W", *expected], text=True)
    actual = dict(line.split() for line in info.splitlines())
    for name, version in expected.items():
        if actual.get(name) != version:
            print(f"版本偏差 · {name} 基线 {version}，实际 {actual.get(name)}", file=sys.stderr)
    return actual


def boot_images(cfg, folder):
    for name, machine in cfg["machines"].items():
        if "bios" in machine:
            continue
        for first in machine["bootOrder"]:
            path = folder / "vars" / f"{name}-{first}.fd"
            yield path, firmware.records(cfg["lab"], machine, first)


def build(cfg):
    before = inputs()
    versions = toolchain(cfg)
    require(not OUT.is_symlink() and OUT.resolve().parent == Path.cwd(), "build 目录越界")
    with TemporaryDirectory(dir=".", prefix=".build-") as stage, TemporaryDirectory() as scratch:
        folder = Path(stage) / "new"
        (folder / "vars").mkdir(parents=True)
        publish(cfg, folder / "www", Path(scratch))
        if "storage" in cfg:
            disks(cfg["storage"], folder / "disks", Path(scratch))
        for path, records in boot_images(cfg, folder):
            firmware.write(cfg["platform"]["firmware"]["template"], path, records)
        (folder / "dhcp.conf").write_text(dhcp_config(cfg))
        run("dnsmasq", "--test", "-C", folder / "dhcp.conf")
        require(before == inputs(), "构建期间输入发生变化，请重新构建")
        manifest = dict(packages=versions, inputs=before, outputs=outputs(folder))
        (folder / "manifest.yaml").write_text(yaml.safe_dump(manifest, sort_keys=False))
        old = Path(stage) / "previous"
        if OUT.exists():
            OUT.rename(old)
        try:
            folder.rename(OUT)
        except OSError:
            if old.exists():
                old.rename(OUT)
            raise


def check(cfg, readback=False):
    path = OUT / "manifest.yaml"
    require(path.is_file(), "请先执行 bash lab.sh build")
    manifest = yaml.safe_load(path.read_text())
    require(inputs() == manifest["inputs"], "声明、源码或资源已变化，请重新构建")
    require(toolchain(cfg) == manifest["packages"], "工具版本变化，请核对环境后重新构建")
    require(dhcp_config(cfg) == (OUT / "dhcp.conf").read_text(), "DHCP 配置与声明不符")
    require(outputs(OUT) == manifest["outputs"], "构建产物缺失、被修改或存在多余文件，请重新构建")
    if readback:
        for image, records in boot_images(cfg, OUT):
            firmware.verify(image, records)
            print("OVMF OK", image)
