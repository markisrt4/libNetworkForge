"""Exercise the shared application service with a synthetic radio."""

from backend.internet_service import InternetService
from simulation.device import Simulation


def test_simulated_status_through_shared_service() -> None:
    """Simulation uses the production service with explicit synthetic evidence."""
    device = Simulation()
    service = InternetService(device.transport, device)
    assert service.execute("status", {}).body["protection"] == "offline"
    device.request("scenario", {"value": "wired"})
    assert service.execute("status", {}).body["protection"] == "unprotected"
    device.request("scenario", {"value": "on"})
    assert service.execute("status", {}).body["protection"] == "protected"
    assert service.execute("connect", {}).kind == "invalid"


def test_injected_time_and_faults():
    import pytest

    from networkforge.nm_backend import LifecycleError
    from networkforge.upstream_control import Join

    now = [100.0]
    device = Simulation(lambda: now[0], lambda _: None)

    def scenario(value):
        return device.request("scenario", {"value": value})

    uid = device.stage(Join("synthetic", "open"))
    device.activate(uid)
    assert device.state(uid) == (40, 0)
    now[0] += 4
    scenario("dhcp")
    assert device.state(uid) == (120, 5)
    scenario("timeout")
    with pytest.raises(LifecycleError, match="timeout"):
        device.state(uid)
    scenario("recover")
    device.finish(uid)
    assert scenario("dns")["internet"] is False
    assert scenario("removed")["associated"] is False
    assert scenario("wired")["internet"] is True
    scenario("wireless")
    info = scenario("recover")
    assert info["simulation"] is True and info["active"] == uid and info["internet"]


def test_simulation_refused_by_production_factory():
    import pytest

    from backend.api import get_status
    from backend.application import create_application

    device = Simulation()
    with pytest.raises(ValueError, match="Synthetic"):
        create_application({}, device)
    assert get_status(device, device.clock, authenticated=True, secure_transport=True)[1][
        "simulation"
    ]
