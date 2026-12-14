"""Authenticated WSGI to private radio socket bridge."""

import json
import socket
from collections.abc import Callable, Mapping
from http import HTTPStatus
from typing import BinaryIO, cast

from .api import StatusSource
from .http import StartResponse
from .internet_service import ACTIONS, InternetService
from .status import Evidence

PREFIX = "/api/v1/internet/"


def exchange(
    data: dict[str, str], path: str = "/run/networkforge-radio/control"
) -> dict[str, object]:
    with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as client:
        client.settimeout(2)
        client.connect(path)
        client.sendall(json.dumps(data, ensure_ascii=False).encode() + b"\n")
        with client.makefile("rb") as stream:
            result = json.loads(stream.readline(262144))
            if not isinstance(result, dict):
                raise TypeError
            if result.get("simulation", False) is not False:
                raise ValueError("Unexpected device source")
            return result


class Internet:
    """One snapshot includes progress, nearby choices and saved networks."""

    def __init__(
        self,
        source: StatusSource | None = None,
        transport: Callable[[dict[str, str]], dict[str, object]] | None = None,
    ) -> None:
        self.service = InternetService(
            transport if transport is not None else lambda data: exchange(data), source
        )

    def observe(self) -> Evidence:
        """Expose the radio observation to the status adapter."""
        return self.service.observe()

    def dispatch(self, env: Mapping[str, object], origin: str) -> tuple[int, dict[str, object]]:
        action = str(env["PATH_INFO"])[len(PREFIX) :]
        if action not in ACTIONS:
            return 404, {"error": "not_found"}
        read = action == "status"
        if env.get("REQUEST_METHOD") != ("GET" if read else "POST"):
            return 405, {"error": "method_not_allowed"}
        if (
            env.get("HTTP_ORIGIN", origin if read else None) != origin
            or env.get("HTTP_X_IMPACT_REQUEST") != "1"
        ):
            return 403, {"error": "forbidden"}
        data = {}
        if not read:
            length = str(env.get("CONTENT_LENGTH", ""))
            if (
                not length.isascii()
                or not length.isdecimal()
                or len(length) > 4
                or not 1 <= int(length) <= 2048
            ):
                return 413, {"error": "invalid_size"}
            try:
                if env.get("CONTENT_TYPE") != "application/json":
                    raise ValueError
                raw = cast(BinaryIO, env["wsgi.input"]).read(int(length))
                data = json.loads(raw.decode())
                if (
                    len(raw) != int(length)
                    or not isinstance(data, dict)
                    or not all(isinstance(v, str) for v in data.values())
                    or "action" in data
                ):
                    raise ValueError
            except (KeyError, ValueError, RecursionError):
                return 400, {"error": "invalid_request"}
        result = self.service.execute(action, data)
        codes = {
            "success": 200,
            "accepted": 202,
            "invalid": 400,
            "busy": 409,
            "limited": 429,
            "unavailable": 503,
        }
        return codes[result.kind], result.body

    def respond(self, env: Mapping[str, object], origin: str, start: StartResponse) -> list[bytes]:
        code, body = self.dispatch(env, origin)
        payload = json.dumps(body).encode()
        start(
            f"{code} {HTTPStatus(code).phrase}",
            [
                ("Content-Type", "application/json"),
                ("Cache-Control", "no-store"),
                ("Content-Length", str(len(payload))),
            ],
        )
        return [payload]
