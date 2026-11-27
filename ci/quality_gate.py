"""Run hardware-independent quality checks."""

import subprocess
import sys


def main() -> int:
    commands = [
        ["ruff", "check", "."],
        ["ruff", "format", "--check", "."],
        [sys.executable, "-m", "mypy"],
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
