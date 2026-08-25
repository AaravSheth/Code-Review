"""Authentication and authorisation.

Supabase issues the JWT (Google OAuth happens entirely between the browser and
Supabase, so no password or Google token ever reaches this service). This package
verifies that JWT and enforces the admin-approval gate.
"""

from codesentry.auth.jwt_verify import AuthError, TokenClaims, verify_token
from codesentry.auth.models import AccountStatus, Principal, UserRole

__all__ = [
    "AccountStatus",
    "AuthError",
    "Principal",
    "TokenClaims",
    "UserRole",
    "verify_token",
]
