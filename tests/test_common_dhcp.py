"""Tests for DHCP storage and lifecycle without VPN policy."""

from pathlib import Path
from unittest.mock import Mock
from uuid import uuid4

import pytest

from networkforge.dhcp_config import DhcpConfigError
from networkforge.dhcp_runtime import DhcpRuntime
from networkforge.dhcp_store import DhcpFragmentStore


def test_common_fragment_lifecycle(tmp_path: Path) -> None:
    store = DhcpFragmentStore(tmp_path, dedicated_host=True)
    owner = uuid4()
    content = "dhcp-option=option:dns-server,192.168.1.1\n"
    path = store.install(content, owner)
    assert path.name == "networkforge-dhcp.conf"
    store.verify(content, owner)
    with pytest.raises(DhcpConfigError):
        store.remove(content, uuid4())
    store.remove(content, owner)
    assert not path.exists()


def test_common_runtime(tmp_path: Path) -> None:
    store = DhcpFragmentStore(tmp_path, dedicated_host=True)
    active = Mock(side_effect=[False, False, True, False])
    start = Mock()
    stop = Mock()
    runtime = DhcpRuntime[str](store, active, start, stop)
    owner = uuid4()
    content = "dhcp-option=option:dns-server,192.168.1.1\n"
    runtime.prepare(content, owner)
    runtime.activate(content, owner)
    runtime.stop()
    start.assert_called_once_with()
    stop.assert_called_once_with()
