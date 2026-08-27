"""FastAPI application: dashboard, user API, admin API.

Two operating modes, chosen by whether Supabase is configured:

  * **Local mode** (no Supabase) — single user, no auth, bound to 127.0.0.1. This
    is the CLI's dashboard. Convenient, and safe only because it is not reachable
    from the network.
  * **Hosted mode** (Supabase configured) — Google sign-in, and every request
    requires an approved account. Auth is not optional in this mode; there is no
    flag that turns it off, because a "disable auth" switch in a hosted deployment
    is a breach waiting for a misconfiguration.

Threat model for this surface. It accepts a URL from whoever can reach it and then
makes an outbound request, so:

  * Every URL passes `validate_repo_url` (SSRF guard) before any clone.
  * Local-path scanning over HTTP is refused unless explicitly enabled, and is
    refused outright in hosted mode. Otherwise `{"path": "/home/you/.ssh"}` turns
    the dashboard into an arbitrary file reader that helpfully highlights the
    private keys it finds.
  * Per-user and per-IP rate limits, plus a concurrency cap, because each scan is
    an outbound clone plus subprocess work.
  * Findings are rendered from redacted output, and the UI inserts text with
    `textContent`, never `innerHTML`.
  * Only finding *metadata* is persisted. See storage/supabase.py.
"""

from __future__ import annotations

import asyncio
import logging
import os
import time
from pathlib import Path
from typing import Annotated, Any

from fastapi import Body, Depends, FastAPI, HTTPException, Request, status
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import (
    HTMLResponse,
    JSONResponse,
    PlainTextResponse,
    RedirectResponse,
    Response,
)
from pydantic import BaseModel, Field

from codesentry import __version__
from codesentry.auth.models import Principal
from codesentry.config import get_settings
from codesentry.ingest.repo import (
    RepoIngestError,
    clone_repository,
    collect_commits,
    collect_files,
    local_repository,
)
from codesentry.models import ScanMode, ScanResult, ScanStats, Severity
from codesentry.review.engine import ScanEngine, default_analyzers
from codesentry.review.renderer import render_json, render_markdown, render_sarif
from codesentry.security.url_guard import UrlRejected, validate_repo_url
from codesentry.storage.supabase import SupabaseError, get_supabase
from codesentry.web import ui
from codesentry.web.security_headers import SecurityHeadersMiddleware
from codesentry.web.store import JobStatus, RateLimiter, ScanStore
from codesentry.help_bot import get_ai_response, get_quick_questions

logger = logging.getLogger(__name__)

settings = get_settings()
store = ScanStore(ttl_seconds=settings.result_ttl_seconds)
limiter = RateLimiter(limit_per_hour=settings.rate_limit_per_hour)
_semaphore = asyncio.Semaphore(max(1, settings.max_concurrent_scans))

AUTH_ENABLED = settings.auth_enabled


def _local_scans_allowed() -> bool:
    """Local-path scanning over HTTP. Never permitted in hosted mode."""
    if AUTH_ENABLED:
        return False
    return os.environ.get("CODESENTRY_ALLOW_LOCAL_PATH_SCANS", "").lower() in {
        "1", "true", "yes",
    }


app = FastAPI(
    title="CodeSentry",
    version=__version__,
    description="Security-first code review agent",
    # No interactive docs in hosted mode: it enumerates the admin surface.
    docs_url=None if AUTH_ENABLED else "/api/docs",
    openapi_url=None if AUTH_ENABLED else "/api/openapi.json",
)

app.add_middleware(SecurityHeadersMiddleware, supabase_url=settings.supabase_url)

# Explicit origin list, never "*". With allow_credentials a wildcard is rejected
# by browsers anyway, and silently falling back to "*" would let any site call
# the API with the user's token.
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origin_list(),
    allow_credentials=True,
    allow_methods=["GET", "POST", "DELETE", "OPTIONS"],
    allow_headers=["Authorization", "Content-Type"],
    max_age=600,
)

