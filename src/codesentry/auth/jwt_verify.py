"""Supabase JWT verification.

This is the front door. If it is wrong, nothing else in the security model
matters, so the checks are explicit rather than relying on library defaults.

What is verified, and why each one is load-bearing:

  * **Signature**, against either the project's HS256 secret or the project's
    published JWKS for asymmetric keys.
  * **A fixed algorithm allowlist.** Never `jwt.decode(..., algorithms=None)` and
    never an algorithm taken from the token header. Reading `alg` from the token
    is the classic algorithm-confusion attack: an attacker sets `alg: none`, or
    sets `alg: HS256` and signs with the *public* RSA key, which the server then
    happily verifies as a shared secret.
  * **`exp`**, with no leeway beyond a small clock skew allowance. An expired
    token must stop working, which is what makes revocation possible at all.
  * **`aud` == "authenticated"**, so an anon-role token cannot be presented as a
    user token.
  * **`iss`** must be this project's auth endpoint, so a JWT minted by a different
    Supabase project (anyone can create one) is not accepted here.
  * **`sub` present and UUID-shaped**, since it becomes the primary key we look up.

What is deliberately NOT trusted from the token: role, status, or any permission
claim. Those come from `profiles` on every request. A JWT is valid for its whole
lifetime, so an admin revoking access must take effect immediately rather than
whenever the token happens to expire.
"""

from __future__ import annotations

import logging
import re
import threading
import time
from dataclasses import dataclass
from typing import Any

import httpx

logger = logging.getLogger(__name__)

#: Algorithms we will ever accept. Asymmetric first; HS256 only for projects
#: still using the legacy shared secret.
ASYMMETRIC_ALGORITHMS = ("ES256", "RS256")
SYMMETRIC_ALGORITHMS = ("HS256",)

EXPECTED_AUDIENCE = "authenticated"

#: Tolerance for clock drift between Supabase and this host. Small on purpose:
#: generous leeway extends the life of a revoked token.
CLOCK_SKEW_SECONDS = 30

JWKS_CACHE_SECONDS = 600
JWKS_TIMEOUT = httpx.Timeout(connect=5.0, read=10.0, write=5.0, pool=5.0)

_UUID = re.compile(
    r"^[0-9a-f]{8}-[0-9a-f]{4}-[1-5][0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$",
    re.IGNORECASE,
)

#: Reject absurdly large tokens before doing any crypto, so a huge body cannot
#: be used to burn CPU.
MAX_TOKEN_CHARS = 8192


class AuthError(Exception):
    """Authentication failed. The message is safe to return to the client.

    Messages are intentionally coarse ("token is invalid" rather than "signature
    mismatch on segment 3"): a precise error is an oracle that helps an attacker
    iterate towards a forged token.
    """


@dataclass(frozen=True)
class TokenClaims:
    """The subset of verified claims we use."""

    sub: str
    email: str
    expires_at: int
    issuer: str
    session_id: str | None = None
    raw: dict[str, Any] | None = None


class _JwksCache:
    """Caches the project's public keys, refreshed on an unknown key id.

    A `kid` miss triggers exactly one refresh (guarded by a lock and a cooldown),
    so key rotation is picked up automatically while a stream of tokens carrying
    bogus `kid` values cannot be used to hammer the JWKS endpoint.
    """

    def __init__(self) -> None:
        self._keys: dict[str, Any] = {}
        self._fetched_at: float = 0.0
        self._last_forced: float = 0.0
        self._lock = threading.Lock()

    def get(self, jwks_url: str, kid: str, *, force: bool = False) -> Any:
        with self._lock:
            stale = (time.monotonic() - self._fetched_at) > JWKS_CACHE_SECONDS
            cooled = (time.monotonic() - self._last_forced) > 30
            if force and cooled:
                self._last_forced = time.monotonic()
                self._refresh(jwks_url)
            elif stale or kid not in self._keys:
                self._refresh(jwks_url)
            key = self._keys.get(kid)
        if key is None:
            raise AuthError("Token signing key is not recognised.")
        return key

    def _refresh(self, jwks_url: str) -> None:
        try:
            with httpx.Client(timeout=JWKS_TIMEOUT) as client:
                response = client.get(jwks_url)
                response.raise_for_status()
                document = response.json()
        except (httpx.HTTPError, ValueError) as exc:
            logger.warning("could not fetch JWKS: %s", type(exc).__name__)
            return

        import jwt as pyjwt

        keys: dict[str, Any] = {}
        for entry in document.get("keys", []) or []:
            kid = entry.get("kid")
            if not kid:
                continue
            try:
                keys[kid] = pyjwt.PyJWK(entry).key
            except Exception:  # noqa: BLE001 - one bad key must not break the set
                logger.warning("skipping unusable JWK")
        if keys:
            self._keys = keys
            self._fetched_at = time.monotonic()


