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
