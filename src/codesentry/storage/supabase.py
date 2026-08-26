"""Supabase (PostgREST) client.

Two distinct credentials, and the difference matters:

  * **anon key** — public, safe in the browser, always subject to RLS.
  * **service-role key** — bypasses RLS entirely. It is a database superuser in
    practice. It must never be sent to a browser, never logged, and never included
    in an error message.

This module runs server-side only and prefers the *user's own JWT* for reads, so
RLS stays in force and a mistake in a filter cannot leak another user's rows. The
service-role key is used only where RLS deliberately has no policy: writing audit
rows, and creating scan records on behalf of a verified caller.

`_redact_error` exists because PostgREST echoes request context in errors, and an
unfiltered exception string can end up in logs alongside the key.
"""

from __future__ import annotations

import logging
import re
from typing import Any, Literal
from urllib.parse import quote

import httpx

logger = logging.getLogger(__name__)

_TIMEOUT = httpx.Timeout(connect=5.0, read=20.0, write=10.0, pool=5.0)
_MAX_ROWS = 1000

Role = Literal["anon", "service", "user"]


class SupabaseError(RuntimeError):
    """A Supabase call failed. Message is safe to surface to a client."""


def _redact_error(text: str) -> str:
    """Strip anything key-shaped out of an error string before it is logged."""
    if not text:
        return ""
    # JWTs (both keys are JWTs) and long opaque tokens.
    text = re.sub(r"eyJ[A-Za-z0-9_\-]{10,}\.[A-Za-z0-9_\-]{10,}\.[A-Za-z0-9_\-]{10,}",
                  "[redacted-jwt]", text)
    text = re.sub(r"sb_(?:secret|publishable)_[A-Za-z0-9_\-]{10,}", "[redacted-key]", text)
    text = re.sub(r"(?i)(apikey|authorization|bearer)\s*[:=]\s*\S+", r"\1=[redacted]", text)
    return text[:500]


