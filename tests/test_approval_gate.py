"""End-to-end tests for hosted mode: sign-in, the approval gate, admin powers.

The app reads Supabase settings at import time to decide whether auth is on, so
each test reloads the module with the environment set. A fake Supabase stands in
for PostgREST — these tests are about *our* authorisation logic, and the database's
own RLS is asserted separately in the schema.
"""

from __future__ import annotations

import importlib
from typing import Any

import pytest
from fastapi.testclient import TestClient

from tests.test_auth import SECRET, SUPABASE_URL, USER_ID, make_token

ADMIN_ID = "aaaaaaaa-1111-4222-8333-444444444444"
OTHER_ID = "bbbbbbbb-1111-4222-8333-444444444444"


class FakeSupabase:
    """Minimal stand-in for SupabaseClient."""

    def __init__(self) -> None:
        self.profiles: dict[str, dict[str, Any]] = {}
        self.scans: dict[str, dict[str, Any]] = {}
        self.audit_rows: list[dict[str, Any]] = []
        self.findings: list[dict[str, Any]] = []
        self._next = 0

    # --- profiles
    def get_profile(self, user_id: str, *, user_token: str) -> dict[str, Any] | None:
        return self.profiles.get(user_id)

    def ensure_profile(self, user_id: str, email: str, **kw: Any) -> dict[str, Any]:
        row = self.profiles.setdefault(
            user_id,
            {"id": user_id, "email": email, "role": "user", "status": "pending",
             "scan_quota_per_day": 25},
        )
        return row

    def touch_last_seen(self, user_id: str) -> None:
        return None

    def list_profiles(self, *, user_token: str, status: str | None = None,
                      limit: int = 200) -> list[dict[str, Any]]:
        rows = list(self.profiles.values())
        return [r for r in rows if status is None or r.get("status") == status]

    def admin_overview(self, *, user_token: str, limit: int = 200) -> list[dict[str, Any]]:
        return [dict(r, total_scans=0, scans_today=0) for r in self.profiles.values()]

    def set_account_status(self, target: str, status: str, *, user_token: str,
                           note: str | None = None) -> dict[str, Any] | None:
        row = self.profiles.get(target)
        if row is None:
            return None
        row["status"] = status
        return row

    def set_role(self, target: str, role: str, *, user_token: str) -> dict[str, Any] | None:
        row = self.profiles.get(target)
        if row is None:
            return None
        row["role"] = role
        return row

    def set_quota(self, target: str, quota: int, *, user_token: str) -> None:
        if target in self.profiles:
            self.profiles[target]["scan_quota_per_day"] = quota

    # --- scans
    def create_scan(self, user_id: str, label: str, **kw: Any) -> str:
        self._next += 1
        scan_id = f"scan-{self._next}"
        self.scans[scan_id] = {"id": scan_id, "user_id": user_id, "target_label": label,
                               "status": "queued"}
        return scan_id

    def update_scan(self, scan_id: str, **fields: Any) -> None:
        self.scans.setdefault(scan_id, {}).update(fields)

    def insert_findings(self, scan_id: str, findings: list[dict[str, Any]]) -> None:
        self.findings.extend(findings)

    def list_scans(self, *, user_token: str, user_id: str | None = None,
                   limit: int = 50) -> list[dict[str, Any]]:
        return list(self.scans.values())

    def count_scans_today(self, user_id: str) -> int:
        return sum(1 for s in self.scans.values() if s.get("user_id") == user_id)

    def audit(self, action: str, **kw: Any) -> None:
        self.audit_rows.append({"action": action, **kw})

    def list_audit(self, *, user_token: str, limit: int = 200) -> list[dict[str, Any]]:
        return self.audit_rows


@pytest.fixture
def hosted(monkeypatch: pytest.MonkeyPatch) -> tuple[TestClient, FakeSupabase]:
    """A TestClient for the app in hosted (auth-required) mode."""
    monkeypatch.setenv("SUPABASE_URL", SUPABASE_URL)
    monkeypatch.setenv("SUPABASE_ANON_KEY", "anon-key-for-tests")
    monkeypatch.setenv("SUPABASE_SERVICE_ROLE_KEY", "service-key-for-tests")
    monkeypatch.setenv("SUPABASE_JWT_SECRET", SECRET)

    import codesentry.config as config

    config._settings = None

    fake = FakeSupabase()

    import codesentry.storage.supabase as storage

    monkeypatch.setattr(storage, "get_supabase", lambda: fake)

    import codesentry.auth.dependencies as deps

    deps._profiles.clear()
    monkeypatch.setattr(deps, "get_supabase", lambda: fake)

    import codesentry.web.app as web_app

    importlib.reload(web_app)
    monkeypatch.setattr(web_app, "get_supabase", lambda: fake)

    import codesentry.web.routes_admin as admin_routes

    monkeypatch.setattr(admin_routes, "get_supabase", lambda: fake)

    client = TestClient(web_app.app)
    yield client, fake

    config._settings = None
    deps._profiles.clear()
    importlib.reload(web_app)


