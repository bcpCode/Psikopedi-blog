"""Time-based one-time passwords (RFC 6238) and recovery codes."""

import secrets
import time

import pyotp

ISSUER = "Psikopedi"
STEP = 30
# Accept the previous and next 30-second step too, for clock drift.
DRIFT_STEPS = 1
RECOVERY_CODE_COUNT = 10


def new_secret() -> str:
    return pyotp.random_base32()


def provisioning_uri(secret: str, account: str) -> str:
    return pyotp.TOTP(secret).provisioning_uri(name=account, issuer_name=ISSUER)


def matching_counter(secret: str, code: str, last_counter: int | None, now: float | None = None) -> int | None:
    """Return the time step `code` belongs to, or None if it is wrong or already used.

    A code is accepted at most once: the returned counter must be stored and
    passed back as `last_counter`, which rejects that step and every earlier one.
    """
    code = code.strip().replace(" ", "")
    if not (len(code) == 6 and code.isdigit()):
        return None
    totp = pyotp.TOTP(secret)
    current = int((now if now is not None else time.time()) // STEP)
    for counter in range(current - DRIFT_STEPS, current + DRIFT_STEPS + 1):
        if last_counter is not None and counter <= last_counter:
            continue
        if secrets.compare_digest(totp.generate_otp(counter), code):
            return counter
    return None


def new_recovery_codes() -> list[str]:
    """Ten codes like `k3f9-x2mq-7hdw` (80 bits each), shown to the user once."""
    alphabet = "abcdefghjkmnpqrstuvwxyz23456789"  # no 0/o, 1/l/i
    codes = []
    for _ in range(RECOVERY_CODE_COUNT):
        raw = "".join(secrets.choice(alphabet) for _ in range(16))
        codes.append("-".join(raw[i : i + 4] for i in range(0, 16, 4)))
    return codes


def normalize_recovery_code(code: str) -> str:
    return code.strip().lower().replace(" ", "").replace("-", "")
