"""! @brief Transport-independent trusted Explorer policy."""

from dataclasses import dataclass, field
from ipaddress import IPv4Address, IPv4Network


@dataclass(frozen=True)
class Policy:
    """! @brief Operator settings, never derived from browser preferences."""

    host: str = "127.0.0.1"
    port: int = 8080
    password: str | None = field(default=None, repr=False)
    tls: bool = False
    allowed: tuple[str, ...] = ()
    max_addresses: int = 256
    workers: int = 2
    capacity: int = 16
    retention: int = 900
    internet: str | None = None
    hostname: str = "example.com"

    def __post_init__(self) -> None:
        """! @brief Reject unsafe deployment settings before binding.

        @param self Operator policy.
        """
        ip = IPv4Address(self.host)
        if ip.is_unspecified or ip.is_multicast or not 1 <= self.port <= 65535:
            raise ValueError("Use one specific IPv4 interface and port 1–65535.")
        if not ip.is_loopback and not (self.tls and self.password):
            raise ValueError("Remote access requires TLS and authentication.")
        if self.password is not None and (
            len(self.password) < 24 or not self.password.isascii() or not self.tls
        ):
            raise ValueError("Use HTTPS and a random ASCII password of at least 24 characters.")
        if not (
            1 <= self.workers <= 8
            and self.workers <= self.capacity <= 64
            and 1 <= self.retention <= 3600
            and 1 <= self.max_addresses <= 256
        ):
            raise ValueError("Invalid worker, capacity, retention or subnet limit.")
        if self.internet:
            IPv4Address(self.internet)
        for cidr in self.allowed:
            net = IPv4Network(cidr)
            if (
                str(net) != cidr
                or net.num_addresses > self.max_addresses
                or not any(
                    net.subnet_of(IPv4Network(pool))
                    for pool in ("10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16")
                )
            ):
                raise ValueError("Allow only canonical private networks within the address limit.")

    @property
    def origin(self) -> str:
        """! @brief Exact browser origin including nonstandard ports.

        @param self Operator policy.
        @return Canonical origin.
        """
        suffix = "" if self.port == (443 if self.tls else 80) else f":{self.port}"
        return ("https://" if self.tls else "http://") + self.host + suffix

