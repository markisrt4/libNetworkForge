"""Only for the private Gunicorn socket owned by the HTTPS reverse proxy."""

from collections.abc import Iterable

from .application import create_application
from .http import StartResponse

app = create_application()


def application(env: dict[str, object], start: StartResponse) -> Iterable[bytes]:
    # Nginx discards all incoming headers except a fixed allowlist and sets peer.
    env["REMOTE_ADDR"] = env.pop("HTTP_X_IMPACT_PEER", "")
    env["wsgi.url_scheme"] = "https"
    return app(env, start)
