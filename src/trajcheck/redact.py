"""Remove keys, emails and phone numbers from a trajectory before it is written to disk.

Patterns miss things. A name, an address or a key in an unusual format stays in the file.
"""

from __future__ import annotations

import re
from collections.abc import Mapping
from typing import Any

from trajcheck.schema import Trajectory

DEFAULT_PATTERNS: Mapping[str, str] = {
    "private key": r"-----BEGIN [A-Z ]*PRIVATE KEY-----.*?(?:-----END [A-Z ]*PRIVATE KEY-----|\Z)",
    "key": (
        r"\b(?:sk|pk|rk)[-_][A-Za-z0-9_-]{16,}|\bgh[pousr]_[A-Za-z0-9]{20,}"
        r"|\bgithub_pat_[A-Za-z0-9_]{20,}|\bAKIA[0-9A-Z]{16}\b|\bAIza[A-Za-z0-9_-]{30,}"
        r"|\bxox[abeoprs]-[A-Za-z0-9-]{10,}|\beyJ[\w-]{8,}\.[\w-]{8,}\.[\w-]*"
        r"|(?i:\bbearer\s+)[\w.~+/=-]{12,}"
        r"|(?i:\b(?:api[_-]?key|secret|token|password)\b\s*[=:]\s*)[^\s,;\"']{6,}"
    ),
    "email": r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+",
    # 10 to 15 digits, with the usual separators, that do not start like a date.
    "phone": r"(?<![\w.-])(?!\d{4}-\d\d-\d\d)\+?\(?\d(?:[\s().-]{0,2}\d){9,14}(?![\w-])",
}
"""Label and regular expression. Found text becomes `[label]`."""

SECRET_FIELDS = frozenset(
    {
        "access_token",
        "api_key",
        "apikey",
        "authorization",
        "client_secret",
        "cookie",
        "passwd",
        "password",
        "private_key",
        "refresh_token",
        "secret",
        "token",
    }
)
"""Fields with these names lose their whole value."""

_STRUCTURE = frozenset(
    {
        "kind",
        "seq",
        "segment",
        "turn",
        "path",
        "at",
        "attempt",
        "duration_ms",
        "outcome",
        "call_id",
        "pause_id",
        "stubbed",
        "usage",
        "node",
    }
)


def redact(trajectory: Trajectory, patterns: Mapping[str, str] = DEFAULT_PATTERNS) -> Trajectory:
    """A copy with every match replaced. Places, times and ids stay, so the order survives."""
    compiled = {label: re.compile(regex, re.DOTALL) for label, regex in patterns.items()}
    data = trajectory.model_dump(mode="json")
    data["events"] = [
        {k: v if k in _STRUCTURE else _clean(v, compiled) for k, v in event.items()}
        for event in data["events"]
    ]
    for field in ("error", "final_state", "metadata"):
        data[field] = _clean(data[field], compiled)
    return Trajectory.model_validate(data)


def _clean(value: Any, patterns: Mapping[str, re.Pattern[str]]) -> Any:
    if isinstance(value, str):
        for label, pattern in patterns.items():
            value = pattern.sub(f"[{label}]", value)
        return value
    if isinstance(value, int) and not isinstance(value, bool):
        text = _clean(str(value), patterns)
        return value if text == str(value) else text
    if isinstance(value, list):
        return [_clean(item, patterns) for item in value]
    if isinstance(value, dict):
        cleaned: dict[str, Any] = {}
        for name, item in value.items():
            key = _clean(name, patterns)
            while key in cleaned:  # two different emails used as names
                key += "'"
            secret = name.lower().replace("-", "_") in SECRET_FIELDS and item is not None
            cleaned[key] = "[secret]" if secret else _clean(item, patterns)
        return cleaned
    return value
