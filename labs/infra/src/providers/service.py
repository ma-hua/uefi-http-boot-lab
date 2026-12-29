"""实验 HTTP 扩展入口。只在普通用户进程内加载实验代码。"""
import json
import os
from pathlib import Path
import runpy
import subprocess
import sys

if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from config.declarations import Lab
from config.resolve import ResolvedLab
from config.schema import require


def provider(path: str):
    require(os.geteuid() != 0, "不能以 root 加载实验服务")
    return runpy.run_path(path)


def hook(spec: Lab, action: str, payload: dict, root: Path = Path(".")) -> str:
    if not spec.services:
        raise ValueError("未声明 HTTP 扩展")
    http = spec.services.http
    path = root / http.provider
    require(path.is_file() and path.resolve().parent == root.resolve() / "services" and not path.is_symlink(),
            f"实验服务路径无效 {path}")
    cmd = [sys.executable, "-B", str(Path(__file__).resolve()), http.provider, action]
    if os.geteuid() == 0:
        cmd = ["runuser", "-u", spec.hostUser, "--", *cmd]
    result = subprocess.run(cmd, cwd=root, input=json.dumps([http.config, payload]),
                            capture_output=True, text=True)
    require(result.returncode == 0, f"{http.provider} {action}: {result.stderr.strip()}")
    return result.stdout


def validate(lab: ResolvedLab, data: dict, root: Path = Path(".")):
    if lab.spec.services:
        hook(lab.spec, "validate", {
            "needs_renderer": any(a.renderer for a in lab.assets.values()),
            "machines": data["machines"],
            "dhcp": data["network"]["dhcp"],
            "assets": {name: asset.kind for name, asset in lab.assets.items()},
        }, root)


def invoke(path, action, *args):
    module = provider(path)

    def entry(name):
        require(callable(module.get(name)), f"{path} 未实现 {name}")
        return module[name]

    if action == "command":
        entry("command")(*args)
        return

    config, payload = json.load(sys.stdin)
    if action == "validate":
        entry("configure_http")
        if payload.pop("needs_renderer"):
            entry("render_ipxe")
        if "validate" in module:
            entry("validate")(config, **payload)
    elif action == "render_ipxe":
        output = entry("render_ipxe")(config, **payload)
        require(isinstance(output, str), "render_ipxe 应返回文本")
        sys.stdout.write(output)
    else:
        raise ValueError(f"未知 HTTP 扩展操作 {action}")


if __name__ == "__main__":
    try:
        invoke(*sys.argv[1:])
    except ValueError as exc:
        sys.exit(str(exc))
