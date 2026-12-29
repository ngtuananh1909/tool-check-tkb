"""HTTP iCal-based crawler for TDTU Moodle eLearning calendar exports."""

from __future__ import annotations

import datetime as dt
import logging
import re
from urllib.parse import parse_qs, urlparse
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

import requests

from elearning.crawler import DeadlineCrawlResult
from elearning.exceptions import (
    ElearningAuthError,
    ElearningCrawlError,
    ElearningError,
)
from elearning.mapper import (
    classify_event_kind,
    clean_activity_name,
    normalize_deadline_item,
)

logger = logging.getLogger(__name__)

_URL_PATTERN = re.compile(r"https?://[^\s<>\"'\\]+")
_ACTIONABLE_KINDS = frozenset({"due", "quiz_close"})


def compute_ical_window(
    url: str,
    ref_dt: dt.datetime | None = None,
    tz: ZoneInfo | None = None,
) -> tuple[dt.datetime, dt.datetime]:
    """Compute the half-open reconciliation window [window_start, window_end) for an iCal URL.

    Matches Moodle's ``preset_time`` query parameter so calendar reconciliation
    never deletes existing deadlines outside the feed's configured horizon.
    """
    app_tz = tz or ZoneInfo("Asia/Ho_Chi_Minh")
    now = (ref_dt or dt.datetime.now(app_tz)).astimezone(app_tz).replace(microsecond=0)

    parsed = urlparse(str(url or "").strip())
    preset = (parse_qs(parsed.query).get("preset_time") or [""])[0].strip().lower()

    monday_this_week = (now - dt.timedelta(days=now.weekday())).replace(
        hour=0, minute=0, second=0, microsecond=0
    )

    if preset == "weeknow":
        return now, monday_this_week + dt.timedelta(days=7)

    if preset == "weeknext":
        start = monday_this_week + dt.timedelta(days=7)
        return start, start + dt.timedelta(days=7)

    if preset == "monthnow":
        next_month = _add_months_start(now.year, now.month, 1, app_tz)
        return now, next_month

    if preset == "monthnext":
        start = _add_months_start(now.year, now.month, 1, app_tz)
        end = _add_months_start(now.year, now.month, 2, app_tz)
        return start, end

    # Moodle's recentupcoming (and unknown/missing presets) defaults to ~60 days ahead.
    return now, now + dt.timedelta(days=60)


def _add_months_start(year: int, month: int, delta_months: int, tz: ZoneInfo) -> dt.datetime:
    total = (year * 12 + (month - 1)) + delta_months
    target_year, target_month_zero = divmod(total, 12)
    return dt.datetime(target_year, target_month_zero + 1, 1, 0, 0, 0, tzinfo=tz)


def _unfold_ical_lines(raw_text: str) -> list[str]:
    """Unfold RFC 5545 folded lines (CRLF/LF followed by a single space or tab)."""
    normalized = raw_text.replace("\r\n", "\n").replace("\r", "\n")
    unfolded = re.sub(r"\n[ \t]", "", normalized)
    return unfolded.split("\n")


def _unescape_ical_text(value: str) -> str:
    """Unescape RFC 5545 text escapes in property values."""
    return (
        value.replace("\\n", "\n")
        .replace("\\N", "\n")
        .replace("\\,", ",")
        .replace("\\;", ";")
        .replace("\\\\", "\\")
        .strip()
    )


def _parse_ical_datetime(raw_value: str, params: dict[str, str], app_tz: ZoneInfo) -> dt.datetime:
    """Parse an iCal DTSTART value into a timezone-aware datetime in app_tz."""
    val = raw_value.strip()
    if not val:
        raise ElearningCrawlError("Empty DTSTART value in iCal event")

    if val.endswith("Z"):
        try:
            utc_dt = dt.datetime.strptime(val, "%Y%m%dT%H%M%SZ").replace(tzinfo=dt.timezone.utc)
            return utc_dt.astimezone(app_tz)
        except ValueError as exc:
            raise ElearningCrawlError(f"Invalid UTC DTSTART format: {val!r}") from exc

    if "T" in val:
        try:
            naive = dt.datetime.strptime(val, "%Y%m%dT%H%M%S")
        except ValueError as exc:
            raise ElearningCrawlError(f"Invalid datetime DTSTART format: {val!r}") from exc

        tzid = params.get("TZID", "").strip()
        if tzid:
            try:
                source_tz = ZoneInfo(tzid)
            except ZoneInfoNotFoundError:
                source_tz = app_tz
        else:
            source_tz = app_tz
        return naive.replace(tzinfo=source_tz).astimezone(app_tz)

    # All-day date value (e.g. VALUE=DATE:20261230)
    try:
        date_only = dt.datetime.strptime(val, "%Y%m%d")
        return date_only.replace(hour=23, minute=59, second=0, tzinfo=app_tz)
    except ValueError as exc:
        raise ElearningCrawlError(f"Invalid date DTSTART format: {val!r}") from exc


def _extract_numeric_event_id(uid: str) -> str:
    """Extract numeric Moodle event ID from UID (e.g. '1001@elearning.tdtu.edu.vn')."""
    local_part = str(uid or "").strip().split("@", 1)[0].strip()
    if not local_part or not local_part.isdigit():
        raise ElearningCrawlError(f"Missing or non-numeric iCal UID: {uid!r}")
    return local_part


