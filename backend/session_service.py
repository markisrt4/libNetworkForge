"""Transport-independent bounded administrator sessions."""

import secrets
from collections.abc import Callable
from dataclasses import dataclass
from threading import Lock
from typing import Literal, Protocol


class CredentialVerifier(Protocol):
    """Verify a local administrator credential."""

    def verify(self, password: str) -> bool: ...


@dataclass(frozen=True, repr=False)
class LoginResult:
    """Login outcome; never include the token in diagnostic repr."""

    kind: Literal["accepted", "invalid", "denied", "limited"]
    token: str = ""


class SessionService:
    """Manage expiring sessions and bounded credential verification."""

    ttl = 900

    def __init__(self, credential: CredentialVerifier, clock: Callable[[], float]) -> None:
        self.credential = credential
        self.clock = clock
        self.sessions: dict[str, float] = {}
        self.attempts: list[float] = []
        self.lock = Lock()

    def authenticated(self, token: str) -> bool:
        """Check whether a nonempty token is still authorized."""
        with self.lock:
            return bool(token) and self.sessions.get(token, 0) > self.clock()

    def logout(self, token: str) -> None:
        """Invalidate a session."""
        with self.lock:
            self.sessions.pop(token, None)

    def login(self, password: str | None, previous: str = "") -> LoginResult:
        """Count all attempts, verify credentials and rotate the token."""
        now = self.clock()
        with self.lock:
            self.attempts = [attempt for attempt in self.attempts if now - attempt < 60]
            if len(self.attempts) >= 5:
                return LoginResult("limited")
            self.attempts.append(now)
        if password is None:
            return LoginResult("invalid")
        if not self.credential.verify(password):
            return LoginResult("denied")
        token = secrets.token_urlsafe(32)
        with self.lock:
            self.sessions = {
                key: deadline
                for key, deadline in self.sessions.items()
                if deadline > now and key != previous
            }
            if len(self.sessions) >= 32:
                del self.sessions[min(self.sessions, key=self.sessions.__getitem__)]
            self.sessions[token] = now + self.ttl
        return LoginResult("accepted", token)
