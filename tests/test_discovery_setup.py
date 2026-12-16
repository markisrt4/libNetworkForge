"""Exercise repository provisioning against an isolated executable directory."""

import os
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]


@pytest.mark.parametrize("termux", [False, True])
def test_provision(tmp_path, termux):
    bash = shutil.which("bash")
    assert bash
    env = {"PATH": str(tmp_path), "LOG": str(tmp_path / "actions")}
    if termux:
        env["TERMUX_VERSION"] = "test"
    for command in ("dirname", "bash", "ln"):
        (tmp_path / command).symlink_to(shutil.which(command))
    # Fake the distribution check and package manager, including post-install state.
    for name, body in {
        "grep": "exit 0",
        "pkg"
        if termux
        else "apt-get": 'echo "$*" >> "$LOG"\nfor cmd in dig nmap ping; do ln -sf "$BASH" "$PATH/$cmd"; done',
    }.items():
        tool = tmp_path / name
        tool.write_text(f"#!{bash}\n{body}\n")
        tool.chmod(0o755)
    (tmp_path / "ip").symlink_to(bash)
    if termux:
        (tmp_path / "ping").symlink_to(bash)

    def run(script, mode):
        return subprocess.run(
            [bash, str(ROOT / script), mode], env=env, capture_output=True, text=True, check=False
        )

    log = Path(env["LOG"])
    check = run("ci/setup_quality_env.sh", "--check-discovery")
    assert check.returncode == 1 and "missing dig" in check.stdout
    assert not log.exists()
    for _ in range(2):
        result = run("scripts/provision_discovery.sh", "--install")
        assert result.returncode == 0, result.stderr
    assert log.read_text().splitlines() == [
        "install -y " + ("" if termux else "iputils-ping ") + "dnsutils nmap"
    ]
    assert run("scripts/provision_discovery.sh", "--check").returncode == 0
    if termux:
        os.unlink(tmp_path / "ping")
        assert run("scripts/provision_discovery.sh", "--install").returncode == 1
