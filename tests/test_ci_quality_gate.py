"""Check that the legacy launcher uses the repository's shared Forge CI pin."""

import importlib.util
import subprocess
from pathlib import Path

import pytest


@pytest.mark.parametrize("installed_version", ["0.10.4", "0.8.0"])
def test_gate_uses_installer_pin(monkeypatch, installed_version):
    root = Path(__file__).resolve().parents[1]
    path = root / "ci" / "quality_gate.py"
    spec = importlib.util.spec_from_file_location("networkforge_quality_gate", path)
    assert spec is not None and spec.loader is not None
    gate = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(gate)
    installer = ["bash", "scripts/install_forge_ci.sh"]
    commands = []

    def run(command, **kwargs):
        commands.append(command)
        assert kwargs["cwd"] == root
        stdout = "0.10.4\n" if command == [*installer, "--version"] else None
        return subprocess.CompletedProcess(command, 0, stdout=stdout)

    monkeypatch.setattr(gate, "version", lambda _: installed_version)
    monkeypatch.setattr(gate.subprocess, "run", run)

    assert gate.main([]) == 0
    assert commands[0] == [*installer, "--version"]
    assert (installer in commands) == (installed_version != "0.10.4")
    assert commands[-1][-1] == "validate"
