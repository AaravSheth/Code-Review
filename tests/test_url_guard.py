"""SSRF guard tests, with emphasis on translated IPv6 addresses.

The NAT64 cases are regression tests for a real failure: on an IPv6-only
network (most mobile hotspots) `github.com` resolves to a synthesised
`64:ff9b::/96` address. Python's `ipaddress` reports that range as
`is_reserved`, so the guard rejected every scan with "That host resolves to a
non-public address". The fix unwraps the embedded IPv4 and judges that instead,
which also closes the inverse hole: an attacker pointing a hostname at
`64:ff9b::169.254.169.254` to reach cloud metadata.
"""

from __future__ import annotations

import pytest

from codesentry.security.url_guard import (
    UrlRejected,
    _ip_is_public,
    validate_repo_url,
)


class TestTranslatedAddresses:
    @pytest.mark.parametrize(
        "ip",
        [
            "64:ff9b::14cf:4952",  # NAT64-wrapped 20.207.73.82 (github.com)
            "64:ff9b::808:808",  # NAT64-wrapped 8.8.8.8
        ],
    )
    def test_nat64_wrapped_public_ipv4_is_allowed(self, ip: str) -> None:
        assert _ip_is_public(ip) is True

    @pytest.mark.parametrize(
        "ip",
        [
            "64:ff9b::7f00:1",  # 127.0.0.1
            "64:ff9b::a9fe:a9fe",  # 169.254.169.254 cloud metadata
            "64:ff9b::a00:5",  # 10.0.0.5
            "64:ff9b::c0a8:1",  # 192.168.0.1
        ],
    )
    def test_nat64_wrapped_private_ipv4_is_blocked(self, ip: str) -> None:
        """Unwrapping must not become a bypass for internal destinations."""
        assert _ip_is_public(ip) is False

    @pytest.mark.parametrize(
        "ip",
        ["::ffff:127.0.0.1", "::ffff:10.0.0.5", "::ffff:169.254.169.254"],
    )
    def test_ipv4_mapped_private_is_blocked(self, ip: str) -> None:
        assert _ip_is_public(ip) is False

    def test_ipv4_mapped_public_is_allowed(self) -> None:
        assert _ip_is_public("::ffff:8.8.8.8") is True


class TestDirectAddresses:
    @pytest.mark.parametrize(
        "ip",
        [
            "127.0.0.1",
            "10.1.2.3",
            "192.168.1.1",
            "172.16.0.1",
            "169.254.169.254",
            "0.0.0.0",
            "::1",
            "fe80::1",
            "fc00::1",
        ],
    )
    def test_internal_addresses_blocked(self, ip: str) -> None:
        assert _ip_is_public(ip) is False

    @pytest.mark.parametrize("ip", ["20.207.73.82", "8.8.8.8", "2606:50c0:8000::153"])
    def test_public_addresses_allowed(self, ip: str) -> None:
        assert _ip_is_public(ip) is True

    def test_garbage_is_not_public(self) -> None:
        assert _ip_is_public("not-an-ip") is False


class TestUrlValidation:
    def test_accepts_shorthand_owner_repo(self) -> None:
        result = validate_repo_url("Ravi-H-Bhatt/Code-Review")
        assert result.owner == "Ravi-H-Bhatt"
        assert result.repo == "Code-Review"
        assert result.clone_url.startswith("https://github.com/")

    def test_strips_ui_path_suffixes(self) -> None:
        result = validate_repo_url("https://github.com/vercel/next.js/tree/canary/packages")
        assert result.slug == "vercel/next.js"

    def test_rejects_lookalike_host(self) -> None:
        with pytest.raises(UrlRejected, match="not supported"):
            validate_repo_url("https://github.com.evil.test/a/b")

    def test_rejects_non_https_scheme(self) -> None:
        with pytest.raises(UrlRejected, match="https"):
            validate_repo_url("http://169.254.169.254/a/b")

    def test_rejects_embedded_credentials(self) -> None:
        with pytest.raises(UrlRejected, match="credentials"):
            validate_repo_url("https://user:ghp_secret@github.com/a/b")

    def test_rejects_non_default_port(self) -> None:
        with pytest.raises(UrlRejected, match="port"):
            validate_repo_url("https://github.com:8443/a/b")
