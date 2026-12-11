"""Regression tests for the R2 source transformation contract."""

import importlib.util
from pathlib import Path

import pytest

SCRIPT = Path(__file__).with_name("apply-kernel-safety.py")
SPEC = importlib.util.spec_from_file_location("kernel_safety", SCRIPT)
assert SPEC is not None
assert SPEC.loader is not None
MODULE = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(MODULE)


def test_replace_once() -> None:
    """Replace a unique source anchor without changing surrounding text."""
    assert MODULE.replace_once("before old after", "old", "new") == ("before new after")


@pytest.mark.parametrize("source", ["missing", "old old"])
def test_reject_ambiguous_anchor(source: str) -> None:
    """Reject missing or duplicated source anchors."""
    with pytest.raises(ValueError, match="exactly one"):
        MODULE.replace_once(source, "old", "new")


def test_pmu_status_contract() -> None:
    """Ensure the recipe includes each error-aware status conversion."""
    source = SCRIPT.read_text()
    for helper in ("idle", "on", "mem_on", "chain_on"):
        assert (
            f"rockchip_pmu_domain_is_{helper}(struct rockchip_pm_domain *pd, bool *state)" in source
        )
    assert "rockchip_pmu_read_ack(struct rockchip_pmu *pmu, unsigned int *val)" in source
    assert "read_poll_timeout_atomic" in source
    assert "error = pm_genpd_init" in source
