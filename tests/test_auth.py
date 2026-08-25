"""JWT verification and the admin-approval gate.

These are the tests that matter most in hosted mode. If `verify_token` accepts a
token it should not, or `require_approved` lets a pending account through, every
other control in the system is irrelevant.
"""

from __future__ import annotations

import time
from typing import Any

import jwt as pyjwt
import pytest

from codesentry.auth.jwt_verify import (
    AuthError,
    bearer_from_header,
    verify_token,
)

SUPABASE_URL = "https://testproject.supabase.co"
ISSUER = f"{SUPABASE_URL}/auth/v1"
SECRET = "a-test-jwt-secret-that-is-long-enough-to-be-realistic"
USER_ID = "3f2b9c4e-1a2b-4c3d-8e9f-0a1b2c3d4e5f"


def make_token(
    *,
    secret: str = SECRET,
    algorithm: str = "HS256",
    sub: str = USER_ID,
    email: str = "user@example.com",
    audience: str | None = "authenticated",
    issuer: str | None = ISSUER,
    expires_in: int = 3600,
    extra: dict[str, Any] | None = None,
    omit: tuple[str, ...] = (),
) -> str:
    claims: dict[str, Any] = {
        "sub": sub,
        "email": email,
        "aud": audience,
        "iss": issuer,
        "exp": int(time.time()) + expires_in,
        "iat": int(time.time()),
        "role": "authenticated",
    }
    if extra:
        claims.update(extra)
    for key in omit:
        claims.pop(key, None)
    return pyjwt.encode(claims, secret, algorithm=algorithm)


def verify(token: str) -> Any:
    return verify_token(token, supabase_url=SUPABASE_URL, jwt_secret=SECRET)


class TestValidTokens:
    def test_accepts_a_correct_token(self) -> None:
        claims = verify(make_token())
        assert claims.sub == USER_ID
        assert claims.email == "user@example.com"

    def test_email_is_normalised(self) -> None:
        assert verify(make_token(email="  MiXeD@Example.COM ")).email == "mixed@example.com"

    def test_trailing_slash_on_url_is_tolerated(self) -> None:
        claims = verify_token(
            make_token(), supabase_url=SUPABASE_URL + "/", jwt_secret=SECRET
        )
        assert claims.sub == USER_ID


class TestSignatureForgery:
    def test_rejects_wrong_secret(self) -> None:
        with pytest.raises(AuthError):
            verify(make_token(secret="a-completely-different-secret-value"))

    def test_rejects_alg_none(self) -> None:
        """The classic bypass: unsigned token with alg set to none."""
        forged = pyjwt.encode(
            {
                "sub": USER_ID, "email": "attacker@evil.test", "aud": "authenticated",
                "iss": ISSUER, "exp": int(time.time()) + 3600,
            },
            key="",
            algorithm="none",
        )
        with pytest.raises(AuthError, match="unsupported signing algorithm"):
            verify(forged)

    def test_rejects_unsupported_algorithm(self) -> None:
        token = make_token(algorithm="HS512")
        with pytest.raises(AuthError, match="unsupported signing algorithm"):
            verify(token)

    def test_rejects_tampered_payload(self) -> None:
        import base64
        import json

        token = make_token()
        header, payload, signature = token.split(".")
        decoded = json.loads(base64.urlsafe_b64decode(payload + "=="))
        decoded["email"] = "attacker@evil.test"
        tampered = base64.urlsafe_b64encode(
            json.dumps(decoded).encode()
        ).decode().rstrip("=")
        with pytest.raises(AuthError):
            verify(f"{header}.{tampered}.{signature}")

    def test_rejects_missing_secret_config(self) -> None:
        with pytest.raises(AuthError, match="not configured"):
            verify_token(make_token(), supabase_url=SUPABASE_URL, jwt_secret=None)


class TestClaimValidation:
    def test_rejects_expired_token(self) -> None:
        with pytest.raises(AuthError, match="expired"):
            verify(make_token(expires_in=-120))

    def test_small_clock_skew_is_tolerated(self) -> None:
        assert verify(make_token(expires_in=-5)).sub == USER_ID

    def test_rejects_wrong_audience(self) -> None:
        """An anon-role token must not pass as a user token."""
        with pytest.raises(AuthError, match="not valid for this application"):
            verify(make_token(audience="anon"))

    def test_rejects_token_from_another_project(self) -> None:
        with pytest.raises(AuthError, match="different project"):
            verify(make_token(issuer="https://someone-elses.supabase.co/auth/v1"))

    @pytest.mark.parametrize("missing", ["exp", "sub", "aud", "iss"])
    def test_rejects_missing_required_claim(self, missing: str) -> None:
        with pytest.raises(AuthError):
            verify(make_token(omit=(missing,)))

    def test_rejects_non_uuid_subject(self) -> None:
        with pytest.raises(AuthError, match="not a valid user id"):
            verify(make_token(sub="admin"))

    def test_rejects_sql_injection_shaped_subject(self) -> None:
        with pytest.raises(AuthError):
            verify(make_token(sub="' or '1'='1"))


class TestMalformedInput:
    @pytest.mark.parametrize(
        "token",
        ["", "   ", "not-a-jwt", "a.b", "a.b.c.d", "....", "Bearer x.y.z"],
    )
    def test_rejects_garbage(self, token: str) -> None:
        with pytest.raises(AuthError):
            verify(token)

    def test_rejects_oversized_token(self) -> None:
        with pytest.raises(AuthError):
            verify("a." + "x" * 20_000 + ".c")


class TestBearerHeader:
    def test_extracts_token(self) -> None:
        assert bearer_from_header("Bearer abc.def.ghi") == "abc.def.ghi"

    def test_is_case_insensitive_on_scheme(self) -> None:
        assert bearer_from_header("bearer abc.def.ghi") == "abc.def.ghi"

    @pytest.mark.parametrize(
        "header", [None, "", "Basic dXNlcjpwYXNz", "abc.def.ghi", "Bearer"]
    )
    def test_rejects_bad_headers(self, header: str | None) -> None:
        with pytest.raises(AuthError):
            bearer_from_header(header)


class TestPrincipal:
    def test_token_is_excluded_from_serialisation(self) -> None:
        """The JWT must never be echoed back to a client."""
        from codesentry.auth.models import AccountStatus, Principal, UserRole

        principal = Principal(
            id=USER_ID, email="u@example.com", role=UserRole.ADMIN,
            status=AccountStatus.APPROVED, access_token="secret.jwt.value",
        )
        assert "secret.jwt.value" not in str(principal.public_dict())
        assert "access_token" not in principal.public_dict()
        assert "secret.jwt.value" not in principal.model_dump_json()

    def test_admin_requires_approved_status(self) -> None:
        """A suspended admin is not an admin."""
        from codesentry.auth.models import AccountStatus, Principal, UserRole

        suspended = Principal(
            id=USER_ID, email="u@example.com", role=UserRole.ADMIN,
            status=AccountStatus.SUSPENDED,
        )
        assert not suspended.is_admin
        assert not suspended.is_approved

    def test_pending_user_is_not_approved(self) -> None:
        from codesentry.auth.models import AccountStatus, Principal

        pending = Principal(id=USER_ID, email="u@example.com", status=AccountStatus.PENDING)
        assert not pending.is_approved
        assert not pending.is_admin
