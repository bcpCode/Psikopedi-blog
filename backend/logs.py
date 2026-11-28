"""Keep personal data and secrets out of the logs.

Every log record, from this app, uvicorn's access log or any library, passes
through `redact()` when it is created: e-mail addresses become `[email]`, IP
addresses lose their last part (enough to see a pattern, not to name a
reader), and token-like values in URLs, headers and JSON become `[redacted]`.
Tracebacks are redacted too: a database error can quote the row it refused.

Installed by `install()` (main.create_app and the worker). It wraps the
record factory, so it holds whatever handlers a process server configures.
"""

import logging
import re

EMAIL = re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+")
IPV4 = re.compile(
    r"\b((?:25[0-5]|2[0-4]\d|1?\d?\d)\.(?:25[0-5]|2[0-4]\d|1?\d?\d)\.(?:25[0-5]|2[0-4]\d|1?\d?\d))\.(?:25[0-5]|2[0-4]\d|1?\d?\d)\b"
)
# Full IPv6 addresses and the compressed forms with "::"; keeps the first three groups (the /48).
IPV6 = re.compile(r"(?<![\w:])((?:[0-9a-fA-F]{1,4}:){2}[0-9a-fA-F]{1,4})(?::[0-9a-fA-F]{0,4}){2,5}(?![\w:])")
# name=value in query strings and cookies, "name": "value" in JSON, Authorization headers.
SECRET_NAMES = r"(?:token|password|passwd|secret|code|recovery_code|csrf[_-]?token|session|api[_-]?key|key)"  # noqa: S105 (field names to hide, not a password)
QUERY_SECRET = re.compile(rf"(?i)((?:[?&;\s]|^)[\w-]*{SECRET_NAMES}[\w-]*=)[^&;\s\"']+")
JSON_SECRET = re.compile(rf"(?i)(['\"][\w-]*{SECRET_NAMES}[\w-]*['\"]\s*:\s*)(['\"])(?:\\.|(?!\2).)*\2")
BEARER = re.compile(r"(?i)\b(bearer|basic)\s+[\w.~+/=-]+")
# Long random-looking strings (session cookies, reset links, preview tokens): 32+ base64url
# characters with an upper-case letter and a digit, which a random token has and a slug or
# a hex digest (asset names, hashes) never does.
RANDOM = re.compile(r"(?<![\w-])(?=[\w-]*[A-Z])(?=[\w-]*\d)[A-Za-z0-9_-]{32,}(?![\w-])")

# Loggers whose formatter unpacks the arguments (uvicorn's access log): those are redacted one by one.
KEEP_ARGS = frozenset({"uvicorn.access"})

_installed = False


def redact(text: str) -> str:
    text = EMAIL.sub("[email]", text)
    text = BEARER.sub(r"\1 [redacted]", text)
    text = QUERY_SECRET.sub(r"\1[redacted]", text)
    text = JSON_SECRET.sub(r"\1\2[redacted]\2", text)
    text = RANDOM.sub("[redacted]", text)
    text = IPV4.sub(r"\1.x", text)
    return IPV6.sub(r"\1::x", text)


def _redact_arg(value: object) -> object:
    if value is None or isinstance(value, (bool, int, float)):
        return value  # numbers keep their type for %d and %.1f
    return redact(value if isinstance(value, str) else str(value))


def _one_line(value: object) -> object:
    if isinstance(value, str):
        return value.replace("\r", "\\r").replace("\n", "\\n")
    return value


def _one_line_args(args: tuple | dict) -> tuple | dict:
    if isinstance(args, dict):
        return {
            k: _one_line(v if isinstance(v, (str, int, float, bool)) or v is None else str(v)) for k, v in args.items()
        }
    return tuple(_one_line(a if isinstance(a, (str, int, float, bool)) or a is None else str(a)) for a in args)


def install() -> None:
    """Redact every log record from now on (idempotent)."""
    global _installed
    if _installed:
        return
    _installed = True
    previous = logging.getLogRecordFactory()
    formatter = logging.Formatter()

    def factory(*args, **kwargs) -> logging.LogRecord:
        record = previous(*args, **kwargs)
        try:
            if record.name in KEEP_ARGS and isinstance(record.args, tuple):
                record.args = tuple(_one_line(_redact_arg(a)) for a in record.args)
            else:
                message = record.getMessage()
                if isinstance(record.msg, str) and isinstance(record.args, (tuple, dict)) and record.args:
                    # Values from requests cannot start a line that looks like another record (log
                    # injection); the message's own line breaks are the code's and stay.
                    try:
                        message = record.msg % _one_line_args(record.args)
                    except (TypeError, ValueError, KeyError):
                        pass  # e.g. %d given an object: keep the message as formatted above
                record.msg, record.args = redact(message), None
            if record.exc_info:
                record.exc_text = redact(formatter.formatException(record.exc_info))
        except Exception:  # a log line must never break the request that writes it
            record.msg, record.args = "[log message could not be redacted]", None
        return record

    logging.setLogRecordFactory(factory)
