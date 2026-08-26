"""Auth domain types."""

from __future__ import annotations

from datetime import datetime
from enum import Enum

from pydantic import BaseModel, Field


class UserRole(str, Enum):
    USER = "user"
    ADMIN = "admin"


class AccountStatus(str, Enum):
    PENDING = "pending"
    APPROVED = "approved"
    REJECTED = "rejected"
    SUSPENDED = "suspended"


class Principal(BaseModel):
    """An authenticated caller, after the profile lookup.

    `status` is authoritative and comes from the database, never from the JWT.
    A JWT proves identity; it does not prove authorisation, and a token issued
    before an admin revoked access would otherwise still carry stale claims.
    """

    model_config = {"frozen": True}

    id: str
    email: str
    role: UserRole = UserRole.USER
    status: AccountStatus = AccountStatus.PENDING
    full_name: str | None = None
    avatar_url: str | None = None
    scan_quota_per_day: int = 25
    approved_at: datetime | None = None
    #: Raw JWT, forwarded to Supabase so RLS applies to the caller's own queries.
    access_token: str = Field(default="", repr=False, exclude=True)

    @property
    def is_admin(self) -> bool:
        return self.role is UserRole.ADMIN and self.status is AccountStatus.APPROVED

    @property
    def is_approved(self) -> bool:
        return self.status is AccountStatus.APPROVED

    def public_dict(self) -> dict[str, object]:
        """Safe to serialise to the browser. Excludes the token."""
        return {
            "id": self.id,
            "email": self.email,
            "role": self.role.value,
            "status": self.status.value,
            "full_name": self.full_name,
            "avatar_url": self.avatar_url,
            "is_admin": self.is_admin,
            "scan_quota_per_day": self.scan_quota_per_day,
        }
