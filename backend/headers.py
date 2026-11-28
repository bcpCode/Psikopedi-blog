"""Security headers on every response, and the Origin check for state-changing API calls."""

from urllib.parse import urlsplit

from starlette.middleware.base import BaseHTTPMiddleware
from starlette.middleware.gzip import GZipMiddleware
from starlette.responses import JSONResponse, RedirectResponse

# Everything the site needs comes from this origin: fonts, scripts and images
# (uploads are re-encoded and served from /media). Inline styles stay allowed for
# category colors in style attributes; scripts never run inline. YouTube is
# framed only after a reader clicks a video (youtube-nocookie.com).
SITE_CSP = "; ".join(
    [
        "default-src 'self'",
        "script-src 'self'",
        "style-src 'self' 'unsafe-inline'",
        "font-src 'self'",
        "img-src 'self' data:",
        "connect-src 'self'",
        "frame-src 'self' https://www.youtube-nocookie.com",  # 'self': the panel's preview iframe
        "object-src 'none'",
        "base-uri 'self'",
        "form-action 'self'",
        # Public pages may be framed by this site only: the panel's preview shows them in an iframe.
        "frame-ancestors 'self'",
    ]
)
# The panel itself is never framed (clickjacking).
PANEL_CSP = SITE_CSP.replace("frame-ancestors 'self'", "frame-ancestors 'none'")


def site_csp(bot_check_origin: str | None = None) -> str:
    """The site policy, plus the bot-check provider (Cloudflare Turnstile) when comments use it.

    Its script is loaded only when a reader starts writing a comment.
    """
    if not bot_check_origin:
        return SITE_CSP
    return SITE_CSP.replace("script-src 'self'", f"script-src 'self' {bot_check_origin}").replace(
        "frame-src 'self'", f"frame-src 'self' {bot_check_origin}"
    )


# Swagger UI and ReDoc ship an inline bootstrap script, so they get a looser policy.
DOCS_PATHS = ("/docs", "/redoc")
DOCS_CSP = "; ".join(
    [
        "default-src 'self'",
        "script-src 'self' 'unsafe-inline' https://cdn.jsdelivr.net",
        "style-src 'self' 'unsafe-inline' https://cdn.jsdelivr.net",
        "img-src 'self' https: data:",
        "connect-src 'self'",
        "frame-ancestors 'none'",
    ]
)

STATIC_HEADERS = {
    "X-Content-Type-Options": "nosniff",
    "Referrer-Policy": "strict-origin-when-cross-origin",
    "Permissions-Policy": "camera=(), microphone=(), geolocation=()",
    "Cross-Origin-Opener-Policy": "same-origin",
}


class OriginCheckMiddleware(BaseHTTPMiddleware):
    """Refuse state-changing API requests sent by another site.

    Browsers attach Origin (and Sec-Fetch-Site) to cross-site POSTs, so a page
    elsewhere cannot make a signed-in browser change anything here, nor sign it
    in to an account of the attacker's choosing (login CSRF). Requests without
    these headers come from non-browser clients and still need the CSRF token
    when they use a session.
    """

    UNSAFE = frozenset({"POST", "PUT", "PATCH", "DELETE"})

    def __init__(self, app, allowed_origin: str):
        super().__init__(app)
        self.allowed_origin = allowed_origin

    async def dispatch(self, request, call_next):
        if request.method in self.UNSAFE and request.url.path.startswith("/api/"):
            origin = request.headers.get("origin")
            fetch_site = request.headers.get("sec-fetch-site")
            if (origin is not None and origin != self.allowed_origin) or fetch_site == "cross-site":
                return JSONResponse(
                    {"detail": {"code": "bad_origin", "message": "İstek başka bir siteden geldi."}}, status_code=403
                )
        return await call_next(request)


class SecurityHeadersMiddleware(BaseHTTPMiddleware):
    def __init__(self, app, hsts: bool = False, site_policy: str = SITE_CSP, noindex: bool = False):
        super().__init__(app)
        self.hsts = hsts
        self.site_policy = site_policy
        self.noindex = noindex  # staging: never in search results, whatever links to it

    async def dispatch(self, request, call_next):
        response = await call_next(request)
        for name, value in STATIC_HEADERS.items():
            response.headers.setdefault(name, value)
        path = request.url.path
        private = path.startswith(("/panel", "/api/")) or path.startswith(DOCS_PATHS)
        csp = DOCS_CSP if path.startswith(DOCS_PATHS) else PANEL_CSP if private else self.site_policy
        response.headers.setdefault("Content-Security-Policy", csp)
        response.headers.setdefault("X-Frame-Options", "DENY" if private else "SAMEORIGIN")
        if self.noindex:
            response.headers["X-Robots-Tag"] = "noindex, nofollow"
        if self.hsts:
            response.headers.setdefault("Strict-Transport-Security", "max-age=31536000; includeSubDomains")
        return response


class SiteGZipMiddleware(GZipMiddleware):
    """Compress pages and static files, but not the API.

    API responses carry CSRF tokens and session details next to text a request
    can influence, the setting where compression leaks secrets (BREACH). Public
    pages carry no secrets.
    """

    async def __call__(self, scope, receive, send):
        if scope["type"] == "http" and scope["path"].startswith("/api/"):
            await self.app(scope, receive, send)
            return
        await super().__call__(scope, receive, send)


class CanonicalHostMiddleware:
    """Deployed sites answer on one address only: other hosts (www.) and plain http get a 301 there.

    The reverse proxy (H10) may do the same; this keeps it true behind any proxy.
    The health check is exempt: it is called on the container's own address.
    """

    def __init__(self, app, base_url: str):
        self.app = app
        parts = urlsplit(base_url)
        self.base = base_url.rstrip("/")
        self.scheme, self.host = parts.scheme, parts.netloc.lower()

    async def __call__(self, scope, receive, send):
        if scope["type"] == "http" and scope["path"] != "/api/health":
            headers = dict(scope["headers"])
            host = headers.get(b"host", b"").decode("latin-1").lower()
            if host != self.host or scope.get("scheme") != self.scheme:
                query = scope.get("query_string", b"").decode("latin-1")
                target = self.base + scope.get("raw_path", scope["path"].encode()).decode("latin-1")
                target += f"?{query}" if query else ""
                code = 301 if scope["method"] in ("GET", "HEAD") else 308
                await RedirectResponse(target, status_code=code)(scope, receive, send)
                return
        await self.app(scope, receive, send)
