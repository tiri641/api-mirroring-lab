"""Security regressions for the Service A runtime URL exception."""

from __future__ import annotations

import importlib.util
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path


SCRIPT = Path(__file__).with_name("service_a_freeze.py")
SPEC = importlib.util.spec_from_file_location("service_a_freeze", SCRIPT)
assert SPEC and SPEC.loader
FREEZE = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(FREEZE)


class ServiceAEndpointAllowlistTests(unittest.TestCase):
    def setUp(self) -> None:
        self.allowed = ["https://api.example.internal"]

    def test_exact_reviewed_origin_is_allowed(self) -> None:
        FREEZE.validate_endpoint("https://api.example.internal", self.allowed)

    def test_case_and_default_port_normalize_to_same_origin(self) -> None:
        FREEZE.validate_endpoint("HTTPS://API.EXAMPLE.INTERNAL:443", self.allowed)

    def test_unapproved_host_is_rejected(self) -> None:
        with self.assertRaises(ValueError):
            FREEZE.validate_endpoint("https://other.example.internal", self.allowed)

    def test_suffix_spoof_is_rejected(self) -> None:
        with self.assertRaises(ValueError):
            FREEZE.validate_endpoint("https://api.example.internal.attacker.invalid", self.allowed)

    def test_userinfo_is_rejected(self) -> None:
        with self.assertRaises(ValueError):
            FREEZE.validate_endpoint("https://api.example.internal@attacker.invalid", self.allowed)

    def test_non_default_port_is_rejected(self) -> None:
        with self.assertRaises(ValueError):
            FREEZE.validate_endpoint("https://api.example.internal:8443", self.allowed)

    def test_malformed_ipv6_authority_is_rejected_cleanly(self) -> None:
        for value in ("https://[::1", "https://[::1]:443"):
            with self.subTest(value=value), self.assertRaises(ValueError):
                FREEZE.validate_endpoint(value, self.allowed)

    def test_ip_literal_is_not_a_freeze_origin(self) -> None:
        with self.assertRaises(ValueError):
            FREEZE.validate_endpoint("https://127.0.0.1", ["https://127.0.0.1"])

    def test_non_object_manifest_is_rejected_as_validation_error(self) -> None:
        with tempfile.TemporaryDirectory(prefix="service-a-freeze-") as temp_dir:
            manifest = Path(temp_dir) / "manifest.json"
            manifest.write_text("[]", encoding="utf-8")
            with self.assertRaises(ValueError):
                FREEZE.validate_manifest_endpoint(manifest, "https://api.example.internal")

    def test_candidate_allowlist_does_not_authorize_its_own_endpoint(self) -> None:
        candidate_endpoint = "https://unapproved.example.internal"
        with tempfile.TemporaryDirectory(prefix="service-a-freeze-") as temp_dir:
            base = Path(temp_dir) / "base.json"
            candidate = Path(temp_dir) / "candidate.json"
            for path, origins in ((base, self.allowed), (candidate, [candidate_endpoint])):
                path.write_text(json.dumps({
                    "allowedRuntimeConfigPaths": ["SERVICE_B_BASE_URL"],
                    "allowedServiceBOrigins": origins,
                }), encoding="utf-8")
            result = subprocess.run(
                [sys.executable, str(SCRIPT), "--trusted-manifest", str(base), "--value", candidate_endpoint],
                cwd=temp_dir,
                capture_output=True,
                text=True,
            )
            self.assertEqual(result.returncode, 1, result.stderr)
            self.assertIn("endpoint origin is not in the reviewed allowlist", result.stderr)
            result = subprocess.run(
                [sys.executable, str(SCRIPT), "--trusted-manifest", str(base), "--value", self.allowed[0]],
                cwd=temp_dir,
                capture_output=True,
                text=True,
            )
            self.assertEqual(result.returncode, 0, result.stderr)

    def test_path_query_fragment_and_http_are_rejected(self) -> None:
        for value in (
            "https://api.example.internal/v1",
            "https://api.example.internal?next=https://attacker.invalid",
            "https://api.example.internal/#fragment",
            "http://api.example.internal",
        ):
            with self.subTest(value=value), self.assertRaises(ValueError):
                FREEZE.validate_endpoint(value, self.allowed)

    def test_empty_query_delimiter_is_rejected(self) -> None:
        with self.assertRaises(ValueError):
            FREEZE.validate_endpoint("https://api.example.internal?", self.allowed)

    def test_empty_fragment_delimiter_is_rejected(self) -> None:
        with self.assertRaises(ValueError):
            FREEZE.validate_endpoint("https://api.example.internal#", self.allowed)

    def test_empty_or_wildcard_allowlist_is_rejected(self) -> None:
        for allowed in ([], ["https://*.example.internal"]):
            with self.subTest(allowed=allowed), self.assertRaises(ValueError):
                FREEZE.validate_endpoint("https://api.example.internal", allowed)


if __name__ == "__main__":
    unittest.main()
