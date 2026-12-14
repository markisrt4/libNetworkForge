"""Compose the NetworkForge administration application."""

import os
from collections.abc import Mapping
from functools import partial
from ipaddress import IPv4Network
from pathlib import Path
from time import monotonic

from .api import StatusSource
from .credentials import Credential
from .http import StatusApplication
from .internet import Internet, exchange
from .sessions import SessionApplication


class UnavailableStatus:
    """Default to unknown until a verified runtime adapter is configured."""

    def observe(self) -> None:
        """Report that no usable observation is available."""


def create_application(
    config: Mapping[str, str] | None = None,
    source: StatusSource | None = None,
) -> SessionApplication:
    """Build the administration app from local deployment configuration."""
    if getattr(source, "simulation", False):
        raise ValueError("Synthetic status source refused")
    settings = os.environ if config is None else config
    lan = IPv4Network(
        settings.get("NETWORKFORGE_LAN", settings.get("IMPACT_LAN", "192.168.50.0/24"))
    )
    credential_path = (
        settings.get("NETWORKFORGE_CREDENTIAL_FILE") or settings["IMPACT_CREDENTIAL_FILE"]
    )
    origin = settings.get("NETWORKFORGE_ORIGIN") or settings["IMPACT_ORIGIN"]
    credential = Credential.load(Path(credential_path))
    internet = None
    if settings.get("NETWORKFORGE_MANAGEMENT", settings.get("IMPACT_MANAGEMENT")) == "yes":
        socket_path = settings.get("NETWORKFORGE_RADIO_SOCKET")
        transport = partial(exchange, path=socket_path) if socket_path else None
        internet = Internet(source, transport)
    if source is None and internet:
        source = internet
    status = StatusApplication(UnavailableStatus() if source is None else source, monotonic, lan)
    return SessionApplication(status, credential, origin, monotonic, internet)
