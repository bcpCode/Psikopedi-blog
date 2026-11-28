"""Password hashing (Argon2id) and the password policy."""

import re

from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError

MIN_LENGTH = 12
MAX_LENGTH = 128  # bounds the hashing cost of a single request

# argon2-cffi's defaults follow RFC 9106's second recommendation
# (Argon2id, 64 MiB, 3 passes), above OWASP's minimum.
_hasher = PasswordHasher()

# Verified when the e-mail is unknown, so that case takes as long as a wrong password.
_DUMMY_HASH = _hasher.hash("not-a-real-password-just-for-timing")

# Passwords that pass the length rule but are still among the first guesses
# in any attack, including common Turkish ones.
_COMMON = {
    "123456789012",
    "1234567890123",
    "12345678901234",
    "qwertyuiopas",
    "qwerty123456",
    "password1234",
    "password12345",
    "passwordpassword",
    "iloveyou1234",
    "welcome12345",
    "administrator",
    "admin1234567",
    "letmein12345",
    "sifresifre12",
    "sifre1234567",
    "parola123456",
    "parolaparola",
    "galatasaray1905",
    "fenerbahce1907",
    "besiktas1903",
    "trabzonspor1967",
    "psikopedi123",
    "psikopedi1234",
    "psikopediblog",
    "asdfghjklzxc",
    "zxcvbnmasdfg",
    "1q2w3e4r5t6y",
    "qazwsxedcrfv",
    "aaaaaaaaaaaa",
}


class PasswordPolicyError(ValueError):
    pass


def check_policy(password: str, *, email: str = "", username: str = "") -> None:
    """Raise PasswordPolicyError with a Turkish message the panel can show as-is."""
    if len(password) < MIN_LENGTH:
        raise PasswordPolicyError(f"Parola en az {MIN_LENGTH} karakter olmalı.")
    if len(password) > MAX_LENGTH:
        raise PasswordPolicyError(f"Parola en fazla {MAX_LENGTH} karakter olabilir.")
    lowered = password.casefold()
    if lowered in _COMMON or len(set(lowered)) <= 3 or re.fullmatch(r"\d+", password):
        raise PasswordPolicyError("Bu parola çok kolay tahmin edilir; başka bir parola seç.")
    for personal in (email.split("@")[0], username):
        if len(personal) >= 4 and personal.casefold() in lowered:
            raise PasswordPolicyError("Parola e-posta adını ya da kullanıcı adını içermemeli.")


def hash_password(password: str) -> str:
    return _hasher.hash(password)


def verify_password(password: str, password_hash: str | None) -> bool:
    """Constant-work check: an unknown user still costs one Argon2 verification."""
    try:
        return _hasher.verify(password_hash or _DUMMY_HASH, password) and password_hash is not None
    except (VerificationError, InvalidHashError):
        return False


def needs_rehash(password_hash: str) -> bool:
    """True when the hash was made with weaker parameters than today's."""
    return _hasher.check_needs_rehash(password_hash)
