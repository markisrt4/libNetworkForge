"""Run hardware-independent quality checks."""

import argparse
import os
import shutil
import subprocess
import sys


def ruff_executable() -> str | None:
    return shutil.which("ruff")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--checks-only", action="store_true")
    args = parser.parse_args()
    ruff = ruff_executable()
    if ruff is None:
        print("Ruff is required", file=sys.stderr)
        return 1
    mypy_command = [sys.executable, "-m", "mypy"]
    if (
        sys.platform == "android"
        or os.environ.get("TERMUX_VERSION")
        or os.environ.get("PREFIX", "").endswith("/com.termux/files/usr")
    ):
        mypy_command.append("--no-native-parser")
    commands = [
        [ruff, "check", "."],
        [ruff, "format", "--check", "."],
        mypy_command,
        [sys.executable, "ci/check_doxygen_contracts.py"],
        [sys.executable, "ci/check_markdown_links.py"],
        [sys.executable, "ci/check_mermaid_legends.py"],
        [sys.executable, "ci/check_python_module_size.py"],
    ]
    if not args.checks_only:
        commands.append([sys.executable, "ci/run_tests.py"])
    results = [subprocess.run(command, check=False).returncode for command in commands]
    return int(any(results))


if __name__ == "__main__":
    raise SystemExit(main())
