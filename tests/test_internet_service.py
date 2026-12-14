"""Exercise internet application operations without HTTP or hardware."""

from backend.internet_service import InternetService


def test_injected_transport_and_validation() -> None:
    """Invalid operations never reach the radio."""
    calls: list[dict[str, str]] = []

    def radio(data: dict[str, str]) -> dict[str, object]:
        calls.append(data)
        return {"phase": "scan"}

    service = InternetService(radio)
    assert service.execute("connect", {"action": "scan"}).kind == "invalid"
    assert not calls
    assert service.execute("scan", {}).kind == "accepted"
    assert calls == [{"action": "scan"}]


def test_status_never_infers_protection_from_connectivity() -> None:
    """Internet access alone is not verified VPN protection."""
    service = InternetService(
        lambda _: {"internet": True, "observed": 10.0}, clock=lambda: 10.0
    )
    assert service.execute("status", {}).body["protection"] == "unknown"


def test_rate_limit_without_http() -> None:
    """Every transport shares the application operation limit."""
    service = InternetService(lambda _: {}, clock=lambda: 10.0)
    for _ in range(120):
        assert service.execute("scan", {}).kind == "accepted"
    assert service.execute("scan", {}).kind == "limited"
