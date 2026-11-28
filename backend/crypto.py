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