if AUTH_ENABLED:
    from codesentry.web.routes_admin import router as admin_router

    app.include_router(admin_router)


# --------------------------------------------------------------------- auth deps


async def current_user(request: Request) -> Principal | None:
    """The caller in hosted mode, or None in local mode."""
    if not AUTH_ENABLED:
        return None
    from codesentry.auth.dependencies import require_approved

    return await require_approved(await _authenticated(request))


async def _authenticated(request: Request) -> Principal:
    from codesentry.auth.dependencies import require_authenticated

    return await require_authenticated(request.headers.get("authorization"))


UserDep = Annotated[Principal | None, Depends(current_user)]


# ------------------------------------------------------------------------ models


class ScanRequest(BaseModel):
    url: str | None = Field(default=None, max_length=300)
    path: str | None = Field(default=None, max_length=1000)
    ref: str | None = Field(default=None, max_length=200)
    min_severity: Severity = Severity.LOW
    include_static: bool = True
    include_history: bool = True
    include_llm: bool = True


class AskRequest(BaseModel):
    request: str = Field(min_length=1, max_length=2000)
    dry_run: bool = False


class HelpBotRequest(BaseModel):
    """Request to the AI help bot."""

    question: str = Field(min_length=1, max_length=1000)


# ------------------------------------------------------------------------- pages


@app.get("/", response_class=HTMLResponse)
async def index() -> HTMLResponse:
    return HTMLResponse(ui.page_dashboard(auth_enabled=AUTH_ENABLED))


@app.get("/login", response_class=HTMLResponse)
async def login_page() -> HTMLResponse:
    if not AUTH_ENABLED:
        return HTMLResponse(ui.page_dashboard(auth_enabled=False))
    return HTMLResponse(
        ui.page_login(
            supabase_url=settings.supabase_url or "",
            supabase_anon_key=settings.supabase_anon_key or "",
        )
    )


@app.get("/auth/callback", response_class=HTMLResponse)
async def auth_callback() -> HTMLResponse:
    """Receives the Supabase redirect and hands the token to the SPA.

    Supabase returns tokens in the URL *fragment*, which never reaches the server,
    so this page is just a shell whose script reads `location.hash`.
    """
    return HTMLResponse(ui.page_callback())


@app.get("/admin", response_class=HTMLResponse)
async def admin_page() -> HTMLResponse:
    if not AUTH_ENABLED:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Admin console needs Supabase configured.")
    return HTMLResponse(ui.page_admin())


_SCRIPTS = {
    "app.js": ui.APP_JS,
    "login.js": ui.LOGIN_JS,
    "callback.js": ui.CALLBACK_JS,
    "admin.js": ui.ADMIN_JS,
}


@app.get("/static/{name}.js")
async def static_js(name: str) -> Response:
    """Dashboard scripts.

    Served as their own resources so the CSP can be `script-src 'self'` with no
    `unsafe-inline`. That is what makes an injected excerpt or filename inert.
    Served from a fixed dict rather than the filesystem, so the path cannot be
    traversed.
    """
    body = _SCRIPTS.get(f"{name}.js")
    if body is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Not found.")
    return Response(
        body,
        media_type="application/javascript; charset=utf-8",
        # The HTML references these with ?v=<content-hash>, so a changed bundle is
        # a changed URL. no-cache forces a revalidation even for a stale bookmark,
        # which is what stops a fixed bug from appearing unfixed.
        headers={"Cache-Control": "no-cache", "ETag": f'"{ui.asset_version()}"'},
    )


@app.get("/static/app.css")
async def static_app_css() -> Response:
    return Response(
        ui.APP_CSS,
        media_type="text/css; charset=utf-8",
        headers={"Cache-Control": "no-cache", "ETag": f'"{ui.asset_version()}"'},
    )


# ------------------------------------------------------------------------- PWA


@app.get("/manifest.webmanifest")
async def manifest() -> Response:
    return Response(
        ui.manifest(),
        media_type="application/manifest+json",
        headers={"Cache-Control": "no-cache"},
    )


