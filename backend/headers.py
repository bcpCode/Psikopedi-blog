"""Security headers on every response, and the Origin check for state-changing API calls."""

import secrets
from urllib.parse import urlsplit

from starlette.middleware.base import BaseHTTPMiddleware
from starlette.middleware.gzip import GZipMiddleware
from starlette.responses import JSONResponse, PlainTextResponse, RedirectResponse

NONCE_PLACEHOLDER = "{nonce}"
REPORT_PATH = "/api/csp-report"

# Everything the site needs comes from this origin: fonts, scripts and images
# (uploads are re-encoded and served from /media). Nothing inline runs or styles
# the page: the one <style> element (category colors, base.html) carries the
# per-response nonce, and style attributes are refused. JavaScript changes styles
# through the CSSOM (element.style), which CSP does not restrict. YouTube is
# framed only after a reader clicks a video (youtube-nocookie.com).
SITE_CSP = "; ".join(
    [
        "default-src 'self'",
        "script-src 'self'",
        f"style-src 'self' 'nonce-{NONCE_PLACEHOLDER}'",
        "font-src 'self'",
        "img-src 'self' data:",
        "connect-src 'self'",
        "frame-src 'self' https://www.youtube-nocookie.com",  # 'self': the panel's preview iframe
        "object-src 'none'",
        "base-uri 'self'",
        "form-action 'self'",
        # Public pages may be framed by this site only: the panel's preview shows them in an iframe.
        "frame-ancestors 'self'",
        # Violations are reported here (report-uri for Firefox, report-to for Chromium).
        f"report-uri {REPORT_PATH}",
        "report-to csp",
    ]
)
# The panel itself is never framed (clickjacking).
PANEL_CSP = SITE_CSP.replace("frame-ancestors 'self'", "frame-ancestors 'none'")


def site_csp(bot_check_origin: str | None = None, upgrade_insecure: bool = False) -> str:
    """The site policy, plus the bot-check provider (Cloudflare Turnstile) when comments use it.

    Its script is loaded only when a reader starts writing a comment. Over HTTPS
    the policy also upgrades any stray http:// subresource.
    """
    policy = SITE_CSP
    if bot_check_origin:
        policy = policy.replace("script-src 'self'", f"script-src 'self' {bot_check_origin}").replace(
            "frame-src 'self'", f"frame-src 'self' {bot_check_origin}"
        )
    if upgrade_insecure:
        policy += "; upgrade-insecure-requests"
    return policy


# Swagger UI and ReDoc ship an inline bootstrap script, so they get a looser policy.
# They exist only outside deployed environments (main.py).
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

# Powerful features no page here uses. Fullscreen, autoplay, encrypted media and
# picture-in-picture keep their defaults: the YouTube player is granted them.
PERMISSIONS_POLICY = ", ".join(
    f"{feature}=()"
    for feature in (
        "accelerometer",
        "bluetooth",
        "browsing-topics",
        "camera",
        "display-capture",
        "geolocation",
        "gyroscope",
        "hid",
        "magnetometer",
        "microphone",
        "midi",
        "payment",
        "serial",
        "usb",
    )
)

STATIC_HEADERS = {
    "X-Content-Type-Options": "nosniff",
    "Referrer-Policy": "strict-origin-when-cross-origin",
    "Permissions-Policy": PERMISSIONS_POLICY,
    "Cross-Origin-Opener-Policy": "same-origin",
    "Reporting-Endpoints": f'csp="{REPORT_PATH}"',
}

# Images other sites may embed (RSS readers, share previews); everything else is for this site only.
SHAREABLE_PATHS = ("/media/", "/og/")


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
    """Headers on every response, and a fresh CSP nonce for each one.

    The nonce is put in `request.state.csp_nonce` before the page is rendered, so
    templates can mark their <style> element with it.
    """

    def __init__(
        self,
        app,
        hsts: bool = False,
        hsts_preload: bool = False,
        site_policy: str = SITE_CSP,
        noindex: bool = False,
    ):
        super().__init__(app)
        self.hsts = "max-age=31536000; includeSubDomains" + ("; preload" if hsts_preload else "") if hsts else None
        self.site_policy = site_policy
        self.panel_policy = site_policy.replace("frame-ancestors 'self'", "frame-ancestors 'none'")
        self.noindex = noindex  # staging: never in search results, whatever links to it

    async def dispatch(self, request, call_next):
        nonce = secrets.token_urlsafe(18)
        request.state.csp_nonce = nonce
        response = await call_next(request)
        for name, value in STATIC_HEADERS.items():
            response.headers.setdefault(name, value)
        path = request.url.path
        private = path.startswith(("/panel", "/api/")) or path.startswith(DOCS_PATHS)
        if path.startswith(DOCS_PATHS):
            csp = DOCS_CSP
        else:
            csp = (self.panel_policy if private else self.site_policy).replace(NONCE_PLACEHOLDER, nonce)
        response.headers.setdefault("Content-Security-Policy", csp)
        response.headers.setdefault("X-Frame-Options", "DENY" if private else "SAMEORIGIN")
        response.headers.setdefault(
            "Cross-Origin-Resource-Policy", "cross-origin" if path.startswith(SHAREABLE_PATHS) else "same-origin"
        )
        if path.startswith("/api/"):
            # API answers carry session state and drafts: never kept by a browser or a shared cache
            # (a route may still choose otherwise), and never rendered as a page if opened directly.
            response.headers.setdefault("Cache-Control", "no-store")
            if response.headers.get("content-type", "").startswith("application/json"):
                response.headers.setdefault("Content-Disposition", 'attachment; filename="api.json"')
        if self.noindex:
            response.headers["X-Robots-Tag"] = "noindex, nofollow"
        if self.hsts:
            response.headers.setdefault("Strict-Transport-Security", self.hsts)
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
    """Deployed sites answer on one address only.

    The www./bare twin of the canonical host, hosts in `redirect_hosts` and plain
    http get a 301 to the canonical address; any other Host header gets 400, so links, cache keys and e-mails can
    never be built from a host an attacker chose (Host header injection). The
    health check is exempt: it is called on the container's own address.
    """

    def __init__(self, app, base_url: str, redirect_hosts: tuple[str, ...] = ()):
        self.app = app
        parts = urlsplit(base_url)
        self.base = base_url.rstrip("/")
        self.scheme, self.host = parts.scheme, parts.netloc.lower()
        twin = self.host.removeprefix("www.") if self.host.startswith("www.") else f"www.{self.host}"
        self.redirect_hosts = {twin, *(h.lower() for h in redirect_hosts)}

    async def __call__(self, scope, receive, send):
        if scope["type"] == "http" and scope["path"] != "/api/health":
            headers = dict(scope["headers"])
            host = headers.get(b"host", b"").decode("latin-1").lower()
            if host != self.host and host not in self.redirect_hosts:
                await PlainTextResponse("Unknown host", status_code=400)(scope, receive, send)
                return
            if host != self.host or scope.get("scheme") != self.scheme:
                query = scope.get("query_string", b"").decode("latin-1")
                target = self.base + scope.get("raw_path", scope["path"].encode()).decode("latin-1")
                target += f"?{query}" if query else ""
                code = 301 if scope["method"] in ("GET", "HEAD") else 308
                await RedirectResponse(target, status_code=code)(scope, receive, send)
                return
        await self.app(scope, receive, send)
