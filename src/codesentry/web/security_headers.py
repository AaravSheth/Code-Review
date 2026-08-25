"""Response hardening middleware.

Each header here closes a specific, real attack rather than being box-ticking:

  * **Content-Security-Policy** — the important one. `script-src 'self'` with no
    `unsafe-inline` means an injected `<script>` or an `onerror=` attribute will
    not execute, which is what stops a crafted filename or code excerpt in a scan
    result from becoming stored XSS. That matters more here than in most apps,
    because this service renders attacker-controlled text by design.
    It is only enforceable because the dashboard's JS is served from its own
    route instead of being inlined.
  * **X-Frame-Options / frame-ancestors** — no framing, so the dashboard cannot be
    clickjacked into approving a user.
  * **X-Content-Type-Options: nosniff** — stops a browser from re-interpreting a
    JSON scan report as HTML and executing script inside it.
  * **Referrer-Policy** — scan URLs and ids appear in paths; do not leak them to
    third parties.
  * **HSTS** — only sent over https, and only when explicitly enabled, since
    sending it from a local http dev server would poison the browser's cache for
    localhost.
  * **Cache-Control: no-store** on API responses — scan results are sensitive and
    must not sit in a shared proxy or the browser's disk cache.
"""

from __future__ import annotations

import os

from starlette.middleware.base import BaseHTTPMiddleware
from starlette.requests import Request
from starlette.responses import Response
from starlette.types import ASGIApp

#: 'unsafe-inline' is required for style-src because the dashboard uses a small
#: amount of inline styling for severity colours. Inline *style* cannot execute
#: script, so this is a far weaker concession than script-src would be.
_CSP_DIRECTIVES = (
    "default-src 'none'",
    "script-src 'self'",
    "style-src 'self' 'unsafe-inline'",
    "img-src 'self' data: https://lh3.googleusercontent.com https://avatars.githubusercontent.com",
    "font-src 'self'",
    "form-action 'self'",
    "frame-ancestors 'none'",
    "base-uri 'none'",
    "object-src 'none'",
    # PWA: the manifest and the service worker are same-origin resources. Without
    # these two, default-src 'none' blocks both and the app is not installable.
    "manifest-src 'self'",
    "worker-src 'self'",
)


def _connect_src(supabase_url: str | None) -> str:
    """Allow XHR to ourselves, and to Supabase for the auth handshake."""
    sources = ["'self'"]
    if supabase_url:
        sources.append(supabase_url.rstrip("/"))
    return "connect-src " + " ".join(sources)


class SecurityHeadersMiddleware(BaseHTTPMiddleware):
    def __init__(self, app: ASGIApp, *, supabase_url: str | None = None) -> None:
        super().__init__(app)
        self.supabase_url = supabase_url
        self.hsts_enabled = os.environ.get("CODESENTRY_ENABLE_HSTS", "").lower() in {
            "1", "true", "yes",
        }

    async def dispatch(self, request: Request, call_next):  # type: ignore[no-untyped-def]
        response: Response = await call_next(request)

        directives = [*_CSP_DIRECTIVES, _connect_src(self.supabase_url)]
        response.headers["Content-Security-Policy"] = "; ".join(directives)
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["X-Frame-Options"] = "DENY"
        response.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"
        response.headers["Cross-Origin-Opener-Policy"] = "same-origin"
        response.headers["Cross-Origin-Resource-Policy"] = "same-origin"
        response.headers["Permissions-Policy"] = (
            "geolocation=(), microphone=(), camera=(), payment=(), usb=()"
        )
        # Legacy header, but harmless and still honoured by some proxies.
        response.headers["X-Permitted-Cross-Domain-Policies"] = "none"

        if self.hsts_enabled and request.url.scheme == "https":
            response.headers["Strict-Transport-Security"] = (
                "max-age=31536000; includeSubDomains"
            )

        # Never cache anything from the API. Findings are sensitive.
        if request.url.path.startswith("/api/"):
            response.headers["Cache-Control"] = "no-store, no-cache, must-revalidate, private"
            response.headers["Pragma"] = "no-cache"

        # Do not advertise the stack. Starlette's MutableHeaders has no .pop(),
        # and deleting an absent key raises, so check first.
        for header in ("server", "x-powered-by"):
            if header in response.headers:
                del response.headers[header]
        return response
