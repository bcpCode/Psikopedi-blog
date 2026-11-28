"""Bot check for comment forms: Cloudflare Turnstile, or nothing in local development.

The app keeps one checker in `app.state.bot_check`; tests replace it. The
reader's IP is not sent to Cloudflare (`remoteip` is optional).
"""

import json
import logging
import urllib.parse
import urllib.request
from typing import Protocol

from .config import Settings

log = logging.getLogger("psikopedi")

TURNSTILE_VERIFY = "https://challenges.cloudflare.com/turnstile/v0/siteverify"
TURNSTILE_SCRIPT = "https://challenges.cloudflare.com/turnstile/v0/api.js?render=explicit"
TURNSTILE_ORIGIN = "https://challenges.cloudflare.com"


class BotCheck(Protocol):
    site_key: str

    def verify(self, token: str | None) -> bool: ...


class NoBotCheck:
    """Local development and tests: honeypot, timing and rate limits still apply."""

    site_key = ""

    def verify(self, token: str | None) -> bool:
        return True


class Turnstile:
    def __init__(self, site_key: str, secret_key: str, timeout: float = 5.0):
        self.site_key = site_key
        self._secret = secret_key
        self._timeout = timeout

    def verify(self, token: str | None) -> bool:
        if not token or len(token) > 2048:
            return False
        data = urllib.parse.urlencode({"secret": self._secret, "response": token}).encode()
        request = urllib.request.Request(TURNSTILE_VERIFY, data=data, method="POST")
        try:
            with urllib.request.urlopen(request, timeout=self._timeout) as response:  # noqa: S310 - fixed https URL
                return bool(json.load(response).get("success"))
        except (OSError, ValueError) as exc:
            # Fail closed: without Cloudflare's answer the comment is not accepted.
            log.warning("Turnstile verification failed: %s", exc)
            return False


def make_bot_check(settings: Settings) -> BotCheck:
    if settings.bot_check == "turnstile":
        return Turnstile(settings.turnstile_site_key, settings.turnstile_secret_key)
    return NoBotCheck()
