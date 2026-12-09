"""! @brief Backend-independent DNS resolver configuration contract."""

from abc import ABC, abstractmethod
from dataclasses import dataclass
from ipaddress import IPv4Address, IPv6Address

from .config import validate_dns_servers


@dataclass(frozen=True, slots=True)
class DnsResolverConfig:
    """! @brief Explicit upstream DNS servers for a managed resolver."""

    servers: tuple[IPv4Address | IPv6Address, ...]

    def __post_init__(self) -> None:
        """! @brief Validate the configured upstream DNS server addresses.

        @param self DnsResolverConfig instance.
        """
        validate_dns_servers(self.servers)


class DnsResolverIf(ABC):
    """! @brief Configure and verify a resolver without selecting a routing policy."""

    @abstractmethod
    def configure(self, config: DnsResolverConfig) -> None:
        """! @brief Apply the requested upstream configuration.

        @param config Requested upstream DNS configuration.
        @param self DnsResolverIf instance.
        """

    @abstractmethod
    def verify(self, config: DnsResolverConfig) -> None:
        """! @brief Raise if effective upstream configuration differs.

        @param config Expected upstream DNS configuration.
        @param self DnsResolverIf instance.
        """

    @abstractmethod
    def clear(self) -> None:
        """! @brief Remove only configuration owned by this resolver backend.

        @param self DnsResolverIf instance.
        """
