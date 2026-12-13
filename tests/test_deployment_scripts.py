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


@pytest.mark.skipif(shutil.which("bash") is None, reason="bash unavailable")
def test_renegade_plan_from_platform(tmp_path, monkeypatch) -> None:
    platform = tmp_path / "forge platform"
    recipe = platform / "deploy" / "drivers" / "realtek" / "rtl8852cu" / "install.sh"
    monkeypatch.setenv("NETWORKFORGE_PLATFORM_ROOT", str(platform))
    command = ["bash", str(ROOT / "deploy/renegade/install.sh"), "--plan"]

    missing = subprocess.run(command, check=False, capture_output=True, text=True)
    assert missing.returncode != 0
    assert "Missing RTL8852CU recipe" in missing.stderr

    recipe.parent.mkdir(parents=True)
    recipe.write_text('test "$1" = --plan\nprintf "Provider recipe selected\\n"\n')
    result = subprocess.run(command, check=True, capture_output=True, text=True)
    assert "Provider recipe selected" in result.stdout
    assert "no hotspot is activated" in result.stdout

    recipe.write_text('test "$1" = "archive with spaces" || exit 1\nexit 19\n')
    result = subprocess.run(
        [*command[:-1], "--drivers-only", "archive with spaces"],
        check=False,
        capture_output=True,
        text=True,
    )
    assert result.returncode == 19
