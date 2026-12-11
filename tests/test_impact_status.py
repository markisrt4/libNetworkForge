"""Impact VPN policy and API regression tests."""

import json
import unittest
from dataclasses import replace
from ipaddress import IPv4Network
from pathlib import Path
from sys import path
from typing import cast

path.insert(0, str(Path(__file__).resolve().parents[1] / "products" / "impact-vpn"))

from backend.api import get_status  # noqa: E402
from backend.http import StatusApplication  # noqa: E402
from backend.status import Evidence, Protection, protection_status  # noqa: E402

HEALTHY = Evidence(
    observed_at=100.0,
    internet=True,
    tunnel_verified=True,
    firewall_verified=True,
    traffic_blocked=False,
)


class Source:
    def __init__(self, evidence: Evidence | None) -> None:
        self.evidence = evidence
        self.calls = 0

    def observe(self) -> Evidence | None:
        self.calls += 1
        return self.evidence


class StatusTest(unittest.TestCase):
    def test_states(self) -> None:
        cases = [
            (HEALTHY, Protection.PROTECTED),
            (replace(HEALTHY, internet=False), Protection.OFFLINE),
            (replace(HEALTHY, connecting=True), Protection.CONNECTING),
            (replace(HEALTHY, traffic_blocked=True), Protection.BLOCKED),
            (replace(HEALTHY, bypass_authorized=True), Protection.UNPROTECTED),
            (replace(HEALTHY, tunnel_verified=False), Protection.UNKNOWN),
            (replace(HEALTHY, firewall_verified=False), Protection.UNKNOWN),
            (replace(HEALTHY, traffic_blocked=None), Protection.UNKNOWN),
            (replace(HEALTHY, internet=None, connecting=True), Protection.UNKNOWN),
            (replace(HEALTHY, traffic_blocked=True, firewall_verified=False), Protection.UNKNOWN),
            (replace(HEALTHY, traffic_blocked=True, bypass_authorized=True), Protection.UNKNOWN),
        ]
        for evidence, expected in cases:
            with self.subTest(evidence=evidence):
                self.assertIs(protection_status(evidence, 100.0), expected)

    def test_stale_future_and_malformed(self) -> None:
        self.assertIs(protection_status(HEALTHY, 110.0), Protection.PROTECTED)
        for now in (110.01, 99.0, float("nan"), float("inf"), True):
            with self.subTest(now=now):
                self.assertIs(protection_status(HEALTHY, now), Protection.UNKNOWN)
        malformed = replace(HEALTHY, internet=cast(bool, "true"))
        self.assertIs(protection_status(malformed, 100.0), Protection.UNKNOWN)
        self.assertIs(protection_status(None, 100.0), Protection.UNKNOWN)

    def test_api_checks_access_before_observing(self) -> None:
        source = Source(HEALTHY)
        for secure, authenticated, status in ((False, True, 403), (True, False, 401)):
            code, _ = get_status(
                source, lambda: 100.0, authenticated=authenticated, secure_transport=secure
            )
            self.assertEqual(code, status)
        self.assertEqual(source.calls, 0)

    def test_api_masks_missing_evidence(self) -> None:
        code, body = get_status(
            Source(None), lambda: 100.0, authenticated=True, secure_transport=True
        )
        self.assertEqual((code, body), (200, {"protection": "unknown", "internet": None}))

    def test_api_redacts_adapter_failure(self) -> None:
        class BrokenSource:
            def observe(self) -> Evidence:
                raise RuntimeError("private adapter details")

        code, body = get_status(
            BrokenSource(), lambda: 100.0, authenticated=True, secure_transport=True
        )
        self.assertEqual((code, body), (503, {"error": "status_unavailable"}))


class HttpTest(unittest.TestCase):
    def test_lan_transport_session_and_method(self) -> None:
        source = Source(HEALTHY)
        app = StatusApplication(source, lambda: 100.0, IPv4Network("192.168.50.0/24"))
        base = {
            "REMOTE_ADDR": "192.168.50.2",
            "wsgi.url_scheme": "https",
            "REMOTE_USER": "admin",
            "PATH_INFO": "/api/v1/status",
            "REQUEST_METHOD": "GET",
        }
        response_headers: dict[str, str] = {}
        statuses: list[str] = []

        def start_response(status: str, headers: list[tuple[str, str]]) -> None:
            statuses.append(status)
            response_headers.update(headers)

        cases = [
            ({"REMOTE_ADDR": "198.51.100.2", "HTTP_X_FORWARDED_FOR": "192.168.50.2"}, "403"),
            ({"wsgi.url_scheme": "http", "HTTP_X_FORWARDED_PROTO": "https"}, "403"),
            ({"REMOTE_USER": "", "HTTP_REMOTE_USER": "admin"}, "401"),
            ({"REQUEST_METHOD": "POST"}, "405"),
            ({"PATH_INFO": "/api/v1/devices"}, "404"),
        ]
        for overrides, expected in cases:
            with self.subTest(overrides=overrides):
                environ = {**base, **overrides}
                list(app(environ, start_response))
                self.assertTrue(statuses[-1].startswith(expected))
        self.assertEqual(source.calls, 0)
        body = json.loads(b"".join(app(base, start_response)))
        self.assertTrue(statuses[-1].startswith("200"))
        self.assertEqual(body, {"protection": "protected", "internet": True})
        self.assertEqual(response_headers["Cache-Control"], "no-store")
