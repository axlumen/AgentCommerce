"""冒烟测试：不依赖外部服务，只验证代码本身可编译、关键文件存在。"""
import compileall
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def test_all_python_files_compile():
    assert compileall.compile_dir(ROOT, quiet=2, maxlevels=10)


def test_key_files_exist():
    for name in ("main.py", "requirements.txt", "pyproject.toml"):
        assert (ROOT / name).is_file(), f"missing {name}"