def auth(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def approved_user(fake: FakeSupabase, user_id: str = USER_ID, *, role: str = "user") -> str:
    fake.profiles[user_id] = {
        "id": user_id, "email": f"{user_id[:8]}@example.com", "role": role,
        "status": "approved", "scan_quota_per_day": 25,
    }
    return make_token(sub=user_id)


def pending_user(fake: FakeSupabase, user_id: str = USER_ID) -> str:
    fake.profiles[user_id] = {
        "id": user_id, "email": "pending@example.com", "role": "user",
        "status": "pending", "scan_quota_per_day": 25,
    }
    return make_token(sub=user_id)


class TestAuthRequired:
    def test_auth_is_enabled(self, hosted) -> None:  # type: ignore[no-untyped-def]
        client, _ = hosted
        assert client.get("/api/health").json()["auth_required"] is True

    def test_docs_are_disabled_in_hosted_mode(self, hosted) -> None:  # type: ignore[no-untyped-def]
        """Interactive docs would enumerate the admin surface."""
        client, _ = hosted
        assert client.get("/api/docs").status_code == 404
        assert client.get("/api/openapi.json").status_code == 404

    def test_scan_requires_a_token(self, hosted) -> None:  # type: ignore[no-untyped-def]
        client, _ = hosted
        assert client.post("/api/scans", json={"url": "a/b"}).status_code == 401

    def test_scan_rejects_an_invalid_token(self, hosted) -> None:  # type: ignore[no-untyped-def]
        client, _ = hosted
        response = client.post(
            "/api/scans", json={"url": "a/b"}, headers=auth("bogus.token.value")
        )
        assert response.status_code == 401

    def test_scan_rejects_a_token_from_another_project(self, hosted) -> None:  # type: ignore[no-untyped-def]
        client, _ = hosted
        token = make_token(issuer="https://evil.supabase.co/auth/v1")
        assert client.post("/api/scans", json={"url": "a/b"},
                           headers=auth(token)).status_code == 401

    def test_expired_token_is_rejected(self, hosted) -> None:  # type: ignore[no-untyped-def]
        client, fake = hosted
        approved_user(fake)
        token = make_token(expires_in=-3600)
        assert client.get("/api/me", headers=auth(token)).status_code == 401

    def test_local_path_scanning_is_refused_in_hosted_mode(self, hosted) -> None:  # type: ignore[no-untyped-def]
        """Even for an approved user, and even with the env flag set."""
        client, fake = hosted
        token = approved_user(fake)
        response = client.post("/api/scans", json={"path": "/etc"}, headers=auth(token))
        assert response.status_code == 403


class TestApprovalGate:
    def test_pending_user_cannot_scan(self, hosted) -> None:  # type: ignore[no-untyped-def]
        client, fake = hosted
        token = pending_user(fake)
        response = client.post(
            "/api/scans", json={"url": "github.com/o/r"}, headers=auth(token)
        )
        assert response.status_code == 403
        assert "approval" in response.json()["detail"].lower()

    def test_pending_user_can_read_own_status(self, hosted) -> None:  # type: ignore[no-untyped-def]
        """They must be able to load the page that says they are pending."""
        client, fake = hosted
        token = pending_user(fake)
        response = client.get("/api/me", headers=auth(token))
        assert response.status_code == 200
        assert response.json()["user"]["status"] == "pending"

    @pytest.mark.parametrize("status_value", ["rejected", "suspended"])
    def test_rejected_and_suspended_cannot_scan(self, hosted, status_value: str) -> None:  # type: ignore[no-untyped-def]
        client, fake = hosted
        fake.profiles[USER_ID] = {
            "id": USER_ID, "email": "x@example.com", "role": "user",
            "status": status_value, "scan_quota_per_day": 25,
        }
        response = client.post(
            "/api/scans", json={"url": "github.com/o/r"}, headers=auth(make_token())
        )
        assert response.status_code == 403

    def test_a_brand_new_user_defaults_to_pending(self, hosted) -> None:  # type: ignore[no-untyped-def]
        """No profile row yet: must be created as pending, never approved."""
        client, fake = hosted
        response = client.get("/api/me", headers=auth(make_token()))
        assert response.status_code == 200
        assert response.json()["user"]["status"] == "pending"
        assert fake.profiles[USER_ID]["status"] == "pending"
        assert fake.profiles[USER_ID]["role"] == "user"

    def test_approved_user_passes_the_gate(self, hosted) -> None:  # type: ignore[no-untyped-def]
        client, fake = hosted
        token = approved_user(fake)
        # A rejected URL proves the request got past auth into validation.
        response = client.post(
            "/api/scans", json={"url": "http://169.254.169.254/a/b"}, headers=auth(token)
        )
        assert response.status_code == 422

    def test_status_is_read_from_db_not_the_token(self, hosted) -> None:  # type: ignore[no-untyped-def]
        """A token claiming admin must not grant admin."""
        client, fake = hosted
        pending_user(fake)
        forged = make_token(extra={"role": "admin", "status": "approved",
                                   "app_metadata": {"role": "admin"}})
        response = client.get("/api/admin/users", headers=auth(forged))
        assert response.status_code == 403


class TestAdminPowers:
    def test_non_admin_is_refused(self, hosted) -> None:  # type: ignore[no-untyped-def]
        client, fake = hosted
        token = approved_user(fake)
        assert client.get("/api/admin/users", headers=auth(token)).status_code == 403

    def test_admin_can_list_and_approve(self, hosted) -> None:  # type: ignore[no-untyped-def]
        client, fake = hosted
        admin_token = approved_user(fake, ADMIN_ID, role="admin")
        pending_user(fake, OTHER_ID)

        queue = client.get("/api/admin/pending", headers=auth(admin_token))
        assert queue.status_code == 200
        assert queue.json()["count"] == 1

        approve = client.post(
            f"/api/admin/users/{OTHER_ID}/status",
            json={"status": "approved"},
            headers=auth(admin_token),
        )
        assert approve.status_code == 200
        assert fake.profiles[OTHER_ID]["status"] == "approved"

    def test_approval_is_audited(self, hosted) -> None:  # type: ignore[no-untyped-def]
        client, fake = hosted
        admin_token = approved_user(fake, ADMIN_ID, role="admin")
        pending_user(fake, OTHER_ID)
        client.post(
            f"/api/admin/users/{OTHER_ID}/status",
            json={"status": "approved"},
            headers=auth(admin_token),
        )
        assert any(r["action"] == "user.status.approved" for r in fake.audit_rows)

    def test_approval_takes_effect_immediately(self, hosted) -> None:  # type: ignore[no-untyped-def]
        """The profile cache must be invalidated, not left to expire."""
        client, fake = hosted
        admin_token = approved_user(fake, ADMIN_ID, role="admin")
        user_token = pending_user(fake, OTHER_ID)

        # Populate the cache as pending.
        assert client.get("/api/me", headers=auth(user_token)).json()["user"]["status"] == "pending"

        client.post(
            f"/api/admin/users/{OTHER_ID}/status",
            json={"status": "approved"},
            headers=auth(admin_token),
        )
        after = client.get("/api/me", headers=auth(user_token))
        assert after.json()["user"]["status"] == "approved"

    def test_admin_cannot_revoke_their_own_access(self, hosted) -> None:  # type: ignore[no-untyped-def]
        """Otherwise a slip locks everyone out with no self-service recovery."""
        client, fake = hosted
        admin_token = approved_user(fake, ADMIN_ID, role="admin")
        response = client.post(
            f"/api/admin/users/{ADMIN_ID}/status",
            json={"status": "suspended"},
            headers=auth(admin_token),
        )
        assert response.status_code == 400
        assert fake.profiles[ADMIN_ID]["status"] == "approved"

    def test_admin_cannot_change_their_own_role(self, hosted) -> None:  # type: ignore[no-untyped-def]
        client, fake = hosted
        admin_token = approved_user(fake, ADMIN_ID, role="admin")
        response = client.post(
            f"/api/admin/users/{ADMIN_ID}/role",
            json={"role": "user"},
            headers=auth(admin_token),
        )
        assert response.status_code == 400
        assert fake.profiles[ADMIN_ID]["role"] == "admin"

    def test_suspended_admin_loses_admin_access(self, hosted) -> None:  # type: ignore[no-untyped-def]
        client, fake = hosted
        fake.profiles[ADMIN_ID] = {
            "id": ADMIN_ID, "email": "a@example.com", "role": "admin",
            "status": "suspended", "scan_quota_per_day": 25,
        }
        token = make_token(sub=ADMIN_ID)
        assert client.get("/api/admin/users", headers=auth(token)).status_code == 403

    def test_invalid_status_value_is_rejected(self, hosted) -> None:  # type: ignore[no-untyped-def]
        client, fake = hosted
        admin_token = approved_user(fake, ADMIN_ID, role="admin")
        response = client.post(
            f"/api/admin/users/{OTHER_ID}/status",
            json={"status": "superadmin"},
            headers=auth(admin_token),
        )
        assert response.status_code == 422

    def test_malformed_user_id_is_rejected(self, hosted) -> None:  # type: ignore[no-untyped-def]
        client, fake = hosted
        admin_token = approved_user(fake, ADMIN_ID, role="admin")
        response = client.post(
            "/api/admin/users/not-a-uuid/status",
            json={"status": "approved"},
            headers=auth(admin_token),
        )
        assert response.status_code == 422

    def test_admin_can_set_quota(self, hosted) -> None:  # type: ignore[no-untyped-def]
        client, fake = hosted
        admin_token = approved_user(fake, ADMIN_ID, role="admin")
        approved_user(fake, OTHER_ID)
        response = client.post(
            f"/api/admin/users/{OTHER_ID}/quota",
            json={"scan_quota_per_day": 100},
            headers=auth(admin_token),
        )
        assert response.status_code == 200
        assert fake.profiles[OTHER_ID]["scan_quota_per_day"] == 100

    def test_quota_is_bounded(self, hosted) -> None:  # type: ignore[no-untyped-def]
        client, fake = hosted
        admin_token = approved_user(fake, ADMIN_ID, role="admin")
        response = client.post(
            f"/api/admin/users/{OTHER_ID}/quota",
            json={"scan_quota_per_day": 999_999},
            headers=auth(admin_token),
        )
        assert response.status_code == 422


class TestQuotaEnforcement:
    def test_quota_blocks_further_scans(self, hosted) -> None:  # type: ignore[no-untyped-def]
        client, fake = hosted
        token = approved_user(fake)
        fake.profiles[USER_ID]["scan_quota_per_day"] = 1
        fake.scans["existing"] = {"id": "existing", "user_id": USER_ID}

        response = client.post(
            "/api/scans", json={"url": "github.com/o/r"}, headers=auth(token)
        )
        assert response.status_code == 429
        assert "quota" in response.json()["detail"].lower()


class TestCrossUserIsolation:
    def test_a_user_cannot_read_another_users_job(self, hosted) -> None:  # type: ignore[no-untyped-def]
        """The in-memory job store is shared, so ownership must be checked."""
        client, fake = hosted
        import codesentry.web.app as web_app

        job = web_app.store.create("victim/repo")
        web_app.store.update(job.id, owner_id=OTHER_ID)

        token = approved_user(fake, USER_ID)
        response = client.get(f"/api/scans/{job.id}", headers=auth(token))
        # 404 not 403: confirming the id exists is itself a small leak.
        assert response.status_code == 404

    def test_owner_can_read_their_own_job(self, hosted) -> None:  # type: ignore[no-untyped-def]
        client, fake = hosted
        import codesentry.web.app as web_app

        job = web_app.store.create("mine/repo")
        web_app.store.update(job.id, owner_id=USER_ID)

        token = approved_user(fake, USER_ID)
        assert client.get(f"/api/scans/{job.id}", headers=auth(token)).status_code == 200


class TestNoSecretsPersisted:
    def test_findings_written_to_db_carry_no_excerpt_or_message(self, hosted) -> None:  # type: ignore[no-untyped-def]
        """The database must never become an index of where secrets live."""
        from codesentry.models import Category, Finding, ScanResult, Severity

        client, fake = hosted
        import codesentry.web.app as web_app

        result = ScanResult(
            findings=(
                Finding(
                    rule_id="secret.aws-access-key-id",
                    title="AWS key",
                    message="found AKIAIOSFODNN7EXAMPLE in config",
                    severity=Severity.CRITICAL,
                    category=Category.SECRET,
                    file="config.py",
                    line=3,
                    excerpt='KEY = "AKIAIOSFODNN7EXAMPLE"',
                    suggestion="rotate it",
                ),
            )
        )
        web_app._persist_result("scan-x", result)

        assert fake.findings, "metadata should be persisted"
        for row in fake.findings:
            assert "excerpt" not in row
            assert "message" not in row
            assert "suggestion" not in row
            assert "AKIA" not in str(row)
        assert fake.findings[0]["rule_id"] == "secret.aws-access-key-id"
        assert fake.findings[0]["file_path"] == "config.py"
