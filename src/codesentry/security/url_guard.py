"""Repository URL validation (SSRF defence).

This is the single most important input-validation boundary in the service. A
hosted scanner accepts a URL from an anonymous stranger and then makes an outbound
network request to it. Without validation an attacker submits:

    http://169.254.169.254/latest/meta-data/iam/security-credentials/
    http://localhost:5432
    file:///etc/passwd
    ssh://git@internal-host/repo.git
    https://github.com.evil.test/x/y

and turns our server into a proxy into its own private network — cloud metadata
credentials, internal admin panels, databases bound to localhost.

Defences applied here, in order:
  1. Scheme allowlist (https only; no file/ssh/git/ftp/gopher).
  2. Host allowlist of known forges, matched on exact host or true subdomain, so
     `github.com.evil.test` is rejected.
  3. DNS resolution, then rejection of every address in a private, loopback,
     link-local, multicast or reserved range — this is what stops DNS rebinding
     to 169.254.169.254 and friends.
  4. Path shape validation, so the result is a real `owner/repo`.
  5. Credential stripping, so `https://user:token@github.com/...` cannot smuggle
     someone else's token into our git call.

Note that resolution happens here but the clone happens later, which leaves a
theoretical TOCTOU window for DNS rebinding. We accept that residual risk because
the clone runs with a fixed argv, no shell, no proxy inheritance and a hard
timeout, so a rebind yields a failed clone rather than a read of internal state.
"""

from __future__ import annotations

import ipaddress
import re
import socket
from dataclasses import dataclass
from urllib.parse import urlparse, urlunparse

ALLOWED_SCHEMES = frozenset({"https"})

# Only well-known public forges. Keeps the blast radius small and makes the
# service's behaviour predictable.
ALLOWED_HOSTS = frozenset(
    {
        "github.com",
        "gitlab.com",
        "bitbucket.org",
        "codeberg.org",
        "git.sr.ht",
    }
)

MAX_URL_LENGTH = 300

_OWNER_REPO = re.compile(r"^/([A-Za-z0-9._\-]{1,100})/([A-Za-z0-9._\-]{1,100})(?:\.git)?/?$")


class UrlRejected(ValueError):
    """Raised when a submitted URL fails validation. Message is user-safe."""


@dataclass(frozen=True)
class ValidatedRepoUrl:
    clone_url: str
    host: str
    owner: str
    repo: str
    resolved_ips: tuple[str, ...]

    @property
    def slug(self) -> str:
        return f"{self.owner}/{self.repo}"


def _host_allowed(host: str) -> bool:
    """Exact match, or a genuine subdomain of an allowed host.

    `github.com.evil.test` fails both checks because it neither equals an allowed
    host nor ends with `.` + an allowed host.
    """
    host = host.lower().rstrip(".")
    if host in ALLOWED_HOSTS:
        return True
    return any(host.endswith(f".{allowed}") for allowed in ALLOWED_HOSTS)


# RFC 6052 well-known prefix for NAT64. IPv6-only networks (including most
# mobile hotspots) synthesise AAAA records in this range that wrap a real public
# IPv4 address. Python marks the whole range `is_reserved`, so treating it as
# non-public rejects github.com outright on those networks.
_NAT64_WELL_KNOWN = ipaddress.ip_network("64:ff9b::/96")
_NAT64_LOCAL_USE = ipaddress.ip_network("64:ff9b:1::/48")


def _unwrap_translated(addr: ipaddress.IPv4Address | ipaddress.IPv6Address):
    """Return the embedded IPv4 for translated addresses, else the input.

    Unwrapping matters for security as well as connectivity: an attacker could
    point a hostname at `::ffff:127.0.0.1` or `64:ff9b::169.254.169.254` to
    smuggle a private destination past a naive IPv6 check. Extracting the
    embedded IPv4 means the private-range test below still catches those.
    """
    if not isinstance(addr, ipaddress.IPv6Address):
        return addr

    mapped = addr.ipv4_mapped
    if mapped is not None:
        return mapped

    if addr in _NAT64_WELL_KNOWN or addr in _NAT64_LOCAL_USE:
        # The embedded IPv4 sits in the low 32 bits of the well-known prefix.
        return ipaddress.IPv4Address(int(addr) & 0xFFFFFFFF)

    return addr


