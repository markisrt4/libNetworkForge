"""Check the public API specification against application behavior."""

from pathlib import Path

import pytest

from backend.internet_service import ACTIONS, InternetService
from backend.status import Protection

ROOT = Path(__file__).resolve().parents[1]


def test_contract_matches_service_operations() -> None:
    """Every supported operation has a documented path."""
    document = (ROOT / "contracts/openapi.yaml").read_text()
    for action in ACTIONS:
        assert f"  /api/v1/internet/{action}:" in document
    for state in Protection:
        assert state.value in document


@pytest.mark.parametrize(
    ("action", "args"),
    [
        ("scan", {}),
        ("connect", {"id": "sample", "password": "test"}),
        ("connect", {"saved": "sample"}),
        ("connect", {"name": "sample", "mode": "open", "password": ""}),
        ("disconnect", {}),
        ("forget", {"saved": "sample"}),
        ("cancel", {}),
    ],
)
def test_documented_mutation_shapes(action: str, args: dict[str, str]) -> None:
    """Documented operation shapes reach the injected radio."""
    service = InternetService(lambda _: {"phase": action})
    assert service.execute(action, args).kind == "accepted"