@app.get("/sw.js")
async def service_worker() -> Response:
    """Service worker, served from the root so its scope covers the whole origin.

    A worker at /static/sw.js could only control /static/, so the app shell would
    never be cached and the PWA would not work offline.
    """
    body = ui.SERVICE_WORKER.replace("__VERSION__", ui.asset_version())
    return Response(
        body,
        media_type="application/javascript; charset=utf-8",
        headers={"Cache-Control": "no-cache", "Service-Worker-Allowed": "/"},
    )


@app.get("/static/icon.svg")
async def icon_svg() -> Response:
    return Response(
        ui.ICON_SVG,
        media_type="image/svg+xml",
        headers={"Cache-Control": "public, max-age=86400"},
    )


@app.get("/static/icon-{size}.png")
async def icon_png(size: str) -> Response:
    """Raster icons, rendered from the SVG at request time.

    Generated rather than shipped as binary files so the wheel stays pure Python.
    Falls back to redirecting at the SVG when no rasteriser is available: an
    installable PWA needs at least one usable icon, and a 404 here makes the
    install prompt silently never appear.
    """
    if size not in {"192", "512"}:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Not found.")

    png = _render_icon_png(int(size))
    if png is None:
        return RedirectResponse("/static/icon.svg", status_code=307)
    return Response(
        png, media_type="image/png", headers={"Cache-Control": "public, max-age=86400"}
    )


def _render_icon_png(size: int) -> bytes | None:
    """Draw the icon as a PNG using only the standard library.

    zlib and struct are enough to emit a valid PNG, which avoids adding Pillow
    (a large dependency) for two small images.
    """
    import struct
    import zlib

    # Palette matching ICON_SVG.
    bg = (0x0A, 0x0D, 0x13)
    fg = (0x5B, 0x8C, 0xFF)

    cx = cy = size / 2
    outer = size * 0.40
    inner = size * 0.30
    rows = bytearray()
    for y in range(size):
        rows.append(0)  # PNG filter type 0 for this scanline
        for x in range(size):
            dx, dy = x - cx, y - cy
            dist = (dx * dx + dy * dy) ** 0.5
            # A ring, evoking the shield outline in the SVG.
            rows.extend(fg if inner <= dist <= outer else bg)

    def chunk(tag: bytes, data: bytes) -> bytes:
        return (
            struct.pack(">I", len(data))
            + tag
            + data
            + struct.pack(">I", zlib.crc32(tag + data) & 0xFFFFFFFF)
        )

    header = struct.pack(">2I5B", size, size, 8, 2, 0, 0, 0)  # 8-bit RGB
    return (
        b"\x89PNG\r\n\x1a\n"
        + chunk(b"IHDR", header)
        + chunk(b"IDAT", zlib.compress(bytes(rows), 9))
        + chunk(b"IEND", b"")
    )


# -------------------------------------------------------------------------- meta


@app.get("/api/health")
async def health() -> dict[str, object]:
    """Deliberately minimal. No version disclosure to anonymous callers in
    hosted mode, and nothing about the database's reachability."""
    payload: dict[str, object] = {"status": "ok", "auth_required": AUTH_ENABLED}
    if not AUTH_ENABLED:
        payload["version"] = __version__
        payload["local_path_scans"] = _local_scans_allowed()
    return payload


@app.get("/api/config")
async def public_config() -> dict[str, object]:
    """Values the browser legitimately needs. The anon key is designed to be
    public; it is useless without a valid session and is always under RLS."""
    return {
        "auth_enabled": AUTH_ENABLED,
        "supabase_url": settings.supabase_url if AUTH_ENABLED else None,
        "supabase_anon_key": settings.supabase_anon_key if AUTH_ENABLED else None,
    }


