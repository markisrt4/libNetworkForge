"""Check simulated hardware with the actual shared job and protection logic."""

import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "products" / "impact-vpn"))

from simulation.device import Simulation


def complete(device):
    deadline = time.monotonic() + 5
    while time.monotonic() < deadline:
        result = device.request("status", {})
        if result["phase"] == "idle":
            return result
        time.sleep(0.01)
    raise AssertionError("simulation job did not complete")


def test_simulation(monkeypatch):
    device = Simulation()
    monkeypatch.setattr(device, "activate", lambda uid: None)
    assert device.request("status", {})["protection"] == "offline"
    device.request("scan", {})
    items = {row["name"]: row for row in complete(device)["networks"]}
    assert items["Office Enterprise"]["security"] == "unsupported"

    def connect(name, password=""):
        device.request("connect", {"id": items[name]["id"], "password": password})
        return complete(device)

    first = connect("Garden Studio", "demo-pass")
    uid = first["active"]
    assert first["internet"] and first["protection"] == "unprotected"
    failed = connect("Reading Room", "wrong-password")
    assert failed["error"] == "credentials_needed" and failed["active"] == uid
    assert connect("Hotel Lobby")["portal"]
    assert device.request("scenario", {"value": "authorize"})["internet"]
    assert not connect("No Internet")["internet"]
    assert device.request("scenario", {"value": "wired"})["internet"]
    assert device.request("scenario", {"value": "on"})["protection"] == "protected"
    assert device.request("scenario", {"value": "wireless"})["protection"] == "offline"
    device.request("disconnect", {})
    assert "active" not in complete(device)
    device.request("connect", {"saved": uid})
    assert complete(device)["active"] == uid
    device.request("forget", {"saved": uid})
    assert uid not in complete(device)["saved"]
