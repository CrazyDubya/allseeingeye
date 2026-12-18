#!/usr/bin/env python3
"""
Redact likely secrets from file content before it is stored or sent to an LLM.
"""

import re
from typing import List, Tuple

_PLACEHOLDER = "[REDACTED:{kind}]"

_PATTERNS: List[Tuple[str, "re.Pattern[str]"]] = [
    ("private-key", re.compile(
        r"-----BEGIN (?:[A-Z ]+ )?PRIVATE KEY-----[\s\S]*?-----END (?:[A-Z ]+ )?PRIVATE KEY-----")),
    ("aws-access-key", re.compile(r"\b(?:AKIA|ASIA)[0-9A-Z]{16}\b")),
    ("github-token", re.compile(r"\b(?:gh[pousr]_[A-Za-z0-9]{36,255}|github_pat_[A-Za-z0-9_]{22,255})\b")),
    ("slack-token", re.compile(r"\bxox[abposr]-[A-Za-z0-9-]{10,}\b")),
    ("anthropic-key", re.compile(r"\bsk-ant-[A-Za-z0-9_-]{20,}\b")),
    ("openai-key", re.compile(r"\bsk-(?:proj-)?[A-Za-z0-9_-]{20,}\b")),
    ("google-api-key", re.compile(r"\bAIza[0-9A-Za-z_-]{35}\b")),
    ("stripe-key", re.compile(r"\b[rs]k_(?:live|test)_[0-9A-Za-z]{16,}\b")),
    ("jwt", re.compile(r"\beyJ[A-Za-z0-9_-]{10,}\.eyJ[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}\b")),
]

# key = "value" style assignments whose name says secret. Only the value is replaced.
_ASSIGNMENT = re.compile(
    r"""(?ix)
    (\b[\w.-]*(?:password|passwd|secret|api[_-]?key|access[_-]?key|auth[_-]?token|token|private[_-]?key)[\w.-]*\b
     \s*[:=]\s*)
    (["'])([^"'\s]{8,})\2
    """
)


def redact_secrets(text: str) -> Tuple[str, int]:
    """Return text with likely secrets replaced, and how many were replaced."""
    count = 0
    for kind, pattern in _PATTERNS:
        text, n = pattern.subn(_PLACEHOLDER.format(kind=kind), text)
        count += n

    replaced = 0

    def _replace(match: "re.Match[str]") -> str:
        nonlocal replaced
        value = match.group(3)
        if value.startswith("[REDACTED:") or value.lower() in {"changeme", "password", "placeholder"}:
            return match.group(0)
        replaced += 1
        return f"{match.group(1)}{match.group(2)}{_PLACEHOLDER.format(kind='assignment')}{match.group(2)}"

    text = _ASSIGNMENT.sub(_replace, text)
    return text, count + replaced