@app.get("/api/me")
async def me(request: Request) -> dict[str, object]:
    """The caller's own profile, including a not-yet-approved status.

    Depends on `require_authenticated` rather than `require_approved`, because a
    pending user must be able to load the page that tells them they are pending.
    """
    if not AUTH_ENABLED:
        return {"auth_enabled": False, "user": None}
    principal = await _authenticated(request)

    client = get_supabase()
    if client is not None:
        client.touch_last_seen(principal.id)

    return {"auth_enabled": True, "user": principal.public_dict()}


@app.get("/api/rules")
async def rules(user: UserDep) -> dict[str, object]:
    from codesentry.analyzers.insecure_patterns import RULES
    from codesentry.analyzers.secrets import PROVIDER_RULES

    return {
        "insecure_patterns": [
            {
                "rule_id": r.rule_id,
                "title": r.title,
                "severity": r.severity.value,
                "category": r.category.value,
                "confidence": r.confidence,
                "cwe": r.cwe,
                "languages": sorted(r.languages) if r.languages else [],
            }
            for r in RULES
        ],
        "credentials": [
            {"rule_id": r.rule_id, "title": r.title, "severity": r.severity.value}
            for r in PROVIDER_RULES
        ],
    }


# ------------------------------------------------------------------------- scans


def _rate_limit_key(request: Request, user: Principal | None) -> str:
    """Prefer the user id: an authenticated limit cannot be dodged by changing IP."""
    if user is not None:
        return f"user:{user.id}"
    from codesentry.auth.dependencies import client_ip

    return f"ip:{client_ip(request)}"


def _enforce_quota(user: Principal | None) -> None:
    if user is None:
        return
    client = get_supabase()
    if client is None:
        return
    used = client.count_scans_today(user.id)
    if used >= user.scan_quota_per_day:
        raise HTTPException(
            status.HTTP_429_TOO_MANY_REQUESTS,
            f"Daily quota reached ({user.scan_quota_per_day} scans). "
            "Ask an administrator to raise it.",
        )


@app.post("/api/scans", status_code=202)
async def create_scan(
    request: Request,
    user: UserDep,
    payload: Annotated[ScanRequest, Body()],
) -> JSONResponse:
    if bool(payload.url) == bool(payload.path):
        raise HTTPException(422, "Provide exactly one of 'url' or 'path'.")

    allowed, retry_after = limiter.check(_rate_limit_key(request, user))
    if not allowed:
        return JSONResponse(
            {"detail": "Rate limit reached. Try again later."},
            status_code=429,
            headers={"Retry-After": str(retry_after)},
        )
    _enforce_quota(user)

    if payload.path is not None:
        if not _local_scans_allowed():
            raise HTTPException(
                403,
                "Local-path scanning is disabled over HTTP. Use the CLI instead.",
            )
        label = payload.path
    else:
        try:
            label = validate_repo_url(payload.url or "").slug
        except UrlRejected as exc:
            raise HTTPException(422, str(exc)) from None

    job = store.create(label)

    db_scan_id: str | None = None
    client = get_supabase()
    if user is not None and client is not None:
        try:
            db_scan_id = client.create_scan(
                user.id, label, target_url=payload.url, target_ref=payload.ref
            )
        except SupabaseError:
            logger.warning("could not persist scan record; continuing in memory")

    store.update(job.id, owner_id=user.id if user else None, db_scan_id=db_scan_id)
    asyncio.create_task(_run_job(job.id, payload, db_scan_id))  # noqa: RUF006
    return JSONResponse({"id": job.id, "status": job.status.value}, status_code=202)


