"""Logging for SMCS: request IDs on every line and redaction of secrets and email addresses.

Settings import this module, so it must not import Django.
"""

import contextvars
import json
import logging
import re
from datetime import datetime, timezone

_request_id = contextvars.ContextVar("smcs_request_id", default="-")


def current_request_id():
    return _request_id.get()


def bind_request_id(value):
    """Sets the ID for log lines written by the current request; returns a token for unbind_request_id."""
    return _request_id.set(value)


def unbind_request_id(token):
    _request_id.reset(token)


REDACTED = "[REDACTED]"
_SECRET_FIELDS = re.compile(
    # A key that names a secret (DJANGO_SECRET_KEY, bot_token, password, ...), then ':' or '=', then the value,
    # including an auth scheme such as "Token abc" so the credential after the scheme is removed too.
    r"(?i)\b([\w-]*?(?:password|passwd|secret|token|api[_-]?key|authorization|cookie|sessionid|smcs_session|csrftoken|pickup_code)[\w-]*)"
    r"(\"?'?\s*[:=]\s*\"?'?)((?:(?:Token|Bearer|Basic)\s+)?[^\"'\s,;&}]+)"
)
_SECRET_VALUES = [
    (re.compile(r"(?i)\b(Token|Bearer|Basic)\s+[A-Za-z0-9._~+/=-]{8,}"), r"\1 " + REDACTED),
    (re.compile(r"\b\d{6,12}:[A-Za-z0-9_-]{30,}\b"), REDACTED),  # Telegram bot token
    (re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}"), "[EMAIL]"),
]


def redact(text):
    text = _SECRET_FIELDS.sub(lambda match: match.group(1) + match.group(2) + REDACTED, text)
    for pattern, replacement in _SECRET_VALUES:
        text = pattern.sub(replacement, text)
    return text


class RequestIdFilter(logging.Filter):
    def filter(self, record):
        if not hasattr(record, "request_id"):
            # django.request logs 5xx responses after the middleware has finished, so fall back to the request.
            request_id = current_request_id()
            if request_id == "-":
                request_id = getattr(getattr(record, "request", None), "request_id", "-")
            record.request_id = request_id
        return True


class RedactFilter(logging.Filter):
    """Removes credentials, tokens and email addresses from the message before any handler sees it."""

    def filter(self, record):
        try:
            message = record.getMessage()
        except Exception:  # A broken format string must not stop the log line.
            message = str(record.msg)
        record.msg = redact(message)
        record.args = None
        return True


class JsonFormatter(logging.Formatter):
    def format(self, record):
        entry = {
            "time": datetime.fromtimestamp(record.created, timezone.utc).isoformat(timespec="milliseconds"),
            "level": record.levelname,
            "logger": record.name,
            "message": record.getMessage(),
            "request_id": getattr(record, "request_id", "-"),
        }
        if record.exc_info:
            entry["exception"] = redact(self.formatException(record.exc_info))
        return json.dumps(entry, ensure_ascii=False)


class PlainFormatter(logging.Formatter):
    def __init__(self):
        super().__init__("%(asctime)s %(levelname)s %(name)s [%(request_id)s] %(message)s")

    def formatException(self, exc_info):
        return redact(super().formatException(exc_info))


def logging_config(level, json_lines):
    return {
        "version": 1,
        "disable_existing_loggers": False,
        "filters": {
            "request_id": {"()": "smcs.logs.RequestIdFilter"},
            "redact": {"()": "smcs.logs.RedactFilter"},
        },
        "formatters": {
            "json": {"()": "smcs.logs.JsonFormatter"},
            "plain": {"()": "smcs.logs.PlainFormatter"},
        },
        "handlers": {
            "console": {
                "class": "logging.StreamHandler",
                "filters": ["request_id", "redact"],
                "formatter": "json" if json_lines else "plain",
            },
        },
        "root": {"handlers": ["console"], "level": level},
        "loggers": {
            "django": {"handlers": ["console"], "level": "INFO", "propagate": False},
            # 4xx responses are expected business outcomes; only server errors are logged here.
            "django.request": {"handlers": ["console"], "level": "ERROR", "propagate": False},
            "django.server": {"handlers": ["console"], "level": "INFO", "propagate": False},
        },
    }
