"""Print the latest ready session or the preceding session with client runs."""

import argparse
import json
from pathlib import Path

parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument("lab", help="例如 LAB-01")
parser.add_argument("--previous", action="store_true", help="上一轮有客户机记录的会话")
args = parser.parse_args()

lab = Path("labs") / args.lab
evidence = lab / "evidence"
try:
    state = json.loads((evidence / "latest.json").read_text())
    session = lab / state["session"]
except (OSError, ValueError, KeyError) as error:
    parser.error(f"无法读取 {evidence}/latest.json，请确认服务已显示 READY。{error}")

if not session.is_dir():
    parser.error(f"会话目录不存在：{session}")
if args.previous:
    for path in sorted(evidence.glob("????????-??????-*"), reverse=True):
        if path.name < session.name and any(path.glob("*/launch.yaml")):
            session = path
            break
    else:
        parser.error("未找到上一轮客户机记录")

print(session)