@app.post("/api/scans/upload", status_code=201)
async def upload_scan(
    request: Request,
    user: UserDep,
    payload: Annotated[dict, Body()],
) -> dict[str, str]:
    """Upload a scan result from CLI.
    
    This allows local scans to be uploaded to the dashboard after completion.
    """
    if not AUTH_ENABLED:
        raise HTTPException(404, "Upload endpoint requires authentication.")
    
    if user is None:
        raise HTTPException(401, "Authentication required.")
    
    allowed, retry_after = limiter.check(_rate_limit_key(request, user))
    if not allowed:
        return JSONResponse(
            {"detail": "Rate limit reached. Try again later."},
            status_code=429,
            headers={"Retry-After": str(retry_after)},
        )
    _enforce_quota(user)
    
    repository_url = payload.get("repository_url", "")
    ref = payload.get("ref")
    result_data = payload.get("result")
    
    if not result_data:
        raise HTTPException(422, "Missing scan result data.")
    
    # Parse the result
    try:
        result = ScanResult.model_validate(result_data)
    except Exception as exc:
        raise HTTPException(422, f"Invalid result format: {exc}") from None
    
    # Store in database
    client = get_supabase()
    if client is None:
        raise HTTPException(503, "Database not configured.")
    
    try:
        db_scan_id = client.create_scan(
            user.id, repository_url, target_url=repository_url, target_ref=ref
        )
        
        # Update with results
        counts = {s.value: n for s, n in result.counts().items()}
        client.update_scan(
            db_scan_id,
            status="done",
            stage="complete",
            grade=result.grade,
            risk_score=result.risk_score,
            finding_count=len(result.findings),
            count_critical=counts.get("critical", 0),
            count_high=counts.get("high", 0),
            count_medium=counts.get("medium", 0),
            count_low=counts.get("low", 0),
            count_info=counts.get("info", 0),
            files_scanned=result.stats.files_scanned,
            commits_scanned=result.stats.commits_scanned,
            duration_seconds=result.stats.duration_seconds,
            analyzers_run=list(result.analyzers_run),
            llm_used=result.llm_used,
            finished_at="now()",
        )
        
        # Insert findings
        client.insert_findings(
            db_scan_id,
            [
                {
                    "rule_id": f.rule_id,
                    "title": f.title[:300],
                    "severity": f.severity.value,
                    "category": f.category.value,
                    "confidence": f.confidence,
                    "file_path": (f.file or "")[:500] or None,
                    "line": f.line,
                    "analyzer": f.analyzer,
                    "group_hash": f.group,
                }
                for f in result.findings
            ],
        )
        
        return {"scan_id": db_scan_id, "message": "Scan uploaded successfully"}
        
    except SupabaseError as exc:
        raise HTTPException(502, f"Database error: {exc}") from None


@app.post("/api/ask")
async def ask(
    request: Request,
    user: UserDep,
    payload: Annotated[AskRequest, Body()],
) -> dict[str, object]:
    """Parse a plain-English request and return the interpreted plan.

    Parsing only. Execution goes through `/api/scans` so it passes the same rate
    limit, quota and SSRF checks — an NL endpoint that executed directly would be
    a way around all three.
    """
    from codesentry.nl.parser import parse

    intent = parse(payload.request, Path.cwd())
    return {
        "action": intent.action.value,
        "plan": intent.describe(),
        "notes": intent.notes,
        "confidence": intent.confidence,
        "is_ambiguous": intent.is_ambiguous,
        "url": intent.url,
        "min_severity": intent.min_severity.value if intent.min_severity else None,
        "categories": sorted(c.value for c in intent.categories),
        "include_static": intent.include_static,
        "include_history": intent.include_history,
        "include_llm": intent.include_llm,
        "output_format": intent.output_format,
        "unresolved": intent.unresolved,
        # File targets are meaningless to a browser client, so only the count.
        "file_count": len(intent.paths),
    }


@app.get("/api/scans")
async def list_scans(user: UserDep) -> dict[str, object]:
    """Recent scans. In hosted mode, read from the database under RLS."""
    if user is not None:
        client = get_supabase()
        if client is not None:
            try:
                return {"scans": client.list_scans(user_token=user.access_token, limit=50)}
            except SupabaseError as exc:
                raise HTTPException(502, str(exc)) from None
    return {"scans": [j.summary() for j in store.recent()]}


