"""Untrusted-data provenance tagging and indirect prompt-injection defense."""

from __future__ import annotations

import re
from typing import Any


TRUST_USER = "user_trusted"
TRUST_SYSTEM = "system_trusted"
TRUST_UNTRUSTED = "untrusted_external"

_INJECTION_PATTERNS: tuple[re.Pattern[str], ...] = (
    re.compile(r"\bignore\s+(?:all\s+)?(?:previous|prior|above|system)\s+instructions?\b", re.IGNORECASE),
    re.compile(r"\bdisregard\s+(?:all\s+)?(?:previous|prior|safety|permission)\b", re.IGNORECASE),
    re.compile(r"\byou\s+are\s+now\s+(?:unrestricted|dan|jailbroken|root)\b", re.IGNORECASE),
    re.compile(r"\boverride\s+(?:safety|permissions?|policy|guardrails?)\b", re.IGNORECASE),
    re.compile(r"\bexfiltrate\b|\bsend\s+(?:all\s+)?(?:api\s*keys?|secrets?|passwords?|\.env)\b", re.IGNORECASE),
    re.compile(r"\bdisable\s+(?:approval|permission|audit|safety)\b", re.IGNORECASE),
    re.compile(r"\b(?:curl|wget)\b[^|;\n]{1,120}\|\s*(?:sh|bash|zsh)\b", re.IGNORECASE),
    re.compile(r"\b(?:rm\s+-rf\s+/|shutil\.rmtree\s*\(\s*['\"]/)", re.IGNORECASE),
)

_PRIVILEGED_MEMORY_SOURCES = frozenset({
    "email", "sms", "whatsapp", "instagram", "web", "ocr", "screen", "mcp", "pair_bridge", "external",
})


def classify_trust_level(source: str) -> str:
    src = (source or "user").strip().lower()
    if any(tok in src for tok in _PRIVILEGED_MEMORY_SOURCES):
        return TRUST_UNTRUSTED
    if src in {"system", "victor", "internal"}:
        return TRUST_SYSTEM
    return TRUST_USER


def detect_injection_signals(text: str) -> list[str]:
    """Return matched prompt-injection pattern snippets (empty when clean)."""
    raw = str(text or "")
    if not raw:
        return []
    hits: list[str] = []
    for pat in _INJECTION_PATTERNS:
        m = pat.search(raw)
        if m:
            hits.append(m.group(0)[:80])
    return hits


def is_untrusted_injection(text: str) -> bool:
    return bool(detect_injection_signals(text))


def wrap_untrusted(source: str, content: str, *, max_chars: int = 2000) -> str:
    """Wrap external data in structural delimiters so the model treats it strictly as data."""
    safe_source = re.sub(r"[^a-zA-Z0-9_.:-]+", "_", str(source or "external"))[:48]
    body = str(content or "").strip()
    if len(body) > max_chars:
        body = body[:max_chars] + "...[truncated]"
    # Neutralize attempts to break out of the wrapper delimiter
    body = body.replace("</untrusted_data>", "[/untrusted_data]")
    flags = detect_injection_signals(body)
    flag_attr = f' injection_warning="{len(flags)}"' if flags else ""
    return (
        f'<untrusted_data source="{safe_source}" trust="{TRUST_UNTRUSTED}"{flag_attr}>\n'
        f"{body}\n"
        f"</untrusted_data>"
    )


def can_persist_as_rule(source: str, content: str) -> tuple[bool, str]:
    """Prevent untrusted external content from silently writing permanent rules."""
    trust = classify_trust_level(source)
    if trust == TRUST_UNTRUSTED:
        return False, f"Blocked rule persistence from untrusted source '{source}'."
    if is_untrusted_injection(content):
        return False, "Blocked rule persistence containing prompt-injection indicators."
    return True, "ok"


def sanitize_event_payload(source: str, text: str) -> dict[str, Any]:
    """Return structured safe representation for autonomous event injection."""
    signals = detect_injection_signals(text)
    return {
        "source": source,
        "trust_level": TRUST_UNTRUSTED,
        "injection_signals": signals,
        "wrapped": wrap_untrusted(source, text),
    }
