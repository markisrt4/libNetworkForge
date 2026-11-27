"""Exercise the publishing safeguards without contacting a remote."""

import importlib.util
import subprocess
import sys
from pathlib import Path

import pytest

CI = Path(__file__).resolve().parents[1] / "ci"


@pytest.fixture
def helper(monkeypatch):
    monkeypatch.syspath_prepend(str(CI))
    spec = importlib.util.spec_from_file_location(
        "networkforge_change_tracking", CI / "dev_check_changes.py"
    )
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def git(root, *args):
    return subprocess.check_output(["git", *args], cwd=root, text=True).strip()


@pytest.fixture
def checkout(tmp_path):
    git(tmp_path, "init", "-b", "main")
    git(tmp_path, "config", "user.name", "CI Test")
    git(tmp_path, "config", "user.email", "ci@example.invalid")
    (tmp_path / "sample.py").write_text("value = 1\n")
    git(tmp_path, "add", ".")
    git(tmp_path, "commit", "-m", "Initial")
    return tmp_path


def test_snapshot_detects_edit(helper, checkout):
    before = helper.snapshot(checkout)
    (checkout / "sample.py").write_text("value = 2\n")
    assert helper.snapshot(checkout)["sample.py"] != before["sample.py"]


def test_publish_rejects_unrelated_file(helper, checkout):
    report = {
        "branch": "main",
        "revision": git(checkout, "rev-parse", "HEAD"),
        "files": ["sample.py"],
    }
    (checkout / "sample.py").write_text("value = 2\n")
    (checkout / "unrelated.txt").write_text("keep me")
    with pytest.raises(RuntimeError, match="Other work"):
        helper.publish(checkout, report, helper.snapshot(checkout), "Fix")
    assert git(checkout, "rev-parse", "HEAD") == report["revision"]


def test_publish_rejects_changed_revision(helper, checkout):
    report = {"branch": "main", "revision": "invalid", "files": []}
    with pytest.raises(RuntimeError, match="HEAD changed"):
        helper.publish(checkout, report, helper.snapshot(checkout), "Fix")


def test_gate_failure_is_propagated(helper, checkout, monkeypatch):
    def failed(command, root, *, capture=False):
        assert command == [sys.executable, "ci/quality_gate.py"]
        return subprocess.CompletedProcess(command, 1)

    monkeypatch.setattr(helper, "run", failed)
    assert helper.main([], root=checkout) == 1
