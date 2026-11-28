"""Security headers on every response, and the Origin check for state-changing API calls."""

from starlette.middleware.base import BaseHTTPMiddleware
from starlette.responses import JSONResponse

# The site loads GSAP and DOMPurify from cdnjs/jsdelivr and fonts from Google.
# Article images may be any https URL, so img-src stays broad.
SITE_CSP = "; ".join(
    [
        "default-src 'self'",
        "script-src 'self' https://cdnjs.cloudflare.com https://cdn.jsdelivr.net",
        "style-src 'self' 'unsafe-inline' https://fonts.googleapis.com https://cdnjs.cloudflare.com",
        "font-src 'self' https://fonts.gstatic.com https://cdnjs.cloudflare.com",
        "img-src 'self' https: data:",
        "connect-src 'self'",
        "object-src 'none'",
        "base-uri 'self'",
        "form-action 'self'",
        # Public pages may be framed by this site only: the panel's preview shows them in an iframe.
        "frame-ancestors 'self'",
    ]
)
# The panel itself is never framed (clickjacking).
PANEL_CSP = SITE_CSP.replace("frame-ancestors 'self'", "frame-ancestors 'none'")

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
    def __init__(self, app, hsts: bool = False):
        super().__init__(app)
        self.hsts = hsts

    async def dispatch(self, request, call_next):
        response = await call_next(request)
        for name, value in STATIC_HEADERS.items():
            response.headers.setdefault(name, value)
        path = request.url.path
        private = path.startswith(("/panel", "/api/")) or path.startswith(DOCS_PATHS)
        csp = DOCS_CSP if path.startswith(DOCS_PATHS) else PANEL_CSP if private else SITE_CSP
        response.headers.setdefault("Content-Security-Policy", csp)
        response.headers.setdefault("X-Frame-Options", "DENY" if private else "SAMEORIGIN")
        if self.hsts:
            response.headers.setdefault("Strict-Transport-Security", "max-age=31536000; includeSubDomains")
        return response
