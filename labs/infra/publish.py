"""发布已分类的资源。构建器无需了解 YAML 结构和输入目录约定。"""
from pathlib import Path
import shutil
import subprocess

from resolve import ResolvedLab


def run(*args):
    subprocess.run(args, check=True)


def compile_efi(source, dest):
    run("x86_64-w64-mingw32-gcc-posix", "-std=c11", "-Os", "-Wall", "-ffreestanding",
        "-mno-red-zone", "-fno-stack-protector", "-fno-asynchronous-unwind-tables",
        "-nostdlib", "-s", "-Isrc",
        "-Wl,--subsystem,10,--image-base,0x400000,--no-insert-timestamp,-e,entry",
        source, "-o", dest)


def publish(lab: ResolvedLab, www: Path, temp: Path):
    for name, asset in lab.assets.items():
        dest = www / name
        dest.parent.mkdir(parents=True, exist_ok=True)
        if asset.kind == "efi":
            compile_efi(asset.source, dest)
        elif asset.kind == "file":
            shutil.copyfile(asset.source, dest)
        elif asset.kind == "ipxe":
            dest.write_text(asset.source.read_text().replace("@SERVER@", lab.network.endpoint))
        elif asset.requires_grub:
            rendered = temp / "rendered.cfg"
            rendered.write_text(asset.source.read_text().replace("@SERVER@", lab.network.endpoint))
            run("grub-script-check", rendered)
            if asset.kind == "grub-config":
                shutil.copyfile(rendered, dest)
                continue
            modules = ("sleep true serial normal efinet net http part_gpt fat ext2 search "
                       "search_label loadenv test chain linux cat configfile echo halt reboot")
            run("grub-mkstandalone", "-O", "x86_64-efi", "--locales=", "--fonts=", "--themes=",
                "--modules=" + modules, "-o", dest, f"boot/grub/grub.cfg={rendered}")
            run("grub-file", "--is-x86_64-efi", dest)
        else:
            raise ValueError(f"未知发布方式 {asset.kind}")
