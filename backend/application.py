"""Compose the Impact VPN administration application."""

import os
from functools import partial
from collections.abc import Mapping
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
    settings = os.environ if config is None else config
    lan = IPv4Network(settings.get("IMPACT_LAN", "192.168.50.0/24"))
    credential = Credential.load(Path(settings["IMPACT_CREDENTIAL_FILE"]))
    internet = (
        Internet(source, partial(exchange, path=settings["NETWORKFORGE_RADIO_SOCKET"]))
        if settings.get("IMPACT_MANAGEMENT") == "yes" and "NETWORKFORGE_RADIO_SOCKET" in settings
        else Internet(source) if settings.get("IMPACT_MANAGEMENT") == "yes" else None
    )
    if source is None and internet:
        source = internet
    status = StatusApplication(UnavailableStatus() if source is None else source, monotonic, lan)
    return SessionApplication(status, credential, settings["IMPACT_ORIGIN"], monotonic, internet)
