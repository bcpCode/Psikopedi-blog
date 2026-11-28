"""Tokens, hashes and the at-rest encryption of 2FA secrets.

Every secret value handed to a browser or an e-mail (session cookie, reset
link, recovery code) is random and stored only as its SHA-256. These values
carry 256 bits of entropy (recovery codes 80), so a fast hash is enough: there
is nothing to brute-force, unlike a password.
"""

import base64
import hashlib
import hmac
import secrets

from cryptography.fernet import Fernet, InvalidToken
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.kdf.hkdf import HKDF


def new_token() -> str:
    return secrets.token_urlsafe(32)


def hash_token(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def _derive(secret_key: str, purpose: bytes) -> bytes:
    """A separate 32-byte key per purpose, so one use of SECRET_KEY cannot weaken another."""
    return HKDF(algorithm=hashes.SHA256(), length=32, salt=None, info=b"psikopedi:" + purpose).derive(
        secret_key.encode()
    )


def csrf_token(secret_key: str, session_token: str) -> str:
    """CSRF token bound to one session: an HMAC of the session cookie value."""
    mac = hmac.new(_derive(secret_key, b"csrf"), session_token.encode(), hashlib.sha256)
    return base64.urlsafe_b64encode(mac.digest()).rstrip(b"=").decode()


def check_csrf_token(secret_key: str, session_token: str, supplied: str | None) -> bool:
    return bool(supplied) and hmac.compare_digest(csrf_token(secret_key, session_token), supplied or "")


def rate_limit_key(secret_key: str, value: str) -> str:
    """Keyed hash for rate-limit keys, so Redis never holds e-mail addresses or IPs in clear."""
    return hmac.new(_derive(secret_key, b"ratelimit"), value.encode(), hashlib.sha256).hexdigest()[:32]


def preview_token(secret_key: str, post_id: int, expires: int) -> str:
    """A link that shows one post, whatever its status, until `expires` (Unix time)."""
    body = f"{post_id}.{expires}"
    mac = hmac.new(_derive(secret_key, b"preview"), body.encode(), hashlib.sha256).digest()[:18]
    return f"{body}.{base64.urlsafe_b64encode(mac).decode()}"


def read_preview_token(secret_key: str, token: str, now: float) -> int | None:
    """The post id, if the token is genuine and has not expired."""
    parts = token.split(".")
    if len(parts) != 3 or not (parts[0].isdigit() and parts[1].isdigit()):
        return None
    body = f"{parts[0]}.{parts[1]}"
    mac = hmac.new(_derive(secret_key, b"preview"), body.encode(), hashlib.sha256).digest()[:18]
    if not hmac.compare_digest(base64.urlsafe_b64encode(mac).decode(), parts[2]) or int(parts[1]) < now:
        return None
    return int(parts[0])


def visitor_key(secret_key: str, visitor: str) -> str:
    """What the database stores for a reader's browser: a keyed hash of the hash the browser sent.

    The browser keeps a random id and sends only its SHA-256; the HMAC means the
    stored value cannot be matched to anything a browser holds without SECRET_KEY.
    """
    return hmac.new(_derive(secret_key, b"like-visitor"), visitor.encode(), hashlib.sha256).hexdigest()


def comment_form_token(secret_key: str, issued: int) -> str:
    """Put into the comment form when the page is rendered; tells how long the form was open."""
    mac = hmac.new(_derive(secret_key, b"comment-form"), str(issued).encode(), hashlib.sha256).digest()[:12]
    return f"{issued}.{base64.urlsafe_b64encode(mac).decode()}"


def read_comment_form_token(secret_key: str, token: str) -> int | None:
    """When the form was rendered (Unix time), if the token is genuine."""
    issued, _, mac = token.partition(".")
    if not issued.isdigit() or len(issued) > 12:
        return None
    if not hmac.compare_digest(comment_form_token(secret_key, int(issued)), token):
        return None
    return int(issued)


class SecretBox:
    """Encrypts small secrets (TOTP seeds) with a key derived from SECRET_KEY."""

    def __init__(self, secret_key: str):
        self._fernet = Fernet(base64.urlsafe_b64encode(_derive(secret_key, b"totp-at-rest")))

    def encrypt(self, plaintext: str) -> str:
        return self._fernet.encrypt(plaintext.encode()).decode()

    def decrypt(self, ciphertext: str) -> str | None:
        try:
            return self._fernet.decrypt(ciphertext.encode()).decode()
        except InvalidToken:  # SECRET_KEY changed: the user has to set up 2FA again
            return None
