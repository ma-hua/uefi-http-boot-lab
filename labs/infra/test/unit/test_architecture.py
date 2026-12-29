"""检查入口位置和生产代码的静态导入方向。"""
import ast
from pathlib import Path
import subprocess
import sys
import unittest


SRC = Path(__file__).resolve().parents[2] / "src"
ALLOWED = {
    "config": {"config"},
    "providers": {"config", "providers"},
    "orchestration": {"config", "providers", "orchestration"},
}


class ArchitectureTests(unittest.TestCase):
    def test_direct_entry_points_without_pythonpath(self):
        for script in (SRC / "lab.py", SRC / "providers/firmware.py"):
            with self.subTest(script=script.name):
                subprocess.run([sys.executable, "-E", "-B", script, "--help"],
                               cwd=SRC.parent, stdout=subprocess.DEVNULL, check=True)

    def test_layout(self):
        self.assertEqual({p.name for p in SRC.glob("*.py")}, {"lab.py"})
        self.assertEqual({p.relative_to(SRC).parts[0] for p in SRC.glob("*/**/*.py")}, set(ALLOWED))

    def test_import_direction(self):
        for layer, allowed in ALLOWED.items():
            for path in (SRC / layer).rglob("*.py"):
                tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
                for node in ast.walk(tree):
                    if isinstance(node, ast.Import):
                        names = [alias.name for alias in node.names]
                    elif isinstance(node, ast.ImportFrom) and not node.level:
                        names = [node.module]
                    else:
                        continue
                    for name in names:
                        package = name.split(".")[0]
                        if package in ALLOWED or package == "lab":
                            with self.subTest(file=str(path.relative_to(SRC)), line=node.lineno):
                                self.assertIn(package, allowed)
