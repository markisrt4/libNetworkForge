from pathlib import Path

import pytest

from networkforge import RouterConfig, RouterConfigError


def test_renegade_config() -> None:
    config = RouterConfig.load(Path("config/renegade.toml"))
    assert config.router.profile == "renegade"
    assert str(config.lan_wifi.address) == "192.168.8.1/24"
    assert config.wan.interface != config.lan_wifi.interface


def test_missing_config(tmp_path: Path) -> None:
    with pytest.raises(RouterConfigError):
        RouterConfig.load(tmp_path / "missing.toml")


def test_missing_tables() -> None:
    with pytest.raises(RouterConfigError):
        RouterConfig.from_mapping({})