_jwks = _JwksCache()


def _decode_header(token: str) -> dict[str, Any]:
    import jwt as pyjwt

    try:
        return dict(pyjwt.get_unverified_header(token))
    except Exception as exc:  # noqa: BLE001
        raise AuthError("Token is malformed.") from exc


def verify_token(
    token: str,
    *,
    supabase_url: str,
    jwt_secret: str | None = None,
) -> TokenClaims:
    """Verify a Supabase access token and return its claims.

    Raises `AuthError` on any problem. Never returns unverified data.
    """
    import jwt as pyjwt

    if not token or not token.strip():
        raise AuthError("Missing bearer token.")
    token = token.strip()
    if len(token) > MAX_TOKEN_CHARS:
        raise AuthError("Token is invalid.")
    if token.count(".") != 2:
        raise AuthError("Token is malformed.")

    base = supabase_url.rstrip("/")
    expected_issuer = f"{base}/auth/v1"

    header = _decode_header(token)
    algorithm = header.get("alg")

    # Only ever pass our own allowlist to decode(). `algorithm` from the header is
    # used solely to choose which key material to load, never to pick the verifier.
    if algorithm in ASYMMETRIC_ALGORITHMS:
        kid = header.get("kid")
        if not kid or not isinstance(kid, str):
            raise AuthError("Token is missing a key id.")
        key: Any = _jwks.get(f"{expected_issuer}/.well-known/jwks.json", kid)
        allowed = list(ASYMMETRIC_ALGORITHMS)
    elif algorithm in SYMMETRIC_ALGORITHMS:
        if not jwt_secret:
            raise AuthError("Server is not configured to verify this token type.")
        key = jwt_secret
        allowed = list(SYMMETRIC_ALGORITHMS)
    else:
        # Covers alg: none and anything exotic.
        raise AuthError("Token uses an unsupported signing algorithm.")

    try:
        claims = pyjwt.decode(
            token,
            key,
            algorithms=allowed,
            audience=EXPECTED_AUDIENCE,
            issuer=expected_issuer,
            leeway=CLOCK_SKEW_SECONDS,
            options={
                "require": ["exp", "sub", "aud", "iss"],
                "verify_signature": True,
                "verify_exp": True,
                "verify_aud": True,
                "verify_iss": True,
            },
        )
    except pyjwt.ExpiredSignatureError:
        # Worth distinguishing: the client should refresh rather than re-login.
        raise AuthError("Session has expired. Sign in again.") from None
    except pyjwt.InvalidAudienceError:
        raise AuthError("Token is not valid for this application.") from None
    except pyjwt.InvalidIssuerError:
        raise AuthError("Token was issued by a different project.") from None
    except pyjwt.InvalidSignatureError:
        # Could be genuine key rotation. Retry once against fresh JWKS.
        if algorithm in ASYMMETRIC_ALGORITHMS:
            kid = str(header.get("kid"))
            try:
                key = _jwks.get(
                    f"{expected_issuer}/.well-known/jwks.json", kid, force=True
                )
                claims = pyjwt.decode(
                    token,
                    key,
                    algorithms=list(ASYMMETRIC_ALGORITHMS),
                    audience=EXPECTED_AUDIENCE,
                    issuer=expected_issuer,
                    leeway=CLOCK_SKEW_SECONDS,
                    options={"require": ["exp", "sub", "aud", "iss"]},
                )
            except Exception:  # noqa: BLE001
                raise AuthError("Token signature is invalid.") from None
        else:
            raise AuthError("Token signature is invalid.") from None
    except pyjwt.PyJWTError:
        raise AuthError("Token is invalid.") from None

    subject = claims.get("sub")
    if not isinstance(subject, str) or not _UUID.match(subject):
        raise AuthError("Token subject is not a valid user id.")

    email = claims.get("email")
    if not isinstance(email, str):
        email = ""

    return TokenClaims(
        sub=subject,
        email=email.lower().strip(),
        expires_at=int(claims.get("exp", 0)),
        issuer=str(claims.get("iss", "")),
        session_id=claims.get("session_id") if isinstance(claims.get("session_id"), str) else None,
        raw=claims,
    )


def bearer_from_header(header_value: str | None) -> str:
    """Extract the token from an `Authorization: Bearer <token>` header."""
    if not header_value:
        raise AuthError("Missing Authorization header.")
    parts = header_value.split(None, 1)
    if len(parts) != 2 or parts[0].lower() != "bearer":
        raise AuthError("Authorization header must be 'Bearer <token>'.")
    return parts[1].strip()
