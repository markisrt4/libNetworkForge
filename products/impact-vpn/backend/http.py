"""WSGI adapter for the appliance API behind trusted session middleware."""

import json
from collections.abc import Callable, Iterable, Mapping
from http import HTTPStatus
from ipaddress import IPv4Network, ip_address
from typing import Protocol

from .api import ErrorBody, StatusBody, StatusSource, get_status


class StartResponse(Protocol):
    """WSGI response callback."""

    def __call__(self, status: str, headers: list[tuple[str, str]], /) -> object:
        """Start a response."""
        ...


class StatusApplication:
    """Expose one read-only endpoint on the configured direct LAN subnet."""

    def __init__(
        self, source: StatusSource, clock: Callable[[], float], lan: IPv4Network
    ) -> None:
        self.source = source
        self.clock = clock
        self.lan = lan

    def __call__(
        self, environ: Mapping[str, object], start_response: StartResponse
    ) -> Iterable[bytes]:
        """Respond using server-populated transport and identity metadata."""
        headers = [
            ("Content-Type", "application/json"),
            ("Cache-Control", "no-store"),
            ("X-Content-Type-Options", "nosniff"),
        ]
        code, body = self._dispatch(environ)
        if code == HTTPStatus.METHOD_NOT_ALLOWED:
            headers.append(("Allow", "GET"))
        payload = json.dumps(body).encode("utf-8")
        headers.append(("Content-Length", str(len(payload))))
        start_response(f"{code} {HTTPStatus(code).phrase}", headers)
        return [payload]

    def _dispatch(self, environ: Mapping[str, object]) -> tuple[int, StatusBody | ErrorBody]:
        peer = environ.get("REMOTE_ADDR")
        try:
            on_lan = isinstance(peer, str) and ip_address(peer) in self.lan
        except ValueError:
            on_lan = False
        if not on_lan or environ.get("wsgi.url_scheme") != "https":
            return HTTPStatus.FORBIDDEN, {"error": "lan_https_required"}
        user = environ.get("REMOTE_USER")
        if not isinstance(user, str) or not user:
            return HTTPStatus.UNAUTHORIZED, {"error": "authentication_required"}
        if environ.get("PATH_INFO") != "/api/v1/status":
            return HTTPStatus.NOT_FOUND, {"error": "not_found"}
        if environ.get("REQUEST_METHOD") != "GET":
            return HTTPStatus.METHOD_NOT_ALLOWED, {"error": "method_not_allowed"}
        return get_status(self.source, self.clock, authenticated=True, secure_transport=True)