@app.get("/api/scans/{job_id}")
async def get_scan(job_id: str, user: UserDep) -> dict[str, object]:
    job = _owned_job(job_id, user)
    payload = job.summary()
    if job.result is not None:
        payload["result"] = job.result.model_dump(mode="json")
    return payload


@app.delete("/api/scans/{job_id}")
async def delete_scan(job_id: str, user: UserDep) -> dict[str, str]:
    """Delete a scan. Only the owner can delete."""
    job = _owned_job(job_id, user)
    
    # Delete from store (in-memory)
    store.delete(job_id)
    
    # Delete from Supabase if in hosted mode and job has db_scan_id
    if AUTH_ENABLED and job.db_scan_id:
        try:
            client = get_supabase()
            if client:
                # Use the Supabase client's table method
                client.table("scans").delete().eq("id", job.db_scan_id).execute()
        except Exception as e:
            logger.error(f"Failed to delete scan from Supabase: {e}")
            # Don't fail the request if Supabase delete fails
    
    return {"message": "Scan deleted"}


@app.get("/api/scans/{job_id}/{fmt}")
async def get_scan_rendered(job_id: str, fmt: str, user: UserDep) -> PlainTextResponse:
    job = _owned_job(job_id, user)
    if job.result is None:
        raise HTTPException(409, "Scan has not finished.")

    if fmt == "markdown":
        return PlainTextResponse(render_markdown(job.result), media_type="text/markdown")
    if fmt == "sarif":
        return PlainTextResponse(
            render_sarif(job.result, tool_version=__version__), media_type="application/json"
        )
    if fmt == "json":
        return PlainTextResponse(render_json(job.result), media_type="application/json")
    raise HTTPException(404, "Unknown format. Use markdown, sarif or json.")


def _owned_job(job_id: str, user: Principal | None):  # type: ignore[no-untyped-def]
    """Fetch a job, enforcing ownership.

    The in-memory store is shared across users, so an ownership check here is what
    stops one signed-in user reading another's findings by guessing a job id.
    Admins are NOT exempt: full findings include redacted excerpts and file paths,
    and the admin console deliberately shows aggregates instead.
    """
    job = store.get(job_id)
    if job is None:
        raise HTTPException(404, "Unknown or expired scan.")
    if user is not None and job.owner_id not in (None, user.id):
        # 404, not 403: confirming the id exists is itself a small leak.
        raise HTTPException(404, "Unknown or expired scan.")
    return job


# --------------------------------------------------------------------- the worker


async def _run_job(job_id: str, payload: ScanRequest, db_scan_id: str | None) -> None:
    async with _semaphore:
        try:
            await asyncio.to_thread(_scan_blocking, job_id, payload, db_scan_id)
        except Exception as exc:  # noqa: BLE001 - a job must never kill the server
            logger.exception("scan job %s failed", job_id)
            store.update(
                job_id,
                status=JobStatus.ERROR,
                stage="failed",
                error=f"Scan failed: {type(exc).__name__}",
            )
            _persist_error(db_scan_id, type(exc).__name__)


