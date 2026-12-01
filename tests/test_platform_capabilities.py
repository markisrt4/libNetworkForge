"""Tests for platform prerequisite reporting."""

from networkforge.platform_capabilities import PlatformCapabilities, inspect_platform


def test_linux_candidate() -> None:
    assert PlatformCapabilities("linux", False, True, ()).router_candidate


def test_android_not_candidate() -> None:
    assert not PlatformCapabilities("linux", True, True, ()).router_candidate
    assert not PlatformCapabilities("android", True, False, ()).router_candidate


def test_missing_prerequisites() -> None:
    assert not PlatformCapabilities("linux", False, True, ("nft",)).router_candidate
    assert not PlatformCapabilities("linux", False, False, ()).router_candidate


def test_missing_executable() -> None:
    name = "networkforge-nonexistent-executable-12345"
    assert inspect_platform((name,)).missing_tools == (name,)
