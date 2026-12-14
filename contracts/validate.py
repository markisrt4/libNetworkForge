"""Validate the OpenAPI document and representative application responses."""

from pathlib import Path

import yaml
from jsonschema import Draft202012Validator
from openapi_spec_validator import validate

from backend.api import get_status
from backend.broker import Controller
from backend.internet_service import InternetService
from networkforge.upstream_wifi import UpstreamAdapter
from simulation.device import Simulation


def main() -> None:
    """Validate document structure and response schemas with real services."""
    spec = yaml.safe_load(Path(__file__).with_name("openapi.yaml").read_text())
    validate(spec)
    device = Simulation()
    service = InternetService(device.transport, device)

    def check(path: str, method: str, code: str, body: object) -> None:
        schema = spec["paths"][path][method]["responses"][code]["content"]["application/json"][
            "schema"
        ]
        Draft202012Validator({"components": spec["components"], **schema}).validate(body)

    check("/api/v1/internet/status", "get", "200", service.execute("status", {}).body)
    live = Controller(
        UpstreamAdapter("sta", "02:00:00:00:00:01", "ap", "02:00:00:00:00:02"), "local", "cable", ""
    )
    live_service = InternetService(lambda data: live.request(data["action"], {}))
    real = live_service.execute("status", {}).body
    assert not real.get("simulation")
    check("/api/v1/internet/status", "get", "200", real)
    for value in ("wired", "wireless", "removed", "recover", "dns", "offline"):
        device.request("scenario", {"value": value})
        simulated = service.execute("status", {}).body
        assert simulated["simulation"] is True
        check("/api/v1/internet/status", "get", "200", simulated)
    status, body = get_status(device, service.clock, authenticated=True, secure_transport=True)
    check("/api/v1/status", "get", str(status), body)
    result = service.execute("scan", {})
    assert result.kind == "accepted"
    check("/api/v1/internet/scan", "post", "202", result.body)
    print("OpenAPI structure and representative application responses validated")


if __name__ == "__main__":
    main()