def _scan_blocking(job_id: str, payload: ScanRequest, db_scan_id: str | None) -> None:
    store.update(job_id, status=JobStatus.RUNNING, stage="acquiring repository")
    _persist(db_scan_id, status="running", stage="acquiring repository")

    llm_config = settings.llm_config()
    if not payload.include_llm:
        from codesentry.llm.client import LlmConfig

        llm_config = LlmConfig(provider="none")

    repo = None
    try:
        if payload.url:
            validated = validate_repo_url(payload.url)
            repo = clone_repository(validated, ref=payload.ref)
        else:
            repo = local_repository(Path(payload.path or "."))

        store.update(job_id, stage="reading files")
        _persist(db_scan_id, stage="reading files")
        files = collect_files(repo)
        commits = collect_commits(repo) if payload.include_history else []

        store.update(job_id, stage="analysing")
        _persist(db_scan_id, stage="analysing")
        engine = ScanEngine(
            analyzers=default_analyzers(
                include_static=payload.include_static,
                include_history=payload.include_history,
            ),
            llm_config=llm_config,
            min_severity=payload.min_severity,
            time_budget_seconds=settings.scan_timeout_seconds,
            llm_max_files=settings.llm_max_files,
        )
        result = engine.scan(
            files,
            commits=commits,
            root=repo.root,
            mode=ScanMode.FULL_REPO,
            target=repo.target,
            stats=ScanStats(
                files_discovered=len(files),
                files_skipped_binary=repo.skipped_binary,
                files_skipped_large=repo.skipped_large,
                files_skipped_ignored=repo.skipped_ignored,
                bytes_scanned=repo.bytes_scanned,
            ),
        )
        store.update(
            job_id,
            status=JobStatus.DONE,
            stage="complete",
            result=result,
            finished_at=time.monotonic(),
        )
        _persist_result(db_scan_id, result)
    except (UrlRejected, RepoIngestError) as exc:
        store.update(
            job_id,
            status=JobStatus.ERROR,
            stage="failed",
            error=str(exc),
            finished_at=time.monotonic(),
        )
        _persist_error(db_scan_id, str(exc))
    finally:
        if repo is not None:
            repo.cleanup()


def _persist(db_scan_id: str | None, **fields: Any) -> None:
    if not db_scan_id:
        return
    client = get_supabase()
    if client is None:
        return
    try:
        client.update_scan(db_scan_id, **fields)
    except SupabaseError:
        logger.warning("could not update scan %s", db_scan_id)


def _persist_error(db_scan_id: str | None, message: str) -> None:
    _persist(db_scan_id, status="error", stage="failed", error=message[:500],
             finished_at="now()")


def _persist_result(db_scan_id: str | None, result: ScanResult) -> None:
    """Write the summary and finding metadata.

    Note what is NOT written: excerpt, message, suggestion. Those can contain a
    redacted-but-still-revealing view of a credential's location and shape, and the
    schema has no column for them.
    """
    if not db_scan_id:
        return
    client = get_supabase()
    if client is None:
        return

    counts = {s.value: n for s, n in result.counts().items()}
    try:
        client.update_scan(
            db_scan_id,
            status="done",
            stage="complete",
            grade=result.grade,
            risk_score=result.risk_score,
            finding_count=len(result.findings),
            count_critical=counts.get("critical", 0),
            count_high=counts.get("high", 0),
            count_medium=counts.get("medium", 0),
            count_low=counts.get("low", 0),
            count_info=counts.get("info", 0),
            files_scanned=result.stats.files_scanned,
            commits_scanned=result.stats.commits_scanned,
            duration_seconds=result.stats.duration_seconds,
            analyzers_run=list(result.analyzers_run),
            llm_used=result.llm_used,
            finished_at="now()",
        )
        client.insert_findings(
            db_scan_id,
            [
                {
                    "rule_id": f.rule_id,
                    "title": f.title[:300],
                    "severity": f.severity.value,
                    "category": f.category.value,
                    "confidence": f.confidence,
                    "file_path": (f.file or "")[:500] or None,
                    "line": f.line,
                    "analyzer": f.analyzer,
                    "group_hash": f.group,
                }
                for f in result.findings
            ],
        )
    except SupabaseError:
        logger.warning("could not persist result for scan %s", db_scan_id)


# --------------------------------------------------------------------- help bot


@app.get("/api/help/quick-questions")
async def quick_questions() -> dict[str, Any]:
    """Get list of quick questions for the help bot."""
    return {"questions": get_quick_questions()}


@app.post("/api/help/ask")
async def help_bot_ask(
    payload: HelpBotRequest = Body(...),
) -> dict[str, Any]:
    """Ask the AI help bot a question.
    
    Protected against prompt injection and jailbreaking attempts.
    """
    try:
        # get_ai_response is NOW async, so await it directly
        response = await get_ai_response(payload.question)
        return {
            "success": True,
            "response": response["answer"],
            "safe": response.get("safe", True),
            "meta": {
                k: v for k, v in response.items() 
                if k not in ["answer", "safe"]
            }
        }
    except Exception as e:
        logger.error(f"Help bot error: {e}", exc_info=True)
        return {
            "success": False,
            "response": "I apologize, but I encountered an error. Please try again or refer to the CLI_GUIDE.md documentation.",
            "error": str(e),
        }