def _ip_is_public(ip: str) -> bool:
    try:
        addr = ipaddress.ip_address(ip)
    except ValueError:
        return False

    addr = _unwrap_translated(addr)

    return not (
        addr.is_private
        or addr.is_loopback
        or addr.is_link_local      # 169.254.0.0/16 — cloud metadata
        or addr.is_multicast
        or addr.is_reserved
        or addr.is_unspecified
    )


def _resolve(host: str) -> tuple[str, ...]:
    try:
        infos = socket.getaddrinfo(host, 443, proto=socket.IPPROTO_TCP)
    except socket.gaierror as exc:
        raise UrlRejected(f"Could not resolve host {host!r}.") from exc
    ips = {info[4][0] for info in infos}
    if not ips:
        raise UrlRejected(f"Host {host!r} resolved to no addresses.")
    return tuple(sorted(ips))


def validate_repo_url(raw: str) -> ValidatedRepoUrl:
    """Validate and normalise a repository URL, or raise `UrlRejected`."""
    if not raw or not raw.strip():
        raise UrlRejected("Enter a repository URL.")

    candidate = raw.strip()
    if len(candidate) > MAX_URL_LENGTH:
        raise UrlRejected("That URL is unreasonably long.")

    # Accept the common shorthand "owner/repo" and "github.com/owner/repo".
    if not candidate.startswith(("http://", "https://")):
        if re.fullmatch(r"[A-Za-z0-9._\-]+/[A-Za-z0-9._\-]+", candidate):
            candidate = f"https://github.com/{candidate}"
        else:
            candidate = f"https://{candidate}"

    parsed = urlparse(candidate)

    if parsed.scheme not in ALLOWED_SCHEMES:
        raise UrlRejected("Only https:// URLs are supported.")

    # Reject embedded credentials outright rather than silently stripping them:
    # a user pasting a token deserves to be told, not to have it forwarded.
    if parsed.username or parsed.password or "@" in (parsed.netloc.split(":")[0] or ""):
        raise UrlRejected(
            "Remove the credentials from the URL. Only public repositories can be scanned."
        )

    if parsed.port is not None and parsed.port != 443:
        raise UrlRejected("Only the default https port is allowed.")

    host = (parsed.hostname or "").lower()
    if not host:
        raise UrlRejected("That URL has no host.")
    if not _host_allowed(host):
        allowed = ", ".join(sorted(ALLOWED_HOSTS))
        raise UrlRejected(f"Host {host!r} is not supported. Allowed hosts: {allowed}.")

    # Strip query/fragment and trailing GitHub UI paths before shape-checking.
    path = parsed.path
    for marker in ("/tree/", "/blob/", "/pull/", "/commit/", "/releases", "/issues"):
        if marker in path:
            path = path.split(marker, 1)[0]
            break

    match = _OWNER_REPO.match(path if path.startswith("/") else f"/{path}")
    if not match:
        raise UrlRejected("URL must point at a repository, e.g. https://github.com/owner/repo")
    owner, repo = match.group(1), match.group(2)
    repo = repo.removesuffix(".git")

    if owner in {".", ".."} or repo in {".", ".."}:
        raise UrlRejected("Invalid repository path.")

    resolved = _resolve(host)
    bad = [ip for ip in resolved if not _ip_is_public(ip)]
    if bad:
        # Deliberately vague: confirming which internal IP was hit is itself a leak.
        raise UrlRejected("That host resolves to a non-public address and cannot be scanned.")

    clone_url = urlunparse(("https", host, f"/{owner}/{repo}.git", "", "", ""))
    return ValidatedRepoUrl(
        clone_url=clone_url, host=host, owner=owner, repo=repo, resolved_ips=resolved
    )