def _parse_vevents(raw_ics: str) -> list[dict[str, tuple[dict[str, str], str]]]:
    """Parse VEVENT blocks into property maps of {NAME: (params, unescaped_value)}."""
    events: list[dict[str, tuple[dict[str, str], str]]] = []
    current: dict[str, tuple[dict[str, str], str]] | None = None

    for line in _unfold_ical_lines(raw_ics):
        stripped = line.strip()
        if not stripped:
            continue
        if stripped == "BEGIN:VEVENT":
            current = {}
            continue
        if stripped == "END:VEVENT":
            if current is not None:
                events.append(current)
                current = None
            continue
        if current is None or ":" not in line:
            continue

        prop_part, raw_val = line.split(":", 1)
        parts = prop_part.split(";")
        prop_name = parts[0].strip().upper()
        params: dict[str, str] = {}
        for param in parts[1:]:
            if "=" in param:
                k, v = param.split("=", 1)
                params[k.strip().upper()] = v.strip().strip('"')

        current[prop_name] = (params, _unescape_ical_text(raw_val))

    return events


class IcalElearningCrawler:
    """HTTP client that fetches and normalizes Moodle iCal calendar exports."""

    def __init__(
        self,
        timeout_ms: int = 30000,
        timezone: str | ZoneInfo = "Asia/Ho_Chi_Minh",
    ):
        self.timeout_ms = timeout_ms
        if isinstance(timezone, ZoneInfo):
            self.tz = timezone
            self.timezone = timezone.key or "Asia/Ho_Chi_Minh"
        else:
            self.timezone = timezone
            self.tz = ZoneInfo(timezone)

    def crawl_deadlines(
        self,
        export_url: str,
        ref_dt: dt.datetime | None = None,
    ) -> DeadlineCrawlResult:
        """Fetch the Moodle iCal feed and return normalized deadline items.

        Fails closed on missing URL, auth rejection, HTML redirects, network
        errors, or malformed iCal payloads.
        """
        url = str(export_url or "").strip()
        if not url:
            raise ElearningAuthError("Missing EXPORT_CALENDAR URL for eLearning iCal crawl")

        window_start, window_end = compute_ical_window(url, ref_dt=ref_dt, tz=self.tz)

        try:
            response = requests.get(url, timeout=self.timeout_ms / 1000.0)
        except requests.RequestException as exc:
            raise ElearningCrawlError(f"Failed to fetch eLearning iCal feed: {exc}") from exc

        if response.status_code in (401, 403):
            raise ElearningAuthError(
                f"eLearning iCal export rejected authentication (HTTP {response.status_code})"
            )
        if response.status_code >= 400:
            raise ElearningCrawlError(
                f"eLearning iCal export returned HTTP {response.status_code}"
            )

        body = str(response.text or "")
        body_lower = body.lstrip()[:512].lower()
        if "<html" in body_lower or "<!doctype html" in body_lower or "/login/index.php" in body_lower:
            raise ElearningAuthError("eLearning iCal export returned an HTML login page; check authtoken")
        if "BEGIN:VCALENDAR" not in body:
            raise ElearningCrawlError("eLearning iCal export response is missing BEGIN:VCALENDAR")

        try:
            raw_events = _parse_vevents(body)
            unique_items: dict[str, dict] = {}

            for props in raw_events:
                uid_val = props.get("UID", ({}, ""))[1]
                event_id = _extract_numeric_event_id(uid_val)

                dtstart_entry = props.get("DTSTART")
                if dtstart_entry is None:
                    raise ElearningCrawlError(f"Missing DTSTART for moodle_event #{event_id}")
                due_dt = _parse_ical_datetime(dtstart_entry[1], dtstart_entry[0], self.tz)

                summary = props.get("SUMMARY", ({}, ""))[1]
                description = props.get("DESCRIPTION", ({}, ""))[1]
                course_name = props.get("CATEGORIES", ({}, ""))[1] or "Môn học"

                activity_url = props.get("URL", ({}, ""))[1]
                if not activity_url and description:
                    match = _URL_PATTERN.search(description)
                    if match:
                        activity_url = match.group(0)

                event_kind = classify_event_kind(summary, activity_url)
                if event_kind not in _ACTIONABLE_KINDS:
                    continue

                normalized = normalize_deadline_item(
                    {
                        "moodle_event_id": event_id,
                        "course_id": "",
                        "course_name": course_name,
                        "activity_name": clean_activity_name(summary),
                        "due_timestamp": int(due_dt.timestamp()),
                        "activity_url": activity_url,
                        "completion_status": "incomplete",
                        "event_kind": event_kind,
                    },
                    self.tz,
                )
                if window_start <= normalized["due_date_dt"] < window_end:
                    unique_items[event_id] = normalized

            items = sorted(unique_items.values(), key=lambda x: x["due_date_dt"])
            return DeadlineCrawlResult(
                items=items,
                window_start=window_start,
                window_end=window_end,
            )
        except ElearningError:
            raise
        except Exception as exc:
            raise ElearningCrawlError(f"Unexpected error parsing eLearning iCal feed: {exc}") from exc
