"""Delegate the portable quality gate to the pinned Forge CI engine."""

from __future__ import annotations

import argparse
import subprocess
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--checks-only", action="store_true", help="Run static checks without the test suites"
    )
    args = parser.parse_args(argv)
    installer = ["bash", "scripts/install_forge_ci.sh"]
    pin = subprocess.run(
        [*installer, "--version"], cwd=PROJECT_ROOT, stdout=subprocess.PIPE, text=True, check=False
    )
    if pin.returncode:
        return pin.returncode
    environment = PROJECT_ROOT / ".venv-quality"
    python = environment / "bin/python"
    installed = None
    if python.is_file() and (environment / "bin/forge-ci").is_file():
        result = subprocess.run(
            [
                str(python),
                "-I",
                "-c",
                "from importlib.metadata import version; print(version('forge-ci'))",
            ],
            capture_output=True,
            text=True,
            check=False,
        )
        if result.returncode == 0:
            installed = result.stdout.strip()
    if installed != pin.stdout.strip():
        result = subprocess.run(installer, cwd=PROJECT_ROOT, check=False)
        if result.returncode:
            return result.returncode
    action = "static" if args.checks_only else "validate"
    return subprocess.run(["ci/forge", action], cwd=PROJECT_ROOT, check=False).returncode


if __name__ == "__main__":
    raise SystemExit(main())
