"""FastAPI dependencies: authentication, the approval gate, and admin checks.

The layering is deliberate, because each layer answers a different question:

    require_authenticated  -> who are you?      (JWT signature)
    require_approved       -> may you be here?  (profiles.status, from the DB)
    require_admin          -> may you do this?  (profiles.role, from the DB)

Status and role are read from the database on every request, never from the token.
A JWT stays valid until it expires, so if authorisation came from token claims an
admin's revocation would not take effect for up to an hour. Reading the profile
costs one indexed lookup and makes revocation immediate.

A short-lived cache absorbs the obvious burst (polling a running scan) without
meaningfully delaying revocation.
"""

from __future__ import annotations

import logging
import threading
import time
from typing import Annotated

from fastapi import Depends, Header, HTTPException, Request, status

from codesentry.auth.jwt_verify import AuthError, bearer_from_header, verify_token
from codesentry.auth.models import AccountStatus, Principal, UserRole
from codesentry.config import get_settings
from codesentry.storage.supabase import SupabaseError, get_supabase

logger = logging.getLogger(__name__)

#: Profile cache TTL. Small enough that a suspension takes effect promptly.
PROFILE_CACHE_SECONDS = 15


class _ProfileCache:
    def __init__(self) -> None:
        self._entries: dict[str, tuple[float, Principal]] = {}
        self._lock = threading.Lock()

    def get(self, user_id: str) -> Principal | None:
        with self._lock:
            entry = self._entries.get(user_id)
            if entry is None:
                return None
            cached_at, principal = entry
            if time.monotonic() - cached_at > PROFILE_CACHE_SECONDS:
                self._entries.pop(user_id, None)
                return None
            return principal

    def put(self, user_id: str, principal: Principal) -> None:
        with self._lock:
            if len(self._entries) > 5000:
                self._entries.clear()
            self._entries[user_id] = (time.monotonic(), principal)

    def invalidate(self, user_id: str) -> None:
        with self._lock:
            self._entries.pop(user_id, None)

    def clear(self) -> None:
        with self._lock:
            self._entries.clear()


_profiles = _ProfileCache()


def invalidate_profile(user_id: str) -> None:
    """Call after an admin changes someone's role or status."""
    _profiles.invalidate(user_id)


def _unauthorised(detail: str) -> HTTPException:
    # WWW-Authenticate tells the client to re-authenticate rather than retry.
    return HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail=detail,
        headers={"WWW-Authenticate": "Bearer"},
    )


async def require_authenticated(
    authorization: Annotated[str | None, Header()] = None,
) -> Principal:
    """Verify the JWT and load the caller's profile. Does NOT check approval."""
    settings = get_settings()
    if not settings.auth_enabled:
        raise HTTPException(
            status.HTTP_501_NOT_IMPLEMENTED,
            "Authentication is not configured on this server.",
        )

    try:
        token = bearer_from_header(authorization)
        claims = verify_token(
            token,
            supabase_url=settings.supabase_url or "",
            jwt_secret=settings.supabase_jwt_secret,
        )
    except AuthError as exc:
        raise _unauthorised(str(exc)) from None

    cached = _profiles.get(claims.sub)
    if cached is not None:
        # Re-attach the current token: the cached principal may hold an older one,
        # and downstream RLS calls must use the token from *this* request.
        return cached.model_copy(update={"access_token": token})

    client = get_supabase()
    if client is None:  # pragma: no cover - auth_enabled implies configured
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, "Database is unavailable.")

    try:
        row = client.get_profile(claims.sub, user_token=token)
        if row is None:
            # The auth trigger has not run yet, or this is the very first request.
            row = client.ensure_profile(claims.sub, claims.email)
    except SupabaseError as exc:
        logger.warning("profile lookup failed: %s", exc)
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, "Could not load your profile.") from None

    if row is None:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "No profile exists for this account.")

    principal = Principal(
        id=str(row.get("id") or claims.sub),
        email=str(row.get("email") or claims.email),
        role=_enum(UserRole, row.get("role"), UserRole.USER),
        status=_enum(AccountStatus, row.get("status"), AccountStatus.PENDING),
        full_name=row.get("full_name"),
        avatar_url=row.get("avatar_url"),
        scan_quota_per_day=int(row.get("scan_quota_per_day") or 25),
        access_token=token,
    )
    _profiles.put(principal.id, principal)
    return principal


async def require_approved(
    principal: Annotated[Principal, Depends(require_authenticated)],
) -> Principal:
    """The access gate. Every user-facing endpoint depends on this."""
    if principal.status is AccountStatus.APPROVED:
        return principal

    # Distinct, actionable messages. This is not an information leak: the caller
    # already proved they own this account, and it is their own status.
    if principal.status is AccountStatus.PENDING:
        raise HTTPException(
            status.HTTP_403_FORBIDDEN,
            "Your account is awaiting administrator approval.",
        )
    if principal.status is AccountStatus.REJECTED:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Your access request was declined.")
    raise HTTPException(status.HTTP_403_FORBIDDEN, "Your account is suspended.")


async def require_admin(
    principal: Annotated[Principal, Depends(require_approved)],
) -> Principal:
    """Admin-only endpoints.

    Note this stacks on `require_approved`, so a suspended admin loses access too.
    """
    if not principal.is_admin:
        # 404 rather than 403 would hide the endpoint's existence, but the admin
        # routes are documented, so a clear 403 is more honest and no less safe.
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Administrator access required.")
    return principal


async def optional_principal(
    authorization: Annotated[str | None, Header()] = None,
) -> Principal | None:
    """For endpoints that behave differently when signed in, without requiring it."""
    if not authorization:
        return None
    try:
        return await require_authenticated(authorization)
    except HTTPException:
        return None


def client_ip(request: Request) -> str:
    """Best-effort client IP for audit rows and rate limiting.

    `X-Forwarded-For` is trusted only when the server is explicitly told it sits
    behind a proxy, because otherwise any client can forge the header and defeat
    per-IP rate limiting by rotating it.
    """
    import os

    if os.environ.get("CODESENTRY_TRUST_PROXY_HEADERS", "").lower() in {"1", "true", "yes"}:
        forwarded = request.headers.get("x-forwarded-for")
        if forwarded:
            return forwarded.split(",")[0].strip()[:64]
    return request.client.host if request.client else "unknown"


def _enum(enum_cls, raw, default):  # type: ignore[no-untyped-def]
    try:
        return enum_cls(raw)
    except (ValueError, TypeError):
        return default
