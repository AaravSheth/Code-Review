"""Admin endpoints: approve users, manage roles and quotas, read the audit log.

Two safeguards worth calling out:

  * Every mutation is sent to Supabase with the **admin's own JWT**, not the
    service-role key. So the RLS policy and the `guard_profile_changes` trigger
    both re-check the caller independently. If `require_admin` here were ever
    bypassed, the database would still refuse the write. Authorisation is enforced
    twice, in two different systems.

  * An admin cannot change their own role or status. Enforced here for a clear
    error message and again by the database trigger. Without it, an admin can
    accidentally demote themselves and lock everyone out of the instance, since
    there is no self-service path back to admin.
"""

from __future__ import annotations

import logging
from typing import Annotated

from fastapi import APIRouter, Body, Depends, HTTPException, Request, status
from pydantic import BaseModel, Field

from codesentry.auth.dependencies import client_ip, invalidate_profile, require_admin
from codesentry.auth.models import Principal
from codesentry.storage.supabase import SupabaseError, get_supabase

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/admin", tags=["admin"])

AdminDep = Annotated[Principal, Depends(require_admin)]

_UUID_LEN = 36


class StatusChange(BaseModel):
    status: str = Field(pattern="^(pending|approved|rejected|suspended)$")
    note: str | None = Field(default=None, max_length=500)


class RoleChange(BaseModel):
    role: str = Field(pattern="^(user|admin)$")


class QuotaChange(BaseModel):
    scan_quota_per_day: int = Field(ge=0, le=10_000)


def _client_or_503():  # type: ignore[no-untyped-def]
    client = get_supabase()
    if client is None:
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, "Database is not configured.")
    return client


def _validate_target(user_id: str) -> str:
    if not user_id or len(user_id) != _UUID_LEN:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "Invalid user id.")
    return user_id


@router.get("/users")
async def list_users(admin: AdminDep, status_filter: str | None = None) -> dict[str, object]:
    """Every user, with scan counts. Backs the admin table."""
    client = _client_or_503()
    try:
        rows = client.admin_overview(user_token=admin.access_token)
    except SupabaseError as exc:
        raise HTTPException(status.HTTP_502_BAD_GATEWAY, str(exc)) from None

    if status_filter:
        rows = [r for r in rows if r.get("status") == status_filter]

    counts = {"pending": 0, "approved": 0, "rejected": 0, "suspended": 0}
    for row in rows:
        key = str(row.get("status", ""))
        if key in counts:
            counts[key] += 1

    return {"users": rows, "counts": counts, "total": len(rows)}


@router.get("/pending")
async def list_pending(admin: AdminDep) -> dict[str, object]:
    """The approval queue — the admin's main job."""
    client = _client_or_503()
    try:
        rows = client.list_profiles(user_token=admin.access_token, status="pending")
    except SupabaseError as exc:
        raise HTTPException(status.HTTP_502_BAD_GATEWAY, str(exc)) from None
    return {"pending": rows, "count": len(rows)}


@router.post("/users/{user_id}/status")
async def change_status(
    user_id: str,
    admin: AdminDep,
    request: Request,
    payload: Annotated[StatusChange, Body()],
) -> dict[str, object]:
    """Approve, reject, suspend or re-queue a user."""
    _validate_target(user_id)
    client = _client_or_503()

    if user_id == admin.id and payload.status != "approved":
        raise HTTPException(
            status.HTTP_400_BAD_REQUEST,
            "You cannot revoke your own access. Ask another admin.",
        )

    try:
        row = client.set_account_status(
            user_id, payload.status, user_token=admin.access_token, note=payload.note
        )
    except SupabaseError as exc:
        raise HTTPException(status.HTTP_502_BAD_GATEWAY, str(exc)) from None

    if row is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "No such user.")

    # The target's cached principal is now stale; drop it so the change is
    # effective on their very next request rather than up to the cache TTL later.
    invalidate_profile(user_id)

    client.audit(
        f"user.status.{payload.status}",
        actor_id=admin.id,
        actor_email=admin.email,
        subject_id=user_id,
        detail={"status": payload.status, "note": payload.note},
        ip=client_ip(request),
    )
    return {"user": row}


