"""从一个实验目录构建。仅在全部校验成功后替换该实验的 build/。"""
from pathlib import Path
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory

import yaml

import firmware
from declarations import SeaBios
from model import DEFAULTS, digest, resolved
from network import dhcp_config
from publish import publish
from resolve import ResolvedLab
from schema import require
from storage import MIB, disks

OUT = Path("build")


def inputs(cfg: ResolvedLab):
    paths = [DEFAULTS, Path("lab.yaml"), Path("lab.sh"), Path("../infra/toolchain.lock"),
             *Path("../infra").glob("*.py"), *map(Path, cfg.spec.sha256)]
    if cfg.spec.services:
        paths.append(Path(cfg.spec.services.http.provider))
    for folder in ("src", "config"):
        paths.extend(p for p in Path(folder).rglob("*") if p.is_file())
    return {str(p): digest(p) for p in sorted(paths)}


def outputs(folder):
    return {str(p.relative_to(folder)): digest(p) for p in sorted(folder.rglob("*"))
            if p.is_file() and p != folder / "manifest.yaml"}


def toolchain(cfg: ResolvedLab):
    lock = yaml.safe_load(Path("../infra/toolchain.lock").read_text())
    expected = dict(lock["base"])
    if any(asset.requires_grub for asset in cfg.assets.values()):
        expected.update(lock["grub"])
    if cfg.spec.storage:
        expected.update(lock["storage"])
    info = subprocess.check_output(["dpkg-query", "-W", *expected], text=True)
    actual = dict(line.split() for line in info.splitlines())
    for name, version in expected.items():
        if actual.get(name) != version:
            print(f"版本偏差 · {name} 基线 {version}，实际 {actual.get(name)}", file=sys.stderr)
    return actual


def boot_images(cfg, folder):
    cfg = resolved(cfg)
    for name, machine in cfg.spec.machines.items():
        if isinstance(machine.firmware, SeaBios):
            continue
        for first in machine.bootOrder:
            path = folder / "vars" / f"{name}-{first}.fd"
            yield path, machine.firmware.template, firmware.records(cfg.spec.lab, machine, first)


def build(cfg: ResolvedLab, effective_yaml: str):
    before = inputs(cfg)
    versions = toolchain(cfg)
    require(not OUT.is_symlink() and OUT.resolve().parent == Path.cwd(), "build 目录越界")
    with TemporaryDirectory(dir=".", prefix=".build-") as stage, TemporaryDirectory() as scratch:
        folder = Path(stage) / "new"
        (folder / "vars").mkdir(parents=True)
        (folder / "resolved.yaml").write_text(effective_yaml, encoding="utf-8")
        for name, machine in cfg.spec.machines.items():
            fw = machine.firmware
            if isinstance(fw, SeaBios) and fw.serialPort is not None:
                (folder / firmware.serial_file(name)).write_bytes(fw.serialPort.to_bytes(2, "little"))
        publish(cfg, folder / "www", Path(scratch))
        if cfg.spec.storage:
            disks(cfg.spec.storage, cfg.disks, folder / "disks", Path(scratch))
        for path, template, records in boot_images(cfg, folder):
            firmware.write(template, path, records)
        (folder / "dhcp.conf").write_text(dhcp_config(cfg))
        subprocess.run(["dnsmasq", "--test", "-C", folder / "dhcp.conf"], check=True)
        require(before == inputs(cfg), "构建期间输入发生变化，请重新构建")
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
    cfg = resolved(cfg)
    path = OUT / "manifest.yaml"
    require(path.is_file(), "请先执行 bash lab.sh build")
    manifest = yaml.safe_load(path.read_text())
    require(inputs(cfg) == manifest["inputs"], "声明、源码或资源已变化，请重新构建")
    require(toolchain(cfg) == manifest["packages"], "工具版本变化，请核对环境后重新构建")
    require(dhcp_config(cfg) == (OUT / "dhcp.conf").read_text(), "DHCP 配置与声明不符")
    require(outputs(OUT) == manifest["outputs"], "构建产物缺失、被修改或存在多余文件，请重新构建")
    if readback:
        for image, _, records in boot_images(cfg, OUT):
            firmware.verify(image, records)
            print("OVMF OK", image)
