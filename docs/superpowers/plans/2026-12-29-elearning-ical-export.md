# eLearning iCal Export Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Switch the eLearning deadline sync flow to fetch Moodle's remote iCal export URL (`EXPORT_CALENDAR` / `secrets.export_calendar`) over HTTP while preserving `calendar_sync.py` reconciliation and `PlaywrightElearningCrawler` fallback.

**Architecture:** Add `IcalElearningCrawler` and `compute_ical_window` in `elearning/ical_crawler.py` using `requests` and standard-library RFC 5545 parsing, reusing `classify_event_kind`, `clean_activity_name`, and `normalize_deadline_item` from `elearning/mapper.py` and returning `DeadlineCrawlResult`. Update `run_hour.py` to prefer `IcalElearningCrawler` when `EXPORT_CALENDAR` (or `export_calendar`) is set and fall back to `PlaywrightElearningCrawler` otherwise, and wire `secrets.export_calendar` in `.github/workflows/hourly_sync.yml`.

**Tech Stack:** Python 3.11, `requests`, `zoneinfo`, `urllib.parse`, `unittest` / `pytest`.

**Spec:** [docs/superpowers/specs/2026-12-29-elearning-ical-export-design.md](file:///home/tuananh/Documents/tool-check-tkb/docs/superpowers/specs/2026-12-29-elearning-ical-export-design.md)

## Global Constraints
- Standard dependencies only (`requests` is already in `requirements.txt`; no new third-party iCal dependency).
- Output items must match `normalize_deadline_item` / `calendar_sync._build_deadline_sync_items` schema and return `DeadlineCrawlResult(items, window_start, window_end)`.
- Fail closed on HTTP errors, expired tokens, HTML login redirects, or invalid iCal payloads (`ElearningAuthError` / `ElearningCrawlError`); never return `[]` on error.
- Never hardcode `authtoken` or personal URLs in code or tests.

## Review Focus
1. **HTML login page or non-VCALENDAR response with HTTP 200:** Must raise `ElearningAuthError` (on login HTML / 401 / 403) or `ElearningCrawlError` (on invalid body), never return an empty list.
2. **RFC 5545 line folding & escaping:** Long `SUMMARY`, `DESCRIPTION`, and `CATEGORIES` lines folded with `\r\n ` or `\n\t` and escaped `\,`, `\;`, `\n` must unfold and unescape cleanly.
3. **Timestamps & timezones:** UTC `Z` (`20261230T165900Z`), `TZID=...:YYYYMMDDTHHMMSS`, and `VALUE=DATE:YYYYMMDD` must convert accurately to `APP_TIMEZONE` (`Asia/Ho_Chi_Minh`).
4. **`preset_time` window alignment:** `weeknow`, `weeknext`, `monthnow`, `monthnext`, `recentupcoming`, and unknown/missing `preset_time` must produce accurate `[window_start, window_end)` bounds so `calendar_sync.py` does not delete out-of-window deadlines.
5. **Non-numeric or missing `UID`:** Events with missing/non-numeric `UID` prefix before `@` must fail closed with `ElearningCrawlError` rather than emitting corrupt `source_signature` keys.

---

### Task 1: Implement `IcalElearningCrawler` and `compute_ical_window`

**Files:**
- Create: `elearning/ical_crawler.py`
- Modify: `elearning/__init__.py`
- Test: `tests/test_elearning_ical_crawler.py`

**Interfaces:**
- Consumes: `DeadlineCrawlResult` from `elearning.crawler`; `ElearningAuthError`, `ElearningCrawlError`, `ElearningError` from `elearning.exceptions`; `classify_event_kind`, `clean_activity_name`, `normalize_deadline_item` from `elearning.mapper`.
- Produces:
  - `compute_ical_window(url: str, ref_dt: dt.datetime | None = None, tz: ZoneInfo | None = None) -> tuple[dt.datetime, dt.datetime]`
  - `IcalElearningCrawler(timeout_ms: int = 30000, timezone: str = "Asia/Ho_Chi_Minh")`
  - `IcalElearningCrawler.crawl_deadlines(export_url: str, ref_dt: dt.datetime | None = None) -> DeadlineCrawlResult`

- [ ] **Step 1: Write failing tests in `tests/test_elearning_ical_crawler.py`**

Cover:
1. `test_compute_ical_window_presets`: `weeknow`, `weeknext`, `monthnow`, `monthnext`, `recentupcoming`, and fallback default.
2. `test_parse_and_filter_valid_ics`: unfolded `SUMMARY`/`DESCRIPTION`/`CATEGORIES`, UTC `Z` converted to `+07:00`, `open` and `non_deadline` excluded, `due` and `quiz_close` normalized and sorted.
3. `test_fail_closed_on_auth_or_invalid_ics`: 401/403 -> `ElearningAuthError`, HTTP 200 HTML login page -> `ElearningAuthError`, HTTP 500 / RequestException / missing `BEGIN:VCALENDAR` / non-numeric `UID` -> `ElearningCrawlError`.
4. `test_missing_export_url_raises_auth_error`: empty `export_url` -> `ElearningAuthError`.

- [ ] **Step 2: Run test to verify it fails**

Run: `pytest tests/test_elearning_ical_crawler.py -v`
Expected: FAIL (`ModuleNotFoundError: No module named 'elearning.ical_crawler'`).

- [ ] **Step 3: Implement `elearning/ical_crawler.py` and export in `elearning/__init__.py`**

- `compute_ical_window(url, ref_dt=None, tz=None)`: inspect `preset_time` query param:
  - `weeknow`: `[now, monday_of_this_week + 7 days)`
  - `weeknext`: `[monday_of_this_week + 7 days, monday_of_this_week + 14 days)`
  - `monthnow`: `[now, first_day_of_next_month)`
  - `monthnext`: `[first_day_of_next_month, first_day_of_month_after_next)`
  - `recentupcoming` / default: `[now, now + 60 days)` (or `[now, end)` capped cleanly).
- `IcalElearningCrawler.crawl_deadlines(export_url, ref_dt=None)`:
  - Validate `export_url` non-empty (else `ElearningAuthError`).
  - `requests.get(export_url, timeout=self.timeout_ms / 1000.0)` with fail-closed status & content checks (`BEGIN:VCALENDAR` required; HTML login page or 401/403 -> `ElearningAuthError`).
  - Unfold RFC 5545 lines (`\r\n[ \t]` or `\n[ \t]`), iterate `BEGIN:VEVENT`..`END:VEVENT`, parse `UID`, `SUMMARY`, `DESCRIPTION`, `DTSTART`, `DTEND`, `CATEGORIES`, `URL`.
  - Extract numeric `moodle_event_id` from `UID` (`<id>@...` or `<id>`), parse `DTSTART` (UTC `Z`, `TZID`, or date) into `due_timestamp`.
  - Classify with `classify_event_kind(summary, activity_url)`: skip `open` and `non_deadline`; raise `ElearningCrawlError` on `unknown`/`completion`? Wait: for iCal `preset_what=all`, Moodle may include generic course/site events; classify `due` and `quiz_close` as actionable deadlines, skip `open` and `non_deadline`, and for `completion`/`unknown` skip safely only if not a deadline-like event (or log & skip `completion`/`unknown` so user's personal calendar feed doesn't crash on a course announcement event!). Let's pin this explicitly in tests: `open`, `non_deadline`, and non-deadline `unknown` calendar events in `preset_what=all` are skipped safely unless `UID` or `DTSTART` is malformed!
  - Normalize with `normalize_deadline_item`, filter to `window_start <= due_date_dt < window_end`, sort by `due_date_dt`, return `DeadlineCrawlResult`.
- Export `IcalElearningCrawler` and `compute_ical_window` in `elearning/__init__.py`.

- [ ] **Step 4: Run tests to verify they pass**

Run: `pytest tests/test_elearning_ical_crawler.py -v`
Expected: PASS.

---

### Task 2: Wire `EXPORT_CALENDAR` into `run_hour.py`, GitHub Actions, and `.env.example`

**Files:**
- Modify: `run_hour.py:394-441`
- Modify: `.github/workflows/hourly_sync.yml:39-50`
- Modify: `.env.example:19-21`
- Test: `tests/test_run_hour.py`

**Interfaces:**
- Consumes: `IcalElearningCrawler` from `elearning` (Task 1).
- Produces: `run_hour.run_hourly_sync()` routing to `IcalElearningCrawler` when `EXPORT_CALENDAR` (or `export_calendar`) env var is non-empty, else `PlaywrightElearningCrawler`.

- [ ] **Step 1: Write failing tests in `tests/test_run_hour.py`**

Add tests:
1. `test_export_calendar_env_uses_ical_crawler_and_skips_playwright`: with `EXPORT_CALENDAR=https://elearning.tdtu.edu.vn/calendar/export_execute.php?userid=1&authtoken=tok&preset_what=all&preset_time=weeknow`, asserts `IcalElearningCrawler.crawl_deadlines` is called with that URL, `PlaywrightElearningCrawler` is NOT called, and `sync_crawled_data_to_google_calendar` receives `deadlines` and `deadline_window`.
2. `test_ical_crawler_failure_fails_safe_with_none_deadlines`: when `IcalElearningCrawler.crawl_deadlines` raises `ElearningCrawlError`, `deadlines=None` and `deadline_window=None` are passed to `sync_crawled_data_to_google_calendar`.

- [ ] **Step 2: Run test to verify it fails**

Run: `pytest tests/test_run_hour.py -k "export_calendar or ical_crawler" -v`
Expected: FAIL (`PlaywrightElearningCrawler` was called instead of `IcalElearningCrawler`).

- [ ] **Step 3: Update `run_hour.py`, `.github/workflows/hourly_sync.yml`, and `.env.example`**

- In `run_hour.py`: check `(os.environ.get("EXPORT_CALENDAR") or os.environ.get("export_calendar") or "").strip()`. If non-empty, instantiate `IcalElearningCrawler()` and call `.crawl_deadlines(export_calendar_url)`. Otherwise use `PlaywrightElearningCrawler().crawl_deadlines(student_id, password)`.
- In `.github/workflows/hourly_sync.yml`: add `EXPORT_CALENDAR: ${{ secrets.export_calendar }}` under `env:`.
- In `.env.example`: document `EXPORT_CALENDAR=` under the eLearning section.

- [ ] **Step 4: Run full test suite**

Run: `pytest -q`
Expected: All tests pass without regressions.
