"""Regex-based local PII redaction applied before storing or sending text to LLMs."""

import re

TW_ID_REGEX = re.compile(r"[A-Z][1289]\d{8}")
TW_PHONE_REGEX = re.compile(r"(?:\+?886-?|0)9\d{2}-?\d{3}-?\d{3}")
BANK_ACC_REGEX = re.compile(r"(?<!\d)\d{12,16}(?!\d)")
EMAIL_REGEX = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")
CREDENTIAL_REGEX = re.compile(
    r"((?:密碼|密码)\s*(?:是|為|:|：|=)?\s*"
    r"|(?<![A-Za-z])(?:password|passwd|pwd|pw)(?:\s*[:：=]\s*|\s+))"
    r"((?=[^\s，。,、;；]*[A-Za-z0-9])[^\s，。,、;；]{3,64})",
    re.IGNORECASE,
)


def redact_pii(text: str) -> str:
    if not text or not isinstance(text, str):
        return text
    out = TW_ID_REGEX.sub("[ID_REDACTED]", text)
    out = TW_PHONE_REGEX.sub("[PHONE_REDACTED]", out)
    out = BANK_ACC_REGEX.sub("[BANK_ACCOUNT_REDACTED]", out)
    out = EMAIL_REGEX.sub("[EMAIL_REDACTED]", out)
    out = CREDENTIAL_REGEX.sub(r"\1[PASSWORD_REDACTED]", out)
    return out
