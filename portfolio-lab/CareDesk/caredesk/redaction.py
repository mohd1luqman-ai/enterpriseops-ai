"""CareDesk v3.1 Expanded PII/PHI Redaction Engine (category-count logging only)."""
from __future__ import annotations
import re
from typing import Dict, Tuple


def _luhn_valid(digits: str) -> bool:
    if not (13 <= len(digits) <= 19) or not digits.isdigit():
        return False
    total = 0
    for i, ch in enumerate(reversed(digits)):
        d = int(ch)
        if i % 2 == 1:
            d *= 2
            if d > 9:
                d -= 9
        total += d
    return total % 10 == 0


_PATTERNS = [
    ("SSN", re.compile(r"\b\d{3}-\d{2}-\d{4}\b")),
    ("EMIRATES_ID", re.compile(r"\b784-\d{4}-\d{7}-\d\b")),
    ("MRN", re.compile(r"(?i)\b(?:MRN|MED\s*REC|MEDICAL\s*RECORD)[\s:#-]*([A-Z0-9]{5,12})\b")),
    ("DOB", re.compile(r"(?i)\b(?:DOB|DATE\s*OF\s*BIRTH)[\s:#-]*(\d{1,4}[/-]\d{1,2}[/-]\d{1,4})\b")),
    ("PATIENT_NAME", re.compile(r"(?i)\b(?:Patient|Pt\s*Name|Patient\s*Name)[\s:]+([A-Z][a-z]+(?:\s+[A-Z][a-z]+){1,2})\b")),
    ("API_KEY", re.compile(r"(?i)\b(?:Bearer\s+[A-Za-z0-9\-._~+/]+=*|sk-[A-Za-z0-9]{16,}|ghp_[A-Za-z0-9]{20,})\b")),
    ("EMAIL", re.compile(r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b")),
    ("PHONE", re.compile(r"(?<!\w)(?:\+\d{1,3}[\s.-]?)?(?:\(?\d{2,4}\)?[\s.-]?)?\d{3}[\s.-]\d{4}(?!\w)")),
    ("IPV4", re.compile(r"\b(?:(?:25[0-5]|2[0-4]\d|[01]?\d\d?)\.){3}(?:25[0-5]|2[0-4]\d|[01]?\d\d?)\b")),
]
_CC_CAND = re.compile(r"\b(?:\d[ -]*?){13,19}\b")


def redact_phi(text: str) -> Tuple[str, Dict[str, int]]:
    """Return (sanitized_text, category_counts). Never stores raw redacted substrings."""
    if not text:
        return text, {}
    out = text
    counts: Dict[str, int] = {}

    # Luhn-checked payment card redaction
    def _cc_repl(m: re.Match) -> str:
        raw = m.group(0)
        digits = re.sub(r"[^0-9]", "", raw)
        if _luhn_valid(digits):
            counts["CREDIT_CARD"] = counts.get("CREDIT_CARD", 0) + 1
            return "[REDACTED:CREDIT_CARD]"
        return raw

    out = _CC_CAND.sub(_cc_repl, out)
    for label, pat in _PATTERNS:
        def _repl(m: re.Match, lbl: str = label) -> str:
            counts[lbl] = counts.get(lbl, 0) + 1
            return f"[REDACTED:{lbl}]"
        out = pat.sub(_repl, out)
    return out, counts
