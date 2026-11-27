"""Run hardware-independent quality checks."""

import os
import subprocess
import sys


def main() -> int:
    mypy_command = [sys.executable, "-m", "mypy"]
    if (
        sys.platform == "android"
        or os.environ.get("TERMUX_VERSION")
        or (os.environ.get("PREFIX", "").endswith("/com.termux/files/usr"))
    ):
        mypy_command.append("--no-native-parser")
    commands = [
        ["ruff", "check", "."],
        ["ruff", "format", "--check", "."],
        mypy_command,
        [sys.executable, "ci/check_doxygen_contracts.py"],
        [sys.executable, "ci/check_markdown_links.py"],
        [sys.executable, "ci/check_mermaid_legends.py"],
        [sys.executable, "ci/check_python_module_size.py"],
        [sys.executable, "-m", "pytest"],
    ]
    results = [subprocess.run(command, check=False).returncode for command in commands]
    return int(any(results))


if __name__ == "__main__":
    raise SystemExit(main())
