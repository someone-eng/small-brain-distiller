"""
Quality gate for distilled samples.

Deterministic rule-based scorer. No LLM calls — reproducible and free.
A sample is kept only if every rule passes; rejected samples are written
to a separate file with the failing reason codes, so you can inspect
them before tightening or loosening the rules.

Borrowed idea from dot-skill/tools/research/quality_check.py: fail loudly
with a reason code rather than silently dropping.
"""

from __future__ import annotations
from dataclasses import dataclass
from typing import Callable
import re

from .schema import SFTSample


@dataclass
class QualityReport:
    passed: bool
    reasons: list[str]            # failing reason codes (empty if passed)
    signals: dict                 # raw signal values for debugging


# ── Rules ────────────────────────────────────────────────────────────────
# Each rule returns (ok: bool, signal_value).

_REFUSAL_MARKERS = [
    r"i (?:can|cannot|can't|won't) (?:help|do|assist)",
    r"as an ai",
    r"抱歉[，,]\s*(?:我无法|我不能)",
    r"i'?m sorry, but",
]
_REFUSAL_RE = re.compile("|".join(_REFUSAL_MARKERS), re.I)

# Minimum useful response length (chars) and maximum sanity cap.
MIN_RESPONSE_CHARS = 80
MAX_RESPONSE_CHARS = 8000
MIN_USER_CHARS = 10


def _rule_response_length(s: SFTSample) -> tuple[bool, int]:
    n = len(s.messages[-1].content)
    return MIN_RESPONSE_CHARS <= n <= MAX_RESPONSE_CHARS, n


def _rule_user_length(s: SFTSample) -> tuple[bool, int]:
    n = len(s.messages[0].content)
    return n >= MIN_USER_CHARS, n


def _rule_has_structure(s: SFTSample) -> tuple[bool, bool]:
    """Assistant response must carry some structure. If a skeleton dict
    is present, the constructor has already validated it via
    `Skeleton.is_complete()` — trust that signal. Otherwise fall back
    to demanding visible numbered steps in the raw text."""
    skeleton = s.metadata.get("skeleton")
    if isinstance(skeleton, dict) and skeleton:
        return True, True
    body = s.messages[-1].content
    has_numbered = len(re.findall(r"^\s*\d+\.\s+", body, re.MULTILINE)) >= 3
    return has_numbered, has_numbered


def _rule_no_refusal(s: SFTSample) -> tuple[bool, bool]:
    """Check both the rendered response AND the raw teacher output — skeleton
    rendering can strip a refusal tail, so we must scan the original too."""
    raw = s.metadata.get("raw_response", "")
    hit = bool(_REFUSAL_RE.search(s.messages[-1].content) or
               (isinstance(raw, str) and _REFUSAL_RE.search(raw)))
    return not hit, hit


def _rule_role_alternation(s: SFTSample) -> tuple[bool, bool]:
    roles = [m.role for m in s.messages]
    ok = len(roles) >= 2 and roles[0] == "user" and roles[1] == "assistant"
    return ok, ok


RULES: list[tuple[str, Callable[[SFTSample], tuple[bool, object]]]] = [
    ("response_length",  _rule_response_length),
    ("user_length",      _rule_user_length),
    ("has_structure",    _rule_has_structure),
    ("no_refusal",       _rule_no_refusal),
    ("role_alternation", _rule_role_alternation),
]


def score(sample: SFTSample) -> QualityReport:
    reasons: list[str] = []
    signals: dict = {}
    for name, rule in RULES:
        ok, sig = rule(sample)
        signals[name] = sig
        if not ok:
            reasons.append(name)
    return QualityReport(passed=not reasons, reasons=reasons, signals=signals)


def dedup(samples: list[SFTSample]) -> tuple[list[SFTSample], list[tuple[SFTSample, str]]]:
    """Drop exact-id duplicates. Returns (unique, dropped_with_reason)."""
    seen: set[str] = set()
    unique: list[SFTSample] = []
    dropped: list[tuple[SFTSample, str]] = []
    for s in samples:
        if s.id in seen:
            dropped.append((s, "duplicate_id"))
            continue
        seen.add(s.id)
        unique.append(s)
    return unique, dropped