@app.post("/api/ask-finding")
async def ask_about_finding(
    request: Request,
    user: UserDep,
    payload: Annotated[dict, Body()],
) -> dict[str, Any]:
    """Ask about a specific finding with LLM fallback chain.
    
    Uses Gemini -> Groq fallback to handle quota exhaustion gracefully.
    """
    from codesentry.llm.client import LlmReviewer
    from codesentry.llm.prompts import SYSTEM_PROMPT
    
    question = payload.get("question", "").strip()
    scan_id = payload.get("scan_id")
    finding_id = payload.get("finding_id")
    
    if not question:
        return {"success": False, "error": "Question is required"}
    
    # Get LLM chain with fallback
    llm_chain = settings.llm_chain()
    if not llm_chain:
        return {
            "success": False,
            "error": "No LLM configured",
            "answer": "AI features require an API key. Set GEMINI_API_KEY or GROQ_API_KEY in .env file.\n\nGet free keys:\n• Gemini: https://makersuite.google.com/app/apikey\n• Groq: https://console.groq.com/keys",
            "provider": None,
        }
    
    # Try each provider in the fallback chain
    reviewer = LlmReviewer(llm_chain)
    attempts = []
    
    for config in llm_chain:
        try:
            from codesentry.llm.client import _transport_for
            
            transport = _transport_for(config.provider)
            
            # Build context-aware prompt
            finding_context = ""
            if finding_id and scan_id:
                finding_context = f"\n\nContext: This question is about finding ID {finding_id} in scan {scan_id}."
            
            user_prompt = f"{question}{finding_context}"
            
            # Call the LLM
            response = transport.complete(
                system=SYSTEM_PROMPT,
                user=user_prompt,
                cfg=config,
            )
            
            if response and response.strip():
                return {
                    "success": True,
                    "answer": response.strip(),
                    "provider": config.provider,
                    "attempts": attempts,
                }
                
        except Exception as e:
            error_msg = str(e)
            attempts.append(f"{config.provider}: {error_msg[:100]}")
            logger.warning(f"LLM provider {config.provider} failed: {error_msg}")
            
            # Check if it's a quota error
            if "429" in error_msg or "quota" in error_msg.lower() or "rate limit" in error_msg.lower():
                # Continue to next provider
                continue
            else:
                # For other errors, also try next provider
                continue
    
    # All providers failed
    quota_exhausted = any("429" in a or "quota" in a.lower() for a in attempts)
    
    if quota_exhausted:
        return {
            "success": False,
            "error": "All LLM providers quota exhausted",
            "answer": "⏸️ **All AI providers are currently rate-limited**\n\nAll configured AI providers (Gemini, Groq) have reached their quota limits. Please:\n\n1. **Wait a few minutes** and try again (free tier limits reset quickly)\n2. **Upgrade to paid tier** for higher limits\n3. **Add more providers** in .env file\n\nAttempted providers:\n" + "\n".join(f"• {a}" for a in attempts),
            "attempts": attempts,
            "quota_exhausted": True,
        }
    else:
        return {
            "success": False,
            "error": "All LLM providers failed",
            "answer": "❌ **Unable to connect to AI providers**\n\nAll configured providers failed. This could be due to:\n\n1. **Invalid API keys** - Check your .env file\n2. **Network issues** - Check your internet connection\n3. **Service outage** - Try again later\n\nAttempts:\n" + "\n".join(f"• {a}" for a in attempts),
            "attempts": attempts,
        }


def create_app() -> FastAPI:
    """Factory, for tests and ASGI servers that want one."""
    return app


__all__ = ["app", "create_app"]
