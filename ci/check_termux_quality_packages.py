"""Validate the NetworkForge quality environment."""

import shutil
import subprocess
import sys


def main() -> int:
    if shutil.which("ruff") is None:
        print("Ruff is required; on Termux run pkg install ruff", file=sys.stderr)
        return 1
    return subprocess.run(
        [sys.executable, "-m", "pip", "check"], check=False
    ).returncode


if __name__ == "__main__":
    raise SystemExit(main())
