"""Find and remove credentials from text before it leaves the machine (#462).

Used by cb_report_bug (and cb-share, the same tool) on the title, the body and any
attached log. Two separate parts:

  redact_secrets  replaces each credential it recognizes with [REDACTED-CREDENTIAL]
                  and reports the KINDS found, never the values:
                    - Canvas access tokens (`<digits>~<20+ characters>`)
                    - Authorization headers (Bearer, Token, Basic) and bare `Bearer …`
                    - GitHub, AWS, Slack, Anthropic, OpenAI and Google keys
                    - private-key blocks (-----BEGIN … PRIVATE KEY-----)
                    - `…TOKEN=`, `"api_key": "…"`, `{'SECRET': '…'}` style values
                      that look like a secret (not a placeholder, a word or a call)

  find_secrets    a looser, independent check run on the result. Anything it
                  still finds means nothing is sent, so a shape the redactor
                  misses is stopped rather than published.
"""
from __future__ import annotations

import re

_MARK = "[REDACTED-CREDENTIAL]"

# Kinds that are certainly a live credential: say to revoke and replace it.
REVOKE_KINDS = {"Canvas token", "Authorization header", "Bearer value", "GitHub token",
                "AWS key", "Slack token", "Anthropic key", "OpenAI key", "Google key",
                "private key", "credential value"}

_PLACEHOLDER = re.compile(r"(?i)your|here|example|sample|placeholder|changeme|redacted|"
                          r"xxx|\*\*\*|<|>|\.\.\.|none|null|true|false")


def _looks_secret(value: str, long_ok: bool = True) -> bool:
    """A value worth hiding: 8+ characters, not a placeholder or a function call,
    and mixing at least two of lower case, upper case and digits (or, when
    `long_ok`, 24+ characters of one kind)."""
    v = value.strip("'\"")
    if len(v) < 8 or "(" in v or _PLACEHOLDER.search(v) or v.startswith(("/", "~/", "./")):
        return False
    classes = sum(bool(re.search(p, v)) for p in (r"[a-z]", r"[A-Z]", r"\d"))
    if v.isdigit():
        return False
    return classes >= 2 or (long_ok and len(v) >= 24)


# (kind, pattern, needs _looks_secret on group "v"). Specific shapes run first.
_PATTERNS: list[tuple[str, re.Pattern, bool]] = [
    ("private key", re.compile(
        r"-----BEGIN [A-Z ]*PRIVATE KEY-----.*?(?:-----END [A-Z ]*PRIVATE KEY-----|\Z)", re.S), False),
    ("Canvas token", re.compile(r"\d+~[A-Za-z0-9]{20,}"), False),
    ("Authorization header", re.compile(
        r"(?i)(?P<k>\bauthorization['\"]?\s*[:=]\s*['\"]?)(?P<s>bearer|token|basic)\s+(?P<v>[^\s'\",}]{4,})"),
     False),
    ("Bearer value", re.compile(r"(?i)\b(?P<s>bearer)\s+(?P<v>[A-Za-z0-9._~+/=-]{8,})"), False),
    ("GitHub token", re.compile(r"\b(?:github_pat_[A-Za-z0-9_]{20,}|gh[opsru]_[A-Za-z0-9]{20,})\b"), False),
    ("AWS key", re.compile(r"\bAKIA[0-9A-Z]{16}\b"), False),
    ("Slack token", re.compile(r"\bxox[baprs]-[A-Za-z0-9-]{10,}\b"), False),
    ("Anthropic key", re.compile(r"\bsk-ant-[A-Za-z0-9_-]{20,}"), False),
    ("OpenAI key", re.compile(r"\bsk-(?:proj-)?(?P<v>[A-Za-z0-9_-]{32,})"), True),
    ("Google key", re.compile(r"\bAIza[0-9A-Za-z_-]{35}\b"), False),
    ("credential value", re.compile(
        r"(?i)(?P<k>\b[A-Za-z0-9_.-]*?(?:token|api[_-]?key|secret|password|passwd|access[_-]?key)"
        r"['\"]?\s*[:=]\s*)(?P<q>['\"]?)(?P<v>[^\s'\",}]+)(?P=q)"), True),
]


def _replacement(kind: str, m: re.Match) -> str:
    if kind == "Authorization header":
        return f"{m.group('k')}{m.group('s')} {_MARK}"
    if kind == "Bearer value":
        return f"{m.group('s')} {_MARK}"
    if kind == "credential value":
        return f"{m.group('k')}{m.group('q')}{_MARK}{m.group('q')}"
    return _MARK


def redact_secrets(text: str) -> tuple[str, list[str]]:
    """(text with every recognized credential replaced by [REDACTED-SECRET], kinds)."""
    found: list[str] = []
    text = text or ""
    for kind, pat, check in _PATTERNS:
        def sub(m: re.Match, kind=kind, check=check) -> str:
            value = m.groupdict().get("v") or m.group(0)
            if _MARK in m.group(0) or (check and not _looks_secret(
                    value, long_ok=kind != "OpenAI key")):
                return m.group(0)
            found.append(kind)
            return _replacement(kind, m)
        text = pat.sub(sub, text)
    return text, list(dict.fromkeys(found))


# The independent, looser check. It never edits text; it only says "stop".
_NEAR_WORD = re.compile(r"(?i)token|secret|passw|api[_-]?key|auth|bearer|credential")
_DETECT: list[tuple[str, re.Pattern]] = [
    ("Canvas-token-like value", re.compile(r"\d+~(?!\[REDACTED)\S{16,}")),
    ("Authorization value", re.compile(r"(?i)\b(?:bearer|basic)\s+(?!\[REDACTED)\S{6,}")),
    ("private key", re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY")),
    ("known key prefix", re.compile(r"\b(?:gh[opsru]_|github_pat_|AKIA|xox[baprs]-|sk-ant-|AIza)\w{8,}")),
]
_LONG_RUN = re.compile(r"[A-Za-z0-9_+/=-]{24,}")


def find_secrets(text: str) -> list[str]:
    """What in `text` still looks like a credential ([] when nothing does)."""
    text = text or ""
    found = [kind for kind, pat in _DETECT if pat.search(text)]
    for line in text.splitlines():
        if not _NEAR_WORD.search(line):
            continue
        for run in _LONG_RUN.findall(line):
            classes = sum(bool(re.search(p, run)) for p in (r"[a-z]", r"[A-Z]", r"\d"))
            if classes == 3:
                found.append("long value next to a credential word")
                break
    return list(dict.fromkeys(found))
