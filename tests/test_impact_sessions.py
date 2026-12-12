"""Credential storage and HTTPS session regression tests."""

import io
import json
import os
import unittest
from concurrent.futures import ThreadPoolExecutor
from ipaddress import IPv4Network
from pathlib import Path
from sys import path
from tempfile import TemporaryDirectory
from unittest.mock import patch

path.insert(0, str(Path(__file__).resolve().parents[1] / "products" / "impact-vpn"))

from backend.application import create_application
from backend.credentials import Credential, initialize
from backend.http import StatusApplication
from backend.internet import Internet
from backend.sessions import SessionApplication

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
        status = StatusApplication(
            OfflineSource(), lambda: self.now, IPv4Network("192.168.50.0/24")
        )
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
        with self.assertRaises(FileExistsError):
            initialize(symlink, _PASSWORD)
        self.assertTrue(symlink.is_symlink())

    def test_initialization_without_hard_links(self) -> None:
        target = self.file.with_name("portable.credential")
        with patch.object(os, "link", side_effect=AssertionError("hard link"), create=True):
            initialize(target, _PASSWORD)
        self.assertTrue(Credential.load(target).verify(_PASSWORD))

    def test_concurrent_initialization_preserves_the_winning_credential(self) -> None:
        target = self.file.with_name("concurrent.credential")

        def enroll(password: str) -> str | None:
            try:
                initialize(target, password)
            except FileExistsError:
                return None
            return password

        with ThreadPoolExecutor(max_workers=2) as executor:
            results = list(executor.map(enroll, [_PASSWORD, "different test password"]))
        self.assertEqual(results.count(None), 1)
        winner = next(password for password in results if password is not None)
        self.assertTrue(Credential.load(target).verify(winner))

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

    def test_management_authentication(self) -> None:
        self.app.internet = Internet()
        args = {
            "PATH_INFO": "/api/v1/internet/scan",
            "HTTP_X_IMPACT_REQUEST": "1",
            "REMOTE_USER": "admin",
            "CONTENT_LENGTH": "2",
            "wsgi.input": io.BytesIO(b"{}"),
        }
        with patch("backend.internet.exchange", return_value={"phase": "scan"}) as exchange:
            self.assertEqual(self.request(**args)[0], "401")
            _, headers = self.request()
            args["HTTP_COOKIE"] = headers["Set-Cookie"].split(";")[0]
            for changes in (
                {"HTTP_X_IMPACT_REQUEST": ""},
                {"HTTP_ORIGIN": "null"},
                {"wsgi.url_scheme": "http", "HTTP_X_FORWARDED_PROTO": "https"},
                {"REMOTE_ADDR": "203.0.113.10", "HTTP_X_FORWARDED_FOR": "192.168.50.2"},
            ):
                self.assertEqual(self.request(**{**args, **changes})[0], "403")
            exchange.assert_not_called()
            self.assertEqual(self.request(**args)[0], "202")
            self.now += 901
            self.assertEqual(self.request(**args)[0], "401")
            exchange.assert_called_once_with({"action": "scan"})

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
