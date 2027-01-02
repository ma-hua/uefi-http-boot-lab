"""发布已分类的资源。构建器无需了解 YAML 结构和输入目录约定。"""
import re
from pathlib import Path
import shutil
import subprocess

from config.resolve import Asset, ResolvedLab
from config.schema import require
from providers.service import hook


def run(*args):
    subprocess.run(args, check=True)


def compile_efi(source, dest):
    run("x86_64-w64-mingw32-gcc-posix", "-std=c11", "-Os", "-Wall", "-ffreestanding",
        "-mno-red-zone", "-fno-stack-protector", "-fno-asynchronous-unwind-tables",
        "-nostdlib", "-s", "-Isrc",
        "-Wl,--subsystem,10,--image-base,0x400000,--no-insert-timestamp,-e,entry",
        "-x", "c", source, "-o", dest)


def render_ipxe(lab: ResolvedLab, asset: Asset) -> str:
    text = asset.source.read_text().replace("@SERVER@", lab.network.endpoint)
    if asset.renderer:
        text = hook(lab.spec, "render_ipxe", {"template": text})
    require(text.startswith("#!ipxe\n"), f"{asset.source} 渲染后缺少 iPXE 脚本头")
    missing = re.search(r"@[A-Z][A-Z0-9_]*@", text)
    if missing:
        raise ValueError(f"{asset.source} 未展开模板变量 {missing.group()}")
    return text


def publish(lab: ResolvedLab, www: Path, temp: Path):
    www.mkdir(parents=True, exist_ok=True)
    for name, asset in lab.assets.items():
        dest = www / name
        dest.parent.mkdir(parents=True, exist_ok=True)
        if asset.kind == "efi":
            compile_efi(asset.source, dest)
        elif asset.copy_verbatim:
            shutil.copyfile(asset.source, dest)
        elif asset.kind == "ipxe":
            dest.write_text(render_ipxe(lab, asset))
        elif asset.requires_grub:
            rendered = temp / "rendered.cfg"
            rendered.write_text(asset.source.read_text().replace("@SERVER@", lab.network.endpoint))
            run("grub-script-check", rendered)
            if asset.kind == "grubConfig":
                shutil.copyfile(rendered, dest)
                continue
            modules = ["--modules=" + " ".join(asset.modules)] if asset.modules else []
            run("grub-mkstandalone", "-O", "x86_64-efi", "--locales=", "--fonts=", "--themes=",
                *modules, "-o", dest, f"boot/grub/grub.cfg={rendered}")
            run("grub-file", "--is-x86_64-efi", dest)
        else:
            raise ValueError(f"未知发布方式 {asset.kind}")
