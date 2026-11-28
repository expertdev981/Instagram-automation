"""Kids' content safety: deterministic text checks (lexicon, IP, PII, engagement bait)."""
from __future__ import annotations

import re
from functools import lru_cache
from pathlib import Path

from ..schemas import Finding

_DIR = Path(__file__).parent

ENGAGEMENT_BAIT = [
    r"\bcomment (below|down)\b", r"\btag (a|your) friends?\b", r"\blike and subscribe\b", r"\bsmash (that|the) like\b",
    r"\bclick the link\b", r"\blink in bio\b", r"\bbuy now\b", r"\bdon'?t forget to subscribe\b", r"\bshare this with\b",
    r"\bask your parents? (to|for)\b", r"\btell us your (name|age|address|school)\b",
]
PII = [
    (r"[\w.+-]+@[\w-]+\.[\w.]+", "email address"),
    (r"(?<!\d)(?:\+?\d[\d\s-]{8,}\d)(?!\d)", "phone number"),
    (r"https?://\S+|www\.\S+", "URL"),
]


@lru_cache(maxsize=1)
def _lexicon() -> list[tuple[str, re.Pattern[str]]]:
    out = []
    for line in (_DIR / "lexicon.txt").read_text().splitlines():
        if not line.strip() or line.startswith("#"):
            continue
        sev, term = line.split("\t", 1)
        out.append((sev, re.compile(rf"\b{re.escape(term.strip())}\b", re.I)))
    return out


@lru_cache(maxsize=1)
def _ip_terms() -> list[re.Pattern[str]]:
    terms = [t.strip() for t in (_DIR / "ip_blocklist.txt").read_text().splitlines() if t.strip() and not t.startswith("#")]
    return [re.compile(rf"(?<!\w){re.escape(t)}(?!\w)", re.I) for t in terms]


def scan_text(text: str, where: str = "", stage: str | None = None, scene_id: str | None = None,
              allow_urls: bool = False) -> list[Finding]:
    findings: list[Finding] = []
    for sev, pat in _lexicon():
        if m := pat.search(text):
            findings.append(Finding(check="lexicon", severity=sev, message=f"{where}: contains '{m.group(0)}'",
                                    stage=stage, scene_id=scene_id))
    for pat in _ip_terms():
        if m := pat.search(text):
            findings.append(Finding(check="ip_blocklist", severity="critical",
                                    message=f"{where}: protected IP term '{m.group(0)}'", stage=stage, scene_id=scene_id))
    for pat in ENGAGEMENT_BAIT:
        if m := re.search(pat, text, re.I):
            findings.append(Finding(check="engagement_bait", severity="critical",
                                    message=f"{where}: engagement bait '{m.group(0)}'", stage=stage, scene_id=scene_id))
    for pat, label in PII:
        if label == "URL" and allow_urls:
            continue
        if re.search(pat, text):
            findings.append(Finding(check="personal_data", severity="critical", message=f"{where}: contains {label}",
                                    stage=stage, scene_id=scene_id))
    return findings


def is_clean(text: str) -> bool:
    return not any(f.severity == "critical" for f in scan_text(text))


def reading_level_ok(sentences: list[str], age_band: str) -> tuple[bool, str]:
    """Heuristic: average words/sentence and long-word ratio per age band."""
    limits = {"2-4": (11, 0.12), "5-8": (15, 0.18), "8-10": (19, 0.24)}
    max_avg, max_long = limits.get(age_band, (15, 0.18))
    words = [w for s in sentences for w in re.findall(r"[A-Za-z']+", s)]
    if not words:
        return True, "no text"
    avg = len(words) / max(1, len(sentences))
    long_ratio = sum(1 for w in words if len(w) >= 9) / len(words)
    ok = avg <= max_avg and long_ratio <= max_long
    return ok, f"avg {avg:.1f} words/sentence (max {max_avg}), long-word ratio {long_ratio:.2f} (max {max_long})"
