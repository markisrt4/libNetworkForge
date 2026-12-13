"""Delegate the portable quality gate to the pinned Forge CI engine."""

from __future__ import annotations

import argparse
import os
import shutil
import subprocess
import sys
from importlib.metadata import PackageNotFoundError, version
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]


def ruff_executable() -> str | None:
    """Resolve Ruff in the selected quality environment."""
    venv_ruff = Path(sys.executable).with_name("ruff")
    return str(venv_ruff) if venv_ruff.is_file() else shutil.which("ruff")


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
    try:
        installed = version("forge-ci")
    except PackageNotFoundError:
        installed = None
    interpreter = sys.executable
    if installed != pin.stdout.strip():
        result = subprocess.run(installer, cwd=PROJECT_ROOT, check=False)
        if result.returncode:
            return result.returncode
        interpreter = str(PROJECT_ROOT / ".venv-quality" / "bin" / "python")
    environment = os.environ.copy()
    environment["PATH"] = str(Path(interpreter).parent) + os.pathsep + environment.get("PATH", "")
    actions = ["check", "types", "docs", "size"] if args.checks_only else ["validate"]
    results = [
        subprocess.run(
            [
                interpreter,
                "-I",
                "-c",
                "from forge_ci.cli import main; raise SystemExit(main())",
                action,
            ],
            cwd=PROJECT_ROOT,
            env=environment,
            check=False,
        ).returncode
        for action in actions
    ]
    return int(any(results))


if __name__ == "__main__":
    raise SystemExit(main())
