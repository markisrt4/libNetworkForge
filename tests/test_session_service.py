"""Test session lifecycle without HTTP."""

from backend.session_service import SessionService


class Verifier:
    """Synthetic credential verifier."""

    def verify(self, password: str) -> bool:
        return password == "sample"


def test_session_rotation_and_expiration() -> None:
    """Rotation invalidates the old token; expiration denies the new token."""
    now = [100.0]
    service = SessionService(Verifier(), lambda: now[0])
    first = service.login("sample")
    assert first.kind == "accepted"
    assert service.authenticated(first.token)
    second = service.login("sample", first.token)
    assert not service.authenticated(first.token)
    assert service.authenticated(second.token)
    now[0] += 900
    assert not service.authenticated(second.token)


def test_login_limit_counts_invalid_attempts() -> None:
    """Malformed credentials cannot bypass the attempt budget."""
    service = SessionService(Verifier(), lambda: 100.0)
    for _ in range(5):
        assert service.login(None).kind == "invalid"
    assert service.login("sample").kind == "limited"
