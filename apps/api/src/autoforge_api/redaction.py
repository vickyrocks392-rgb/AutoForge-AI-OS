"""
Secrets Redaction Utility for AutoForge API.
Ensures no raw tokens, private keys, or credentials are leaked in API payloads,
UI event journals, or desktop logs.
"""

from __future__ import annotations

import re
from typing import Any


SENSITIVE_KEY_SUBSTRINGS = (
    "secret",
    "password",
    "private_key",
    "api_key",
    "auth_token",
    "api_token",
    "jwt_token",
    "bearer_token",
    "session_token",
    "refresh_token",
    "access_token",
    "credential",
    "access_key",
)

# Keys that contain 'token' in the NLP / LLM context window sense and must NOT be redacted
NON_SENSITIVE_LLM_TOKEN_KEYS = (
    "context_window_tokens",
    "max_output_tokens",
    "input_tokens",
    "output_tokens",
    "throughput_tokens_per_second",
    "context_tokens",
    "average_chunk_size_tokens",
    "average_context_size_tokens",
    "total_tokens",
    "prompt_tokens",
    "completion_tokens",
)

# Regex patterns for credentials embedded inside arbitrary string values
_SECRET_VALUE_PATTERNS: tuple[tuple[re.Pattern[str], str], ...] = (
    (re.compile(r"Bearer\s+[A-Za-z0-9._~+/-]+=*", re.IGNORECASE), "Bearer [REDACTED]"),
    (re.compile(r"\bsk-[A-Za-z0-9_-]{16,}\b"), "sk-[REDACTED]"),
    (
        re.compile(
            r"-----BEGIN [A-Z0-9 ]*PRIVATE KEY-----[\s\S]*?-----END [A-Z0-9 ]*PRIVATE KEY-----"
        ),
        "[REDACTED_PRIVATE_KEY]",
    ),
)


def redact_string(value: str) -> str:
    """Redact embedded bearer tokens, API keys, and private key blocks in a string."""
    result = value
    for pattern, replacement in _SECRET_VALUE_PATTERNS:
        result = pattern.sub(replacement, result)
    return result


def redact_secrets(data: Any) -> Any:
    """
    Recursively sanitize dictionaries, lists, and strings to mask sensitive credentials.
    """
    if isinstance(data, dict):
        sanitized = {}
        for key, value in data.items():
            k_lower = str(key).lower()
            if k_lower in NON_SENSITIVE_LLM_TOKEN_KEYS:
                sanitized[key] = redact_secrets(value)
            elif any(s in k_lower for s in SENSITIVE_KEY_SUBSTRINGS):
                sanitized[key] = "[REDACTED]"
            else:
                sanitized[key] = redact_secrets(value)
        return sanitized
    elif isinstance(data, list):
        return [redact_secrets(item) for item in data]
    elif isinstance(data, str):
        return redact_string(data)
    return data
