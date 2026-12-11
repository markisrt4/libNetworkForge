"""Credential storage and HTTPS session regression tests."""

import io
import json
import unittest
from ipaddress import IPv4Network
from pathlib import Path
from sys import path
from tempfile import TemporaryDirectory

path.insert(0, str(Path(__file__).resolve().parents[1] / "products" / "impact-vpn"))

from backend.application import create_application  # noqa: E402
from backend.credentials import Credential, initialize  # noqa: E402
from backend.http import StatusApplication  # noqa: E402
from backend.sessions import SessionApplication  # noqa: E402

_PASSWORD = "a local test password"
_ORIGIN = "https://impact.home.arpa"


class OfflineSource:
    def observe(self) -> None:
        return None


class SessionTest(unittest.TestCase):
    def setUp(self) -> None:
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.file = Path(directory.name) / "admin.credential"
        initialize(self.file, _PASSWORD)
        self.now = 100.0
        status = StatusApplication(OfflineSource(), lambda: self.now, IPv4Network("192.168.50.0/24"))
        self.app = SessionApplication(status, Credential.load(self.file), _ORIGIN, lambda: self.now)

    def request(self, **changes: object) -> tuple[str, dict[str, str]]:
        body = json.dumps({"password": _PASSWORD}).encode()
        environ = {
            "REMOTE_ADDR": "192.168.50.5",
            "wsgi.url_scheme": "https",
            "HTTP_ORIGIN": _ORIGIN,
            "PATH_INFO": "/api/v1/session",
            "REQUEST_METHOD": "POST",
            "CONTENT_LENGTH": str(len(body)),
            "CONTENT_TYPE": "application/json",
            "wsgi.input": io.BytesIO(body),
            **changes,
        }
        result: list[tuple[str, dict[str, str]]] = []

        def respond(status: str, headers: list[tuple[str, str]]) -> None:
            result.append((status.split()[0], dict(headers)))

        list(self.app(environ, respond))
        return result[0]

    def test_private_credential_preserved_and_symlink_rejected(self) -> None:
        self.assertEqual(self.file.stat().st_mode & 0o777, 0o600)
        with self.assertRaises(FileExistsError):
            initialize(self.file, "another local test password")
        self.assertTrue(Credential.load(self.file).verify(_PASSWORD))
        symlink = self.file.with_name("link")
        symlink.symlink_to(self.file)
        with self.assertRaises(OSError):
            Credential.load(symlink)

    def test_login_logout_and_expiry(self) -> None:
        status, headers = self.request()
        self.assertEqual(status, "204")
        cookie = headers["Set-Cookie"]
        for attribute in ("Secure", "HttpOnly", "SameSite=Strict", "Path=/"):
            self.assertIn(attribute, cookie)
        authenticated = {
            "HTTP_COOKIE": cookie.split(";", 1)[0],
            "PATH_INFO": "/api/v1/status",
            "REQUEST_METHOD": "GET",
        }
        self.assertEqual(self.request(**authenticated)[0], "200")
        self.assertEqual(
            self.request(
                HTTP_COOKIE=authenticated["HTTP_COOKIE"],
                REQUEST_METHOD="DELETE",
                HTTP_ORIGIN="null",
            )[0],
            "403",
        )
        self.assertEqual(
            self.request(HTTP_COOKIE=authenticated["HTTP_COOKIE"], REQUEST_METHOD="DELETE")[0],
            "204",
        )
        self.assertEqual(self.request(**authenticated)[0], "401")
        _, headers = self.request()
        authenticated["HTTP_COOKIE"] = headers["Set-Cookie"].split(";", 1)[0]
        self.now += 901
        self.assertEqual(self.request(**authenticated)[0], "401")

    def test_access_csrf_and_rate_limit(self) -> None:
        self.assertEqual(self.request(HTTP_ORIGIN="https://wrong.example")[0], "403")
        self.assertEqual(self.request(REMOTE_ADDR="198.51.100.4")[0], "403")
        self.assertEqual(self.request(**{"wsgi.url_scheme": "http"})[0], "403")
        self.assertEqual(
            self.request(PATH_INFO="/api/v1/status", REQUEST_METHOD="GET", REMOTE_USER="admin")[0],
            "401",
        )
        for _ in range(5):
            self.assertEqual(self.request(CONTENT_LENGTH="9999")[0], "400")
        self.assertEqual(self.request()[0], "429")
        self.now += 60
        self.assertEqual(self.request()[0], "204")

    def test_application_factory_requires_enrollment(self) -> None:
        settings = {
            "IMPACT_CREDENTIAL_FILE": str(self.file),
            "IMPACT_ORIGIN": _ORIGIN,
        }
        self.app = create_application(settings)
        self.assertEqual(self.request()[0], "204")
        settings["IMPACT_CREDENTIAL_FILE"] = str(self.file.with_name("missing"))
        with self.assertRaises(FileNotFoundError):
            create_application(settings)
