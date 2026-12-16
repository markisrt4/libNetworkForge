"""! @brief Schedule protected VPN recovery with bounded retry delays."""

from collections.abc import Callable
from dataclasses import dataclass

from .vpn_health import HandshakeHealth


@dataclass(slots=True)
class VpnSupervisor:
    """! @brief Reconnect through verified recovery callbacks, never bypassing guards."""

    inspect: Callable[[], HandshakeHealth]
    verify_protection: Callable[[], bool]
    recover: Callable[[], None]
    resume: Callable[[], None]
    isolate: Callable[[], None]
    initial_delay: float = 5.0
    maximum_delay: float = 120.0
    handshake_grace: float = 30.0
    failures: int = 0
    next_attempt: float = 0.0
    grace_until: float = 0.0

    def __post_init__(self) -> None:
        """! @brief Validate retry timing configuration.

        @param self Instance performing the operation.
        """
        if not 0 < self.initial_delay <= self.maximum_delay or self.handshake_grace < 0:
            raise ValueError("Invalid VPN retry timing")

    def tick(self, now: float) -> bool:
        """! @brief Inspect protection and attempt recovery when retry is due.

        @param self Instance performing the operation.
        @param now Current Unix timestamp in seconds.
        @return Whether the tunnel is healthy and protected.
        """
        protected = self.verify_protection()
        if not protected:
            self.isolate()
        if protected and self.inspect().healthy:
            self.failures = 0
            self.next_attempt = 0.0
            self.grace_until = 0.0
            return True
        if now < self.next_attempt or (protected and now < self.grace_until):
            return False
        self.failures += 1
        delay = min(self.maximum_delay, self.initial_delay * 2 ** min(self.failures - 1, 30))
        self.next_attempt = now + delay
        self.recover()
        if not self.verify_protection():
            self.isolate()
            return False
        self.resume()
        self.grace_until = now + self.handshake_grace
        return False
