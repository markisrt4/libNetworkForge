"""Hardware-free checks for deployment shell entry points."""

import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]


@pytest.mark.skipif(shutil.which("bash") is None, reason="bash unavailable")
def test_deployment_shell_syntax() -> None:
    for script in sorted((ROOT / "deploy").rglob("*.sh")):
        subprocess.run(["bash", "-n", str(script)], check=True)


@pytest.mark.skipif(shutil.which("bash") is None, reason="bash unavailable")
def test_renegade_plan() -> None:
    result = subprocess.run(
        ["bash", str(ROOT / "deploy/renegade/install.sh"), "--plan"],
        check=True,
        capture_output=True,
        text=True,
    )
    assert "No live module reload or reboot" in result.stdout
