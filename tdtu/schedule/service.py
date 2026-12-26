"""
Schedule service for orchestrating HTTP timetable retrieval and semester selection.
"""

import datetime as dt
import logging
from typing import Any

from tdtu.client import TDTUClient
from tdtu.exceptions import TDTUProtocolError
from tdtu.schedule.parser import (
    _deduplicate_schedule,
    parse_active_semester,
    parse_semester_options,
    parse_week_start,
    parse_weekly_grid_table,
)
from tdtu.semester import (
    find_next_semester_options,
    is_near_semester_end,
    resolve_target_semester,
)

logger = logging.getLogger(__name__)


def get_current_semester_http(client: TDTUClient) -> str:
    """Retrieve current active semester string from portal via HTTP."""
    page = client.open_schedule_page()
    semester = parse_active_semester(page.html)
    if not semester:
        raise TDTUProtocolError("Active semester string could not be resolved from portal page")
    logger.info("[tdtu.schedule] Active semester resolved: %s", semester)
    return semester


def _select_and_verify_semester(page: Any, target_sem: str) -> dict[str, Any]:
    """Select semester via ThoiKhoaBieu1$cboHocKy postback and strictly verify selection."""
    options = parse_semester_options(page.html)
    if not options:
        raise TDTUProtocolError(f"Requested schedule semester {target_sem!r} but dropdown control is missing on page")

    target_opt = None
    for opt in options:
        if opt["value"] == target_sem or target_sem.lower() in opt["text"].lower():
            target_opt = opt
            break

    if not target_opt:
        raise TDTUProtocolError(f"Requested schedule semester {target_sem!r} not found in dropdown options")

    if not target_opt.get("selected"):
        logger.info("[tdtu.schedule] Switching semester to: %s (value=%s)", target_opt["text"], target_opt["value"])
        page.postback(
            event_target="ThoiKhoaBieu1$cboHocKy",
            extra={"ThoiKhoaBieu1$cboHocKy": target_opt["value"]},
        )

    options_after = parse_semester_options(page.html)
    if not options_after:
        raise TDTUProtocolError("Schedule semester select control missing after postback")
    selected_opt = next((o for o in options_after if o.get("selected")), None)
    if not selected_opt:
        raise TDTUProtocolError("No schedule semester option is currently selected after postback")

    sem_val = selected_opt["value"]
    sem_txt = selected_opt["text"].strip()
    matched = (
        sem_val == target_sem
        or target_sem.lower() in sem_txt.lower()
        or sem_val == target_opt["value"]
    )
    if not matched:
        raise TDTUProtocolError(
            f"Schedule semester postback failed to select {target_sem!r} (currently selected: {sem_txt!r}, value={sem_val!r})"
        )
    return selected_opt


def _crawl_weekly_schedule(
    page: Any,
    sid: str,
    max_weeks: int | None,
    expected_week_start: dt.date | None,
) -> list[dict[str, Any]]:
    """Switch to weekly view and crawl up to max_weeks consecutive weeks."""
    if "radXemTKBTheoTuan" not in page.html:
        raise TDTUProtocolError("Weekly schedule control 'radXemTKBTheoTuan' missing from schedule page")

    logger.info("[tdtu.schedule] Switching to weekly view...")
    page.postback(
        event_target="ThoiKhoaBieu1$radXemTKBTheoTuan",
        extra={"ThoiKhoaBieu1$radChonLua": "radXemTKBTheoTuan"},
    )

    week_entries = parse_weekly_grid_table(page.html, student_id=sid)
    if week_entries is None:
        raise TDTUProtocolError("Weekly schedule grid table missing or malformed on initial weekly view page")
    first_week_start = parse_week_start(page.html)
    if expected_week_start is not None and first_week_start != expected_week_start:
        raise TDTUProtocolError(
            f"Schedule starts at {first_week_start}, expected {expected_week_start}"
        )

    entries: list[dict[str, Any]] = list(week_entries)

    weeks_to_fetch = max_weeks if (max_weeks and max_weeks > 1) else 1
    for week_idx in range(1, weeks_to_fetch):
        if "btnTuanSau" not in page.html:
            raise TDTUProtocolError(f"Cannot reach schedule week +{week_idx}; next-week control is missing")
        logger.debug("[tdtu.schedule] Navigating to week +%d via btnTuanSau", week_idx)
        page.postback(
            event_target="ThoiKhoaBieu1$btnTuanSau",
            extra={"ThoiKhoaBieu1$btnTuanSau": ">>"},
        )
        actual_week_start = parse_week_start(page.html)
        expected_next_week = first_week_start + dt.timedelta(weeks=week_idx)
        if actual_week_start != expected_next_week:
            raise TDTUProtocolError(
                f"Schedule week +{week_idx} starts at {actual_week_start}, expected {expected_next_week}"
            )
        w_entries = parse_weekly_grid_table(page.html, student_id=sid)
        if w_entries is None:
            raise TDTUProtocolError(f"Weekly schedule grid table missing or malformed on week +{week_idx} postback page")
        entries.extend(w_entries)

    return _deduplicate_schedule(entries)


def fetch_schedule_http(
    client: TDTUClient,
    selected_semester: str | None = None,
    max_weeks: int | None = None,
    expected_week_start: dt.date | None = None,
) -> list[dict[str, Any]]:
    """
    Fetch schedule entries via authenticated HTTP.
    Optionally switches semester if selected_semester or TARGET_SEMESTER is specified.
    Near semester end, automatically tries next semester(s) if the current one is empty.
    Weekly view is authoritative: raises TDTUProtocolError if weekly control is missing
    or grid table is missing/malformed.
    """
    page = client.open_schedule_page()
    sid = client.student_id
    target_sem = resolve_target_semester(selected_semester)

    if target_sem:
        _select_and_verify_semester(page, target_sem)
        deduped = _crawl_weekly_schedule(page, sid, max_weeks, expected_week_start=None)
        logger.info("[tdtu.schedule] Fetched %d weekly schedule entries via HTTP", len(deduped))
        return deduped

    initial_options = parse_semester_options(page.html)
    deduped = _crawl_weekly_schedule(page, sid, max_weeks, expected_week_start=expected_week_start)

    if len(deduped) == 0 and is_near_semester_end():
        options = parse_semester_options(page.html) or initial_options
        current_opt = next((o for o in options if o.get("selected")), None)
        for candidate in find_next_semester_options(options, current_opt):
            _select_and_verify_semester(page, candidate["value"])
            cand_entries = _crawl_weekly_schedule(page, sid, max_weeks, expected_week_start=None)
            if cand_entries:
                logger.info(
                    "[tdtu.schedule] Auto-switched near semester end to %s (%d entries)",
                    candidate["text"],
                    len(cand_entries),
                )
                return cand_entries
        return []

    logger.info("[tdtu.schedule] Fetched %d weekly schedule entries via HTTP", len(deduped))
    return deduped