class SupabaseClient:
    """Thin PostgREST wrapper. Only the operations this app needs."""

    def __init__(self, url: str, anon_key: str, service_key: str | None = None) -> None:
        if not url or not url.startswith("https://"):
            raise SupabaseError("SUPABASE_URL must be an https URL.")
        self.url = url.rstrip("/")
        self.rest = f"{self.url}/rest/v1"
        self.anon_key = anon_key
        self.service_key = service_key

    @property
    def has_service_key(self) -> bool:
        return bool(self.service_key)

    def _headers(self, role: Role, user_token: str | None = None) -> dict[str, str]:
        if role == "service":
            if not self.service_key:
                raise SupabaseError("Server is missing SUPABASE_SERVICE_ROLE_KEY.")
            api_key, bearer = self.service_key, self.service_key
        elif role == "user":
            if not user_token:
                raise SupabaseError("A user token is required for this call.")
            api_key, bearer = self.anon_key, user_token
        else:
            api_key, bearer = self.anon_key, self.anon_key

        return {
            "apikey": api_key,
            "Authorization": f"Bearer {bearer}",
            "Content-Type": "application/json",
            "Accept": "application/json",
        }

    def _request(
        self,
        method: str,
        path: str,
        *,
        role: Role = "user",
        user_token: str | None = None,
        params: dict[str, str] | None = None,
        json_body: Any = None,
        prefer: str | None = None,
    ) -> Any:
        headers = self._headers(role, user_token)
        if prefer:
            headers["Prefer"] = prefer

        try:
            with httpx.Client(timeout=_TIMEOUT) as client:
                response = client.request(
                    method,
                    f"{self.rest}{path}",
                    headers=headers,
                    params=params,
                    json=json_body,
                )
        except httpx.HTTPError as exc:
            logger.warning("supabase transport error: %s", type(exc).__name__)
            raise SupabaseError("Could not reach the database.") from exc

        if response.status_code == 401:
            raise SupabaseError("Database rejected the credentials.")
        if response.status_code == 403:
            # Almost always RLS doing its job.
            raise SupabaseError("Not permitted.")
        if response.status_code >= 400:
            logger.warning(
                "supabase %s %s -> %s: %s",
                method, path, response.status_code, _redact_error(response.text),
            )
            raise SupabaseError(f"Database error ({response.status_code}).")

        if not response.content:
            return None
        try:
            return response.json()
        except ValueError:
            return None

    # ------------------------------------------------------------------ profiles

    def get_profile(self, user_id: str, *, user_token: str) -> dict[str, Any] | None:
        rows = self._request(
            "GET",
            "/profiles",
            role="user",
            user_token=user_token,
            params={"id": f"eq.{quote(user_id, safe='')}", "select": "*", "limit": "1"},
        )
        return rows[0] if isinstance(rows, list) and rows else None

    def ensure_profile(self, user_id: str, email: str, *, full_name: str | None = None,
                       avatar_url: str | None = None) -> dict[str, Any] | None:
        """Create the pending profile if the auth trigger has not yet run.

        Belt and braces: the `on_auth_user_created` trigger normally does this, but
        a first request can race it. Always inserts as pending/user, never with an
        elevated role, so this path cannot be used to bootstrap an admin.
        """
        rows = self._request(
            "POST",
            "/profiles",
            role="service",
            json_body={
                "id": user_id,
                "email": email,
                "full_name": full_name,
                "avatar_url": avatar_url,
                "status": "pending",
                "role": "user",
            },
            prefer="return=representation,resolution=merge-duplicates",
        )
        return rows[0] if isinstance(rows, list) and rows else None

    def touch_last_seen(self, user_id: str) -> None:
        try:
            self._request(
                "PATCH",
                "/profiles",
                role="service",
                params={"id": f"eq.{quote(user_id, safe='')}"},
                json_body={"last_seen_at": "now()"},
                prefer="return=minimal",
            )
        except SupabaseError:
            pass  # Presence tracking must never break a request.

    def list_profiles(self, *, user_token: str, status: str | None = None,
                      limit: int = 200) -> list[dict[str, Any]]:
        params = {
            "select": "*",
            "order": "requested_at.desc",
            "limit": str(min(limit, _MAX_ROWS)),
        }
        if status:
            params["status"] = f"eq.{status}"
        rows = self._request("GET", "/profiles", role="user", user_token=user_token, params=params)
        return rows if isinstance(rows, list) else []

    def admin_overview(self, *, user_token: str, limit: int = 200) -> list[dict[str, Any]]:
        rows = self._request(
            "GET",
            "/admin_user_overview",
            role="user",
            user_token=user_token,
            params={"select": "*", "order": "requested_at.desc",
                    "limit": str(min(limit, _MAX_ROWS))},
        )
        return rows if isinstance(rows, list) else []

    def set_account_status(
        self,
        target_user_id: str,
        status: str,
        *,
        user_token: str,
        note: str | None = None,
    ) -> dict[str, Any] | None:
        """Approve / reject / suspend a user.

        Sent with the ADMIN'S OWN token, not the service key, so the RLS policy and
        the `guard_profile_changes` trigger both still apply. If the caller is not
        actually an admin the database refuses, which means an authorisation bug in
        the API layer cannot by itself grant access.
        """
        if status not in {"pending", "approved", "rejected", "suspended"}:
            raise SupabaseError(f"Invalid status {status!r}.")

        body: dict[str, Any] = {"status": status}
        if note is not None:
            body["rejection_note"] = note[:500]

        rows = self._request(
            "PATCH",
            "/profiles",
            role="user",
            user_token=user_token,
            params={"id": f"eq.{quote(target_user_id, safe='')}"},
            json_body=body,
            prefer="return=representation",
        )
        return rows[0] if isinstance(rows, list) and rows else None

    def set_role(self, target_user_id: str, role: str, *, user_token: str) -> dict[str, Any] | None:
        if role not in {"user", "admin"}:
            raise SupabaseError(f"Invalid role {role!r}.")
        rows = self._request(
            "PATCH",
            "/profiles",
            role="user",
            user_token=user_token,
            params={"id": f"eq.{quote(target_user_id, safe='')}"},
            json_body={"role": role},
            prefer="return=representation",
        )
        return rows[0] if isinstance(rows, list) and rows else None

    def set_quota(self, target_user_id: str, quota: int, *, user_token: str) -> None:
        self._request(
            "PATCH",
            "/profiles",
            role="user",
            user_token=user_token,
            params={"id": f"eq.{quote(target_user_id, safe='')}"},
            json_body={"scan_quota_per_day": max(0, min(int(quota), 10_000))},
            prefer="return=minimal",
        )

    # --------------------------------------------------------------------- scans

    def create_scan(self, user_id: str, target_label: str, *, target_url: str | None = None,
                    target_ref: str | None = None, mode: str = "full_repo") -> str:
        rows = self._request(
            "POST",
            "/scans",
            role="service",
            json_body={
                "user_id": user_id,
                "target_label": target_label[:300],
                "target_url": target_url,
                "target_ref": target_ref,
                "mode": mode,
                "status": "queued",
            },
            prefer="return=representation",
        )
        if not isinstance(rows, list) or not rows:
            raise SupabaseError("Could not create the scan record.")
        return str(rows[0]["id"])

    def update_scan(self, scan_id: str, **fields: Any) -> None:
        allowed = {
            "status", "stage", "error", "grade", "risk_score", "finding_count",
            "count_critical", "count_high", "count_medium", "count_low", "count_info",
            "files_scanned", "commits_scanned", "duration_seconds", "analyzers_run",
            "llm_used", "finished_at",
        }
        body = {k: v for k, v in fields.items() if k in allowed}
        if not body:
            return
        self._request(
            "PATCH",
            "/scans",
            role="service",
            params={"id": f"eq.{quote(scan_id, safe='')}"},
            json_body=body,
            prefer="return=minimal",
        )

    def insert_findings(self, scan_id: str, findings: list[dict[str, Any]]) -> None:
        """Persist finding METADATA only.

        The caller must not pass excerpts or messages; the schema has no column for
        them, so PostgREST would reject the write anyway. That is intentional: the
        database must never become a searchable index of where secrets are.
        """
        if not findings:
            return
        permitted = {
            "rule_id", "title", "severity", "category", "confidence",
            "file_path", "line", "analyzer", "group_hash",
        }
        rows = [
            {"scan_id": scan_id, **{k: v for k, v in f.items() if k in permitted}}
            for f in findings[:_MAX_ROWS]
        ]
        self._request("POST", "/findings", role="service", json_body=rows,
                      prefer="return=minimal")

    def list_scans(self, *, user_token: str, user_id: str | None = None,
                   limit: int = 50) -> list[dict[str, Any]]:
        params = {
            "select": "*",
            "order": "created_at.desc",
            "limit": str(min(limit, _MAX_ROWS)),
        }
        if user_id:
            params["user_id"] = f"eq.{user_id}"
        rows = self._request("GET", "/scans", role="user", user_token=user_token, params=params)
        return rows if isinstance(rows, list) else []

    def get_scan(self, scan_id: str, *, user_token: str) -> dict[str, Any] | None:
        rows = self._request(
            "GET", "/scans", role="user", user_token=user_token,
            params={"id": f"eq.{quote(scan_id, safe='')}", "select": "*", "limit": "1"},
        )
        return rows[0] if isinstance(rows, list) and rows else None

    def get_findings(self, scan_id: str, *, user_token: str) -> list[dict[str, Any]]:
        rows = self._request(
            "GET", "/findings", role="user", user_token=user_token,
            params={
                "scan_id": f"eq.{quote(scan_id, safe='')}",
                "select": "*",
                "order": "severity.asc,file_path.asc",
                "limit": str(_MAX_ROWS),
            },
        )
        return rows if isinstance(rows, list) else []

    def count_scans_today(self, user_id: str) -> int:
        """Quota check. Uses the service key so it cannot be bypassed by RLS."""
        try:
            response = self._request(
                "GET",
                "/scans",
                role="service",
                params={
                    "user_id": f"eq.{quote(user_id, safe='')}",
                    "created_at": "gte.now()-interval'24 hours'",
                    "select": "id",
                    "limit": "10000",
                },
            )
        except SupabaseError:
            return 0
        return len(response) if isinstance(response, list) else 0

    # ----------------------------------------------------------------- audit log

    def audit(self, action: str, *, actor_id: str | None = None,
              actor_email: str | None = None, subject_id: str | None = None,
              detail: dict[str, Any] | None = None, ip: str | None = None) -> None:
        """Append an audit row. Never raises — logging must not break a request."""
        try:
            self._request(
                "POST",
                "/audit_log",
                role="service",
                json_body={
                    "actor_id": actor_id,
                    "actor_email": actor_email,
                    "action": action[:100],
                    "subject_id": subject_id,
                    "detail": detail or {},
                    "ip_address": ip,
                },
                prefer="return=minimal",
            )
        except SupabaseError:
            logger.warning("could not write audit row for action=%s", action)

    def list_audit(self, *, user_token: str, limit: int = 200) -> list[dict[str, Any]]:
        rows = self._request(
            "GET", "/audit_log", role="user", user_token=user_token,
            params={"select": "*", "order": "created_at.desc",
                    "limit": str(min(limit, _MAX_ROWS))},
        )
        return rows if isinstance(rows, list) else []


_client: SupabaseClient | None = None


def get_supabase() -> SupabaseClient | None:
    """Build the client from settings, or None when Supabase is not configured.

    Returning None rather than raising keeps the tool fully usable as a local CLI
    with no database at all; only the multi-user dashboard needs Supabase.
    """
    global _client  # noqa: PLW0603
    if _client is not None:
        return _client

    from codesentry.config import get_settings

    settings = get_settings()
    if not settings.supabase_url or not settings.supabase_anon_key:
        return None

    _client = SupabaseClient(
        url=settings.supabase_url,
        anon_key=settings.supabase_anon_key,
        service_key=settings.supabase_service_role_key,
    )
    return _client


def reset_supabase_cache() -> None:
    """Test helper."""
    global _client  # noqa: PLW0603
    _client = None
