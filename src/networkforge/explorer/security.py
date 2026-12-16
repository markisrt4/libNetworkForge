"""! @brief Single-origin admission and trusted deployment policy."""

import base64
import secrets
import time
from collections import deque
from dataclasses import dataclass, field
from ipaddress import IPv4Address, IPv4Network

from fastapi import Request
from fastapi.responses import JSONResponse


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


def error(status: int, message: str) -> JSONResponse:
    """! @brief Return a sanitized error without echoing the request.

    @param status HTTP status.
    @param message Safe description.
    @return Error response.
    """
    return JSONResponse({"error": {"status": status, "message": message}}, status_code=status)


class Guard:
    """! @brief Global sliding windows for this single-operator service."""

    def __init__(self, policy: Policy) -> None:
        """! @brief Initialize request accounting.

        @param self Admission guard.
        @param policy Trusted settings.
        """
        self.policy = policy
        self.requests: deque[float] = deque()
        self.starts: deque[float] = deque()

    def reject(self, request: Request) -> JSONResponse | None:
        """! @brief Check origin, authentication, request bounds and anti-forgery header.

        @param self Admission guard.
        @param request Incoming HTTP request.
        @return Rejection or None.
        """
        h = request.headers
        p = self.policy
        now = time.monotonic()
        for window, limit in [(self.requests, 240), (self.starts, 12)]:
            if window is self.starts and request.method != "POST":
                continue
            while window and now - window[0] >= 60:
                window.popleft()
            if len(window) >= limit:
                return error(429, "Too many requests. Try again in a minute.")
            window.append(now)
        if (
            h.getlist("host") != [p.origin.split("//")[1]]
            or request.url.scheme != p.origin.split(":")[0]
        ):
            return error(400, "Invalid host or transport.")
        if h.get("origin", p.origin) != p.origin or h.get("sec-fetch-site", "none") not in (
            "same-origin",
            "none",
        ):
            return error(403, "Use the configured origin.")
        if p.password:
            expected = b"Basic " + base64.b64encode(("explorer:" + p.password).encode())
            if not secrets.compare_digest(h.get("authorization", "").encode(), expected):
                response = error(401, "Authentication required.")
                response.headers["WWW-Authenticate"] = 'Basic realm="Explorer"'
                return response
        if request.method not in ("GET", "HEAD") and h.get("x-networkforge") != "1":
            return error(403, "Missing request protection header.")
        if request.url.query:
            return error(400, "Unexpected query parameters.")
        size = h.get("content-length", "0")
        if "transfer-encoding" in h or not size.isdecimal() or len(size) > 5 or int(size) > 4096:
            return error(413, "Use a fixed body of at most 4096 bytes.")
        if (
            request.method == "POST"
            and h.get("content-type", "").split(";")[0] != "application/json"
        ):
            return error(415, "Use application/json.")
        return None
