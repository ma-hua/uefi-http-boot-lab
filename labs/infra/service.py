"""实验 HTTP 扩展入口。只在普通用户进程内加载实验代码。"""
import json
import os
from pathlib import Path
import runpy
import subprocess
import sys

from declarations import Lab
from schema import require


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


if __name__ == "__main__":
    path, action, *args = sys.argv[1:]
    try:
        module = provider(path)
        require(action in module and callable(module[action]), f"{path} 未实现 {action}")
        if action == "command":
            module[action](*args)
        else:
            config, payload = json.load(sys.stdin)
            output = module[action](config, **payload)
            if action == "render_ipxe":
                require(isinstance(output, str), "render_ipxe 应返回文本")
                sys.stdout.write(output)
    except ValueError as exc:
        sys.exit(str(exc))
