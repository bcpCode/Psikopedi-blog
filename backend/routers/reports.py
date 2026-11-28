"""Where browsers report Content-Security-Policy violations (headers.py names this endpoint).

Reports are logged, not stored: a burst of them after a release is the signal
that something on a page needs the policy, or that someone is probing. Each IP
may send a few per minute; the rest are dropped without an error, because a
browser cannot do anything useful with one.
"""

import json
import logging

from fastapi import APIRouter, Request, Response
from starlette.concurrency import run_in_threadpool

from ..headers import REPORT_PATH
from ..security import client_ip

router = APIRouter(tags=["public: reports"])
log = logging.getLogger("psikopedi.csp")

REPORT_BODY_LIMIT = 16 * 1024
REPORTS_PER_MINUTE = 10
# Report fields worth a log line, in both formats: report-uri (kebab-case) and report-to (camelCase).
FIELDS = {
    "document-uri": "document",
    "documentURL": "document",
    "effective-directive": "directive",
    "effectiveDirective": "directive",
    "violated-directive": "directive",
    "blocked-uri": "blocked",
    "blockedURL": "blocked",
    "source-file": "source",
    "sourceFile": "source",
    "line-number": "line",
    "lineNumber": "line",
}


def _violations(payload: object) -> list[dict]:
    """The violation bodies in either format: {"csp-report": {...}} or [{"type": ..., "body": {...}}]."""
    if isinstance(payload, dict) and isinstance(payload.get("csp-report"), dict):
        return [payload["csp-report"]]
    if isinstance(payload, list):
        return [r["body"] for r in payload[:10] if isinstance(r, dict) and isinstance(r.get("body"), dict)]
    return []


def _summary(body: dict) -> dict[str, str]:
    summary: dict[str, str] = {}
    for key, name in FIELDS.items():
        if key in body and name not in summary:
            # URLs only up to the path: a query string may carry a reader's search or a token.
            value = str(body[key]).split("?", 1)[0]
            summary[name] = value[:200]
    return summary


@router.post(REPORT_PATH, status_code=204, include_in_schema=False, max_body_size=REPORT_BODY_LIMIT)
async def csp_report(request: Request) -> Response:
    limiter = request.app.state.limiter
    wait = await run_in_threadpool(limiter.hit, "csp-report", client_ip(request), REPORTS_PER_MINUTE, 60)
    if not wait:
        try:
            payload = json.loads(await request.body())
        except ValueError:
            payload = None
        for body in _violations(payload):
            log.warning("CSP violation %s", _summary(body))
    return Response(status_code=204)
