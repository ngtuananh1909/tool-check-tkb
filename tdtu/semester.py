"""
Shared semester resolution and near-end-of-semester auto-advance helpers.
"""

from __future__ import annotations

import datetime as dt
import os
import re
import unicodedata

import time_utils


def resolve_target_semester(selected_semester: str | None = None) -> str | None:
    """Resolve explicit semester from argument or TARGET_SEMESTER env var, trimming whitespace."""
    return (selected_semester or "").strip() or (os.environ.get("TARGET_SEMESTER") or "").strip() or None


def is_near_semester_end(today: dt.date | None = None) -> bool:
    """Return True during typical TDTU semester transition months (May, July, December)."""
    ref_date = today if today is not None else time_utils.local_today()
    return ref_date.month in (5, 7, 12)


def _normalize_semester_text(text: str) -> str:
    """Lowercase and strip Vietnamese accents from semester text."""
    replaced = text.replace("đ", "d").replace("Đ", "D")
    nfkd = unicodedata.normalize("NFKD", replaced)
    without_accents = "".join(ch for ch in nfkd if not unicodedata.combining(ch))
    return without_accents.lower()


def _parse_semester_label(text: str) -> tuple[str, int, int] | None:
    """Parse (kind, start_year, end_year) from a semester label such as 'HK1/2026-2027' or 'HK Hè/2025-2026'."""
    if not text:
        return None
    normalized = _normalize_semester_text(text)
    year_match = re.search(r"(\d{4})\D*(\d{4})", normalized)
    if not year_match:
        return None
    start_year = int(year_match.group(1))
    end_year = int(year_match.group(2))

    compact = re.sub(r"[\s/\-_]+", "", normalized)
    if "duthinh" in compact:
        return None
    if "hk1" in compact or "hocky1" in compact:
        kind = "hk1"
    elif "hk2" in compact or "hocky2" in compact:
        kind = "hk2"
    elif (
        "hkhe" in compact
        or "hockyhe" in compact
        or "semesterhe" in compact
        or "hk3" in compact
        or re.search(r"\bhe\b", normalized)
    ):
        kind = "he"
    else:
        return None

    return (kind, start_year, end_year)


def _infer_semester_from_date(today: dt.date) -> tuple[str, int, int]:
    """Infer current (kind, start_year, end_year) from calendar month."""
    y = today.year
    if 1 <= today.month <= 5:
        return ("hk2", y - 1, y)
    if 6 <= today.month <= 7:
        return ("he", y - 1, y)
    return ("hk1", y, y + 1)


def find_next_semester_options(
    options: list[dict[str, str]],
    current_opt: dict[str, str] | None,
    today: dt.date | None = None,
) -> list[dict[str, str]]:
    """Return matching next-semester dropdown options in priority order."""
    if not options:
        return []

    ref_date = today if today is not None else time_utils.local_today()
    parsed = _parse_semester_label(current_opt.get("text", "")) if current_opt else None
    kind, start_year, end_year = parsed if parsed is not None else _infer_semester_from_date(ref_date)

    if kind == "hk1":
        candidates = [("hk2", start_year, end_year)]
    elif kind == "hk2":
        candidates = [("he", start_year, end_year), ("hk1", start_year + 1, end_year + 1)]
    else:  # "he"
        candidates = [("hk1", start_year + 1, end_year + 1)]

    current_val = current_opt.get("value") if current_opt else None
    matches: list[dict[str, str]] = []
    for cand in candidates:
        for opt in options:
            if current_val is not None and opt.get("value") == current_val:
                continue
            if _parse_semester_label(opt.get("text", "")) == cand:
                matches.append(opt)
                break
    return matches