@router.post("/users/{user_id}/role")
async def change_role(
    user_id: str,
    admin: AdminDep,
    request: Request,
    payload: Annotated[RoleChange, Body()],
) -> dict[str, object]:
    """Promote to admin or demote to user."""
    _validate_target(user_id)

    if user_id == admin.id:
        raise HTTPException(
            status.HTTP_400_BAD_REQUEST,
            "You cannot change your own role. Ask another admin.",
        )

    client = _client_or_503()
    try:
        row = client.set_role(user_id, payload.role, user_token=admin.access_token)
    except SupabaseError as exc:
        raise HTTPException(status.HTTP_502_BAD_GATEWAY, str(exc)) from None

    if row is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "No such user.")

    invalidate_profile(user_id)
    client.audit(
        f"user.role.{payload.role}",
        actor_id=admin.id,
        actor_email=admin.email,
        subject_id=user_id,
        detail={"role": payload.role},
        ip=client_ip(request),
    )
    return {"user": row}


@router.post("/users/{user_id}/quota")
async def change_quota(
    user_id: str,
    admin: AdminDep,
    request: Request,
    payload: Annotated[QuotaChange, Body()],
) -> dict[str, object]:
    _validate_target(user_id)
    client = _client_or_503()
    try:
        client.set_quota(user_id, payload.scan_quota_per_day, user_token=admin.access_token)
    except SupabaseError as exc:
        raise HTTPException(status.HTTP_502_BAD_GATEWAY, str(exc)) from None

    invalidate_profile(user_id)
    client.audit(
        "user.quota",
        actor_id=admin.id,
        actor_email=admin.email,
        subject_id=user_id,
        detail={"scan_quota_per_day": payload.scan_quota_per_day},
        ip=client_ip(request),
    )
    return {"ok": True, "scan_quota_per_day": payload.scan_quota_per_day}


@router.get("/scans")
async def all_scans(admin: AdminDep, limit: int = 100) -> dict[str, object]:
    """Every scan across all users. Metadata only — no excerpts are stored."""
    client = _client_or_503()
    try:
        rows = client.list_scans(user_token=admin.access_token, limit=min(limit, 500))
    except SupabaseError as exc:
        raise HTTPException(status.HTTP_502_BAD_GATEWAY, str(exc)) from None
    return {"scans": rows, "count": len(rows)}


@router.get("/audit")
async def audit_log(admin: AdminDep, limit: int = 200) -> dict[str, object]:
    """Append-only record of every privileged action."""
    client = _client_or_503()
    try:
        rows = client.list_audit(user_token=admin.access_token, limit=min(limit, 500))
    except SupabaseError as exc:
        raise HTTPException(status.HTTP_502_BAD_GATEWAY, str(exc)) from None
    return {"entries": rows, "count": len(rows)}


@router.get("/stats")
async def stats(admin: AdminDep) -> dict[str, object]:
    """Headline numbers for the admin landing page."""
    client = _client_or_503()
    try:
        users = client.admin_overview(user_token=admin.access_token)
        scans = client.list_scans(user_token=admin.access_token, limit=500)
    except SupabaseError as exc:
        raise HTTPException(status.HTTP_502_BAD_GATEWAY, str(exc)) from None

    by_status: dict[str, int] = {}
    for user in users:
        key = str(user.get("status", "unknown"))
        by_status[key] = by_status.get(key, 0) + 1

    return {
        "users_total": len(users),
        "users_by_status": by_status,
        "scans_total": len(scans),
        "findings_total": sum(int(s.get("finding_count") or 0) for s in scans),
        "critical_total": sum(int(s.get("count_critical") or 0) for s in scans),
        "high_total": sum(int(s.get("count_high") or 0) for s in scans),
        "grade_distribution": _grades(scans),
    }


def _grades(scans: list[dict[str, object]]) -> dict[str, int]:
    out: dict[str, int] = {}
    for scan in scans:
        grade = scan.get("grade")
        if isinstance(grade, str):
            out[grade] = out.get(grade, 0) + 1
    return out
