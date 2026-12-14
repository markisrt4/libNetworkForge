"""Bounded HTTPS sessions for local appliance administration."""

import json
import secrets
from collections.abc import Callable, Iterable, Mapping
from http.cookies import CookieError, SimpleCookie
from threading import Lock
from typing import Protocol, cast
from urllib.parse import urlsplit

from .credentials import Credential
from .http import StartResponse, StatusApplication, is_secure_lan_request
from .internet import PREFIX, Internet

_COOKIE = "__Host-impact_session"
_LOGIN = "/api/v1/session"
_TTL = 900
_WINDOW = 60
_MAX_ATTEMPTS = 5
_MAX_SESSIONS = 32


class RequestBody(Protocol):
    """Readable WSGI request body."""

    def read(self, size: int, /) -> bytes:
        """Read at most size bytes."""
        ...


class SessionApplication:
    """Authenticate the status endpoint and expose login and logout."""

    def __init__(
        self,
        status: StatusApplication,
        credential: Credential,
        origin: str,
        clock: Callable[[], float],
        internet: Internet | None = None,
    ) -> None:
        parsed = urlsplit(origin)
        if (
            parsed.scheme != "https"
            or not parsed.hostname
            or parsed.username is not None
            or origin != f"https://{parsed.netloc}"
        ):
            raise ValueError("Configure the exact HTTPS management origin")
        self.internet = internet
        self.status = status
        self.credential = credential
        self.origin = origin
        self.clock = clock
        self.sessions: dict[str, float] = {}
        self.attempts: list[float] = []
        self.lock = Lock()

    def __call__(
        self, environ: Mapping[str, object], start_response: StartResponse
    ) -> Iterable[bytes]:
        if not is_secure_lan_request(environ, self.status.lan):
            return self._respond(start_response, "403 Forbidden")
        token = self._cookie(environ.get("HTTP_COOKIE"))
        now = self.clock()
        if environ.get("PATH_INFO") == _LOGIN:
            return self._session_request(environ, start_response, token, now)
        with self.lock:
            authenticated = self.sessions.get(token, 0) > now
        if self.internet and str(environ.get("PATH_INFO", "")).startswith(PREFIX):
            if not authenticated:
                return self._respond(start_response, "401 Unauthorized")
            return self.internet.respond(environ, self.origin, start_response)
        identity = "admin" if authenticated else ""
        return self.status({**environ, "REMOTE_USER": identity}, start_response)

    def _session_request(
        self,
        environ: Mapping[str, object],
        respond: StartResponse,
        token: str,
        now: float,
    ) -> Iterable[bytes]:
        method = environ.get("REQUEST_METHOD")
        if method not in ("POST", "DELETE"):
            return self._respond(respond, "405 Method Not Allowed", allow="POST, DELETE")
        if environ.get("HTTP_ORIGIN") != self.origin:
            return self._respond(respond, "403 Forbidden")
        if method == "DELETE":
            with self.lock:
                self.sessions.pop(token, None)
            return self._respond(respond, "204 No Content", token="", max_age=0)
        with self.lock:
            self.attempts = [attempt for attempt in self.attempts if now - attempt < _WINDOW]
            if len(self.attempts) >= _MAX_ATTEMPTS:
                return self._respond(respond, "429 Too Many Requests")
            self.attempts.append(now)
        password = self._password(environ)
        if password is None:
            return self._respond(respond, "400 Bad Request")
        if not self.credential.verify(password):
            return self._respond(respond, "401 Unauthorized")
        new_token = secrets.token_urlsafe(32)
        with self.lock:
            self.sessions = {
                key: deadline
                for key, deadline in self.sessions.items()
                if deadline > now and key != token
            }
            if len(self.sessions) >= _MAX_SESSIONS:
                del self.sessions[min(self.sessions, key=self.sessions.__getitem__)]
            self.sessions[new_token] = now + _TTL
        return self._respond(respond, "204 No Content", token=new_token, max_age=_TTL)

    @staticmethod
    def _password(environ: Mapping[str, object]) -> str | None:
        length = environ.get("CONTENT_LENGTH")
        if (
            environ.get("CONTENT_TYPE") != "application/json"
            or not isinstance(length, str)
            or not length.isascii()
            or not length.isdecimal()
            or len(length) > 4
            or not 0 < int(length) <= 2048
        ):
            return None
        try:
            value = json.loads(cast(RequestBody, environ["wsgi.input"]).read(int(length)))
        except (UnicodeError, ValueError, KeyError, RecursionError):
            return None
        if not isinstance(value, dict) or set(value) != {"password"}:
            return None
        password = value.get("password")
        return (
            password
            if isinstance(password, str) and password.encode("utf-8", "ignore").decode() == password
            else None
        )

    @staticmethod
    def _cookie(header: object) -> str:
        if not isinstance(header, str) or len(header) > 4096:
            return ""
        try:
            value = SimpleCookie(header).get(_COOKIE)
        except CookieError:
            return ""
        return value.value if value else ""

    @staticmethod
    def _respond(
        start: StartResponse,
        status: str,
        *,
        token: str | None = None,
        max_age: int = 0,
        allow: str | None = None,
    ) -> Iterable[bytes]:
        headers = [("Cache-Control", "no-store"), ("Content-Length", "0")]
        if token is not None:
            cookie = f"{_COOKIE}={token}; Path=/; Secure; HttpOnly; SameSite=Strict"
            headers.append(("Set-Cookie", f"{cookie}; Max-Age={max_age}"))
        if allow is not None:
            headers.append(("Allow", allow))
        start(status, headers)
        return [b""]
