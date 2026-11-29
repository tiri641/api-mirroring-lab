"""Validate the only permitted Service A runtime connection exception."""

from __future__ import annotations

import argparse
import ipaddress
import json
import sys
from pathlib import Path
from urllib.parse import urlsplit


def normalize_origin(value: str) -> str:
    """Return a canonical HTTPS origin; reject URL components beyond origin."""
    if not isinstance(value, str) or not value or value != value.strip():
        raise ValueError("endpoint must be a non-empty, whitespace-free URL")
    if any(ord(char) < 0x20 or char == "\\" for char in value):
        raise ValueError("endpoint contains a control character or backslash")

    try:
        parsed = urlsplit(value)
        hostname_value = parsed.hostname
    except ValueError as error:
        raise ValueError("endpoint has an invalid URL or hostname") from error
    if parsed.scheme.lower() != "https" or not hostname_value:
        raise ValueError("endpoint must use HTTPS and include a hostname")
    if parsed.username is not None or parsed.password is not None:
        raise ValueError("userinfo is forbidden")
    if parsed.path or parsed.query or parsed.fragment or "?" in value or "#" in value:
        raise ValueError("endpoint must be an origin without path, query, or fragment")
    if "*" in parsed.netloc or "%" in parsed.netloc:
        raise ValueError("wildcards and encoded hostnames are forbidden")

    try:
        port = parsed.port
        hostname = hostname_value.encode("idna").decode("ascii").lower()
    except (UnicodeError, ValueError) as error:
        raise ValueError("endpoint has an invalid hostname or port") from error

    try:
        ipaddress.ip_address(hostname)
    except ValueError:
        pass
    else:
        raise ValueError("IP literal endpoints are forbidden; use an approved DNS origin")
    if hostname.endswith("."):
        hostname = hostname[:-1]
    if not hostname or ".." in hostname:
        raise ValueError("endpoint has an invalid hostname")
    authority = hostname if port in (None, 443) else f"{hostname}:{port}"
    return f"https://{authority}"


def validate_endpoint(value: str, allowed_origins: list[str]) -> None:
    """Require an exact normalized origin from the reviewed manifest."""
    if not isinstance(allowed_origins, list) or not allowed_origins:
        raise ValueError("manifest must contain a non-empty origin allowlist")
    normalized_allowlist: set[str] = set()
    for origin in allowed_origins:
        normalized = normalize_origin(origin)
        if normalized != origin:
            raise ValueError("manifest origins must already be canonical")
        normalized_allowlist.add(normalized)

    candidate = normalize_origin(value)
    if candidate not in normalized_allowlist:
        raise ValueError("endpoint origin is not in the reviewed allowlist")


def validate_manifest_endpoint(trusted_manifest_path: Path, value: str) -> None:
    manifest = json.loads(trusted_manifest_path.read_text(encoding="utf-8"))
    if not isinstance(manifest, dict):
        raise ValueError("manifest must be a JSON object")
    if manifest.get("allowedRuntimeConfigPaths") != ["SERVICE_B_BASE_URL"]:
        raise ValueError("manifest runtime exception must be SERVICE_B_BASE_URL only")
    validate_endpoint(value, manifest.get("allowedServiceBOrigins"))


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--trusted-manifest", type=Path, required=True, help="Manifest extracted from the approved base commit")
    parser.add_argument("--value", required=True)
    args = parser.parse_args()
    try:
        validate_manifest_endpoint(args.trusted_manifest, args.value)
    except (OSError, json.JSONDecodeError, ValueError) as error:
        print(f"Service A endpoint rejected: {error}", file=sys.stderr)
        return 1
    print("Service A endpoint matches the reviewed origin allowlist.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
