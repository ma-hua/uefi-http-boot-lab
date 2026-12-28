"""发布已分类的资源。构建器无需了解 YAML 结构和输入目录约定。"""
from pathlib import Path
import shutil
import subprocess

from resolve import ResolvedLab
from schema import require


def run(*args):
    subprocess.run(args, check=True)


def compile_efi(source, dest):
    run("x86_64-w64-mingw32-gcc-posix", "-std=c11", "-Os", "-Wall", "-ffreestanding",
        "-mno-red-zone", "-fno-stack-protector", "-fno-asynchronous-unwind-tables",
        "-nostdlib", "-s", "-Isrc",
        "-Wl,--subsystem,10,--image-base,0x400000,--no-insert-timestamp,-e,entry",
        source, "-o", dest)


def render_ipxe(lab: ResolvedLab, template: str) -> str:
    lines = []
    for line in template.replace("@SERVER@", lab.network.endpoint).splitlines(keepends=True):
        if "@PRODUCT@" not in line and "@ROLE@" not in line:
            lines.append(line)
            continue
        policy = lab.spec.registration
        if policy is None:
            raise ValueError("iPXE 产品模板需要 registration")
        require("@PRODUCT@" in line and "@ROLE@" in line, "iPXE 产品模板需在同一行声明产品与角色")
        for product, assignment in policy.products.items():
            lines.append(line.replace("@PRODUCT@", product).replace("@ROLE@", assignment.role))
    return "".join(lines)


def publish(lab: ResolvedLab, www: Path, temp: Path):
    for name, asset in lab.assets.items():
        dest = www / name
        dest.parent.mkdir(parents=True, exist_ok=True)
        if asset.kind == "efi":
            compile_efi(asset.source, dest)
        elif asset.kind == "file":
            shutil.copyfile(asset.source, dest)
        elif asset.kind == "ipxe":
            dest.write_text(render_ipxe(lab, asset.source.read_text()))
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
