"""Find and remove credentials from text before it leaves the machine (#462).

Used by cb_report_bug (and cb-share, the same tool) on the title, the body and any
attached log. It recognizes:

  - Canvas access tokens (`<digits>~<64 characters>`)
  - `Authorization: Bearer <value>` and a bare `Bearer <value>`
  - GitHub, AWS, Slack, Anthropic, OpenAI and Google API keys
  - `NAME_TOKEN=…` / `API_KEY: …` style assignments, quoted or not

`redact_secrets` replaces each with [REDACTED-SECRET] and reports the KINDS found,
never the values. `find_secrets` is the check run after redaction: anything it
still finds means nothing is sent.
"""
from __future__ import annotations

import re

_MARK = "[REDACTED-SECRET]"

# (kind, pattern). Order matters: the specific shapes run before the generic
# assignment rule, so the kind reported is the most useful one.
_PATTERNS: list[tuple[str, re.Pattern]] = [
    ("Canvas token", re.compile(r"\b\d{1,6}~[A-Za-z0-9]{40,}\b")),
    ("Bearer value", re.compile(r"(?i)\bbearer\s+[A-Za-z0-9._~+/=-]{16,}")),
    ("GitHub token", re.compile(r"\b(?:github_pat_[A-Za-z0-9_]{20,}|gh[opsru]_[A-Za-z0-9]{20,})\b")),
    ("AWS key", re.compile(r"\bAKIA[0-9A-Z]{16}\b")),
    ("Slack token", re.compile(r"\bxox[baprs]-[A-Za-z0-9-]{10,}\b")),
    ("Anthropic key", re.compile(r"\bsk-ant-[A-Za-z0-9_-]{20,}")),
    ("OpenAI key", re.compile(r"\bsk-(?:proj-)?[A-Za-z0-9_-]{32,}")),
    ("Google key", re.compile(r"\bAIza[0-9A-Za-z_-]{35}\b")),
    ("token assignment", re.compile(
        r"(?i)\b([A-Z0-9_]*(?:TOKEN|API[_-]?KEY|SECRET|PASSWORD|PASSWD)[A-Z0-9_]*)"
        r"(\s*[:=]\s*)(['\"]?)([^\s'\"]{8,})\3")),
]


def find_secrets(text: str) -> list[str]:
    """The kinds of credential still in `text` ([] when none)."""
    return [kind for kind, pat in _PATTERNS
            if any(_is_secret(kind, m) for m in pat.finditer(text or ""))]


def _is_secret(kind: str, m: re.Match) -> bool:
    if kind != "token assignment":
        return True
    return m.group(4) != _MARK and not m.group(4).startswith("[REDACTED")


def redact_secrets(text: str) -> tuple[str, list[str]]:
    """(text with every credential replaced by [REDACTED-SECRET], kinds found)."""
    found: list[str] = []
    for kind, pat in _PATTERNS:
        def sub(m: re.Match, kind=kind) -> str:
            if not _is_secret(kind, m):
                return m.group(0)
            found.append(kind)
            if kind == "token assignment":
                return f"{m.group(1)}{m.group(2)}{m.group(3)}{_MARK}{m.group(3)}"
            if kind == "Bearer value":
                return f"Bearer {_MARK}"
            return _MARK
        text = pat.sub(sub, text or "")
    return text, list(dict.fromkeys(found))
