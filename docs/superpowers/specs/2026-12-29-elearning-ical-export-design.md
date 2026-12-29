# Design: eLearning Deadline Sync via Moodle iCal Export (`export_calendar`)

**Date:** 2026-12-29
**Size:** Small change
**Status:** Proposed (awaiting Gate A approval)

## Intent & Why
Replace the heavy Playwright login + DOM crawl for eLearning deadlines with a fast, reliable HTTP `GET` to Moodle's `calendar/export_execute.php` iCal feed URL configured via GitHub Actions Secret `export_calendar` (and env var `EXPORT_CALENDAR`).

## Goals, Non-Goals, Anti-Goals
- **Goals:**
  - Read the Moodle iCal URL from `EXPORT_CALENDAR` (and fallback-read lowercase `export_calendar` if set locally), mapped from `${{ secrets.export_calendar }}` in `.github/workflows/hourly_sync.yml`.
  - Parse RFC 5545 `.ics` events (`VEVENT`), normalize timestamps to `APP_TIMEZONE` (`Asia/Ho_Chi_Minh`), classify/filter out non-deadline & opening events, and emit the exact `DeadlineCrawlResult` contract expected by `calendar_sync.py`.
  - Compute `deadline_window` accurately from the URL's `preset_time` parameter (`weeknow`, `weeknext`, `monthnow`, `monthnext`, `recentupcoming`, or safe fallback) so `calendar_sync.py` reconciles only within the feed's authoritative horizon.
  - Keep `PlaywrightElearningCrawler` as fallback in `run_hour.py` when `EXPORT_CALENDAR` is unset/blank.
- **Non-Goals:**
  - Checking assignment/quiz submission status (not present in `.ics` feeds).
  - Replacing portal/eLearning exam crawlers or removing Playwright from the repo.
- **Anti-Goals:**
  - Never hardcode `authtoken` or personal URLs in code/tests.
  - Never return an empty list on HTTP/network/HTML-login errors (must fail closed with `ElearningCrawlError` / `ElearningAuthError` so `calendar_sync.py` preserves existing Google Calendar events).

## Constraints
- Standard dependencies only (`requests` is already in `requirements.txt`; no new third-party iCal library needed for Moodle's clean RFC 5545 `VEVENT` format).
- Must match `calendar_sync._build_deadline_sync_items` and `normalize_deadline_item` dict schema (`moodle_event_id`, `course_id`, `course_name`, `activity_name`, `due_date`, `due_date_dt`, `activity_url`, `completion_status`, `event_kind`, `source_signature`).
- Note: Moodle `.ics` `UID` is `<event_id>@elearning.tdtu.edu.vn` and `CATEGORIES` is the course name; `DESCRIPTION` may contain plain text rather than an activity URL, so `activity_url` can be extracted if present or default to `""` (compatible with `calendar_sync.py`).

## Approaches Considered
1. **Approach A (Selected): `IcalElearningCrawler` via HTTP + `PlaywrightElearningCrawler` fallback** — Fast, zero-login HTTP fetch when `EXPORT_CALENDAR` is configured, full backward compatibility when unset, and clean separation of concerns.
2. **Approach B (Rejected): Hybrid iCal + Playwright submission check** — Still requires Moodle login, browser launch, and session handling, negating the main reliability and speed benefits.
3. **Approach C (Rejected): Remove `PlaywrightElearningCrawler` completely** — Breaks backward compatibility when `EXPORT_CALENDAR` is not yet set and breaks existing Playwright tests unnecessarily.

## Architecture & Changes
1. **`elearning/ical_crawler.py` (new):**
   - `compute_ical_window(url, ref_dt=None, tz=None) -> tuple[dt.datetime, dt.datetime]`: parses `preset_time` query param (`weeknow`, `weeknext`, `monthnow`, `monthnext`, `recentupcoming`) relative to `ref_dt` in `tz`.
   - `IcalElearningCrawler`: fetches `.ics` via `requests.get`, validates `BEGIN:VCALENDAR` (raising `ElearningAuthError` on 401/403 or login HTML redirect, `ElearningCrawlError` on other HTTP/parse failures), unfolds lines, parses `VEVENT` properties (`UID`, `SUMMARY`, `DESCRIPTION`, `DTSTART`, `DTEND`, `CATEGORIES`, `URL`), filters with `classify_event_kind` (keeping `due`, `quiz_close`, and `completion` if deadline-like; excluding `open` and `non_deadline`), normalizes via `normalize_deadline_item`, filters to `[window_start, window_end)`, sorts by `due_date_dt`, and returns `DeadlineCrawlResult`.
2. **`elearning/__init__.py`:** Export `IcalElearningCrawler` and `compute_ical_window`.
3. **`run_hour.py`:** If `EXPORT_CALENDAR` (or `export_calendar`) env var is non-empty, use `IcalElearningCrawler().crawl_deadlines(export_url)`; otherwise use `PlaywrightElearningCrawler().crawl_deadlines(student_id, password)`.
4. **`.github/workflows/hourly_sync.yml` & `.env.example`:** Add `EXPORT_CALENDAR: ${{ secrets.export_calendar }}` to `hourly_sync.yml` env and document `EXPORT_CALENDAR=` in `.env.example`.
5. **`tests/test_elearning_ical_crawler.py` & `tests/test_run_hour.py`:** Comprehensive unit tests for RFC 5545 parsing, timezone conversion, `preset_time` windows, fail-closed error handling, and `run_hour.py` routing.

## Left to the Builder
- Exact regex/helper details for extracting `moodle_event_id` from `UID` and optional URL from `DESCRIPTION`.
- Exact handling of `SUMMARY` prefixes/suffixes in Vietnamese/English Moodle `.ics` exports.
