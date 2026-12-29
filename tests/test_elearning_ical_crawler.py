"""Unit tests for the HTTP iCal eLearning deadline crawler."""

from __future__ import annotations

import datetime as dt
import unittest
from unittest.mock import MagicMock, patch
from zoneinfo import ZoneInfo

import requests

from elearning.exceptions import ElearningAuthError, ElearningCrawlError
from elearning.ical_crawler import IcalElearningCrawler, compute_ical_window

APP_TZ = ZoneInfo("Asia/Ho_Chi_Minh")


def _make_response(
    status_code: int = 200,
    text: str = "",
    headers: dict[str, str] | None = None,
) -> MagicMock:
    resp = MagicMock()
    resp.status_code = status_code
    resp.text = text
    resp.headers = headers or {"Content-Type": "text/calendar; charset=utf-8"}
    return resp


class TestComputeIcalWindow(unittest.TestCase):
    def setUp(self) -> None:
        # Tuesday 2026-12-29 10:00:00 +07:00
        self.ref_dt = dt.datetime(2026, 12, 29, 10, 0, 0, tzinfo=APP_TZ)

    def test_weeknow_preset(self) -> None:
        url = "https://elearning.tdtu.edu.vn/calendar/export_execute.php?userid=1&authtoken=tok&preset_what=all&preset_time=weeknow"
        start, end = compute_ical_window(url, ref_dt=self.ref_dt, tz=APP_TZ)
        self.assertEqual(start, self.ref_dt)
        # Monday 2026-12-28 + 7 days = Monday 2027-01-04 00:00:00
        self.assertEqual(end, dt.datetime(2027, 1, 4, 0, 0, 0, tzinfo=APP_TZ))

    def test_weeknext_preset(self) -> None:
        url = "https://elearning.tdtu.edu.vn/calendar/export_execute.php?preset_time=weeknext"
        start, end = compute_ical_window(url, ref_dt=self.ref_dt, tz=APP_TZ)
        self.assertEqual(start, dt.datetime(2027, 1, 4, 0, 0, 0, tzinfo=APP_TZ))
        self.assertEqual(end, dt.datetime(2027, 1, 11, 0, 0, 0, tzinfo=APP_TZ))

    def test_monthnow_preset_year_rollover(self) -> None:
        url = "https://elearning.tdtu.edu.vn/calendar/export_execute.php?preset_time=monthnow"
        start, end = compute_ical_window(url, ref_dt=self.ref_dt, tz=APP_TZ)
        self.assertEqual(start, self.ref_dt)
        self.assertEqual(end, dt.datetime(2027, 1, 1, 0, 0, 0, tzinfo=APP_TZ))

    def test_monthnext_preset_year_rollover(self) -> None:
        url = "https://elearning.tdtu.edu.vn/calendar/export_execute.php?preset_time=monthnext"
        start, end = compute_ical_window(url, ref_dt=self.ref_dt, tz=APP_TZ)
        self.assertEqual(start, dt.datetime(2027, 1, 1, 0, 0, 0, tzinfo=APP_TZ))
        self.assertEqual(end, dt.datetime(2027, 2, 1, 0, 0, 0, tzinfo=APP_TZ))

    def test_recentupcoming_and_default_preset(self) -> None:
        for query in ("preset_time=recentupcoming", ""):
            url = f"https://elearning.tdtu.edu.vn/calendar/export_execute.php?{query}"
            start, end = compute_ical_window(url, ref_dt=self.ref_dt, tz=APP_TZ)
            self.assertEqual(start, self.ref_dt)
            self.assertEqual(end, self.ref_dt + dt.timedelta(days=60))


class TestIcalElearningCrawler(unittest.TestCase):
    def setUp(self) -> None:
        self.ref_dt = dt.datetime(2026, 12, 29, 10, 0, 0, tzinfo=APP_TZ)
        self.url = (
            "https://elearning.tdtu.edu.vn/calendar/export_execute.php"
            "?userid=127729&authtoken=testtoken&preset_what=all&preset_time=weeknow"
        )
        self.crawler = IcalElearningCrawler(timezone="Asia/Ho_Chi_Minh")

    def test_missing_export_url_raises_auth_error(self) -> None:
        with self.assertRaises(ElearningAuthError):
            self.crawler.crawl_deadlines("", ref_dt=self.ref_dt)

    def test_init_accepts_zoneinfo_object(self) -> None:
        crawler = IcalElearningCrawler(timezone=APP_TZ)
        self.assertEqual(crawler.tz, APP_TZ)
        self.assertEqual(crawler.timezone, "Asia/Ho_Chi_Minh")

    @patch("elearning.ical_crawler.requests.get")
    def test_parse_and_filter_valid_ics(self, mock_get: MagicMock) -> None:
        # 2026-12-30T16:59:00Z == 2026-12-30T23:59:00+07:00
        # 2026-12-31T10:00:00Z == 2026-12-31T17:00:00+07:00
        ics_payload = (
            "BEGIN:VCALENDAR\r\n"
            "METHOD:PUBLISH\r\n"
            "PRODID:-//Moodle Pty Ltd//NONSGML Moodle Version 2024//EN\r\n"
            "VERSION:2.0\r\n"
            "BEGIN:VEVENT\r\n"
            "UID:1001@elearning.tdtu.edu.vn\r\n"
            "SUMMARY:Lab 03\\, Advanced\r\n"
            "  Topics is due\r\n"
            "DESCRIPTION:Submit PDF at https://elearning.tdtu.edu.vn/mod/assign/view.php?id=555\r\n"
            "CATEGORIES:Web Programming\r\n"
            "DTSTART:20261230T165900Z\r\n"
            "DTEND:20261230T165900Z\r\n"
            "END:VEVENT\r\n"
            "BEGIN:VEVENT\r\n"
            "UID:1002@elearning.tdtu.edu.vn\r\n"
            "SUMMARY:Midterm Quiz closes\r\n"
            "DESCRIPTION:Quiz link https://elearning.tdtu.edu.vn/mod/quiz/view.php?id=777\r\n"
            "CATEGORIES:Database Systems\r\n"
            "DTSTART;TZID=Asia/Ho_Chi_Minh:20261231T170000\r\n"
            "END:VEVENT\r\n"
            "BEGIN:VEVENT\r\n"
            "UID:1003@elearning.tdtu.edu.vn\r\n"
            "SUMMARY:Midterm Quiz opens\r\n"
            "CATEGORIES:Database Systems\r\n"
            "DTSTART:20261230T010000Z\r\n"
            "END:VEVENT\r\n"
            "BEGIN:VEVENT\r\n"
            "UID:1004@elearning.tdtu.edu.vn\r\n"
            "SUMMARY:Course Forum\r\n"
            "DESCRIPTION:https://elearning.tdtu.edu.vn/mod/forum/view.php?id=888\r\n"
            "CATEGORIES:Database Systems\r\n"
            "DTSTART:20261230T050000Z\r\n"
            "END:VEVENT\r\n"
            "BEGIN:VEVENT\r\n"
            "UID:1005@elearning.tdtu.edu.vn\r\n"
            "SUMMARY:Future Assignment is due\r\n"
            "DESCRIPTION:https://elearning.tdtu.edu.vn/mod/assign/view.php?id=999\r\n"
            "CATEGORIES:Web Programming\r\n"
            "DTSTART:20270110T165900Z\r\n"
            "END:VEVENT\r\n"
            "END:VCALENDAR\r\n"
        )
        mock_get.return_value = _make_response(status_code=200, text=ics_payload)

        result = self.crawler.crawl_deadlines(self.url, ref_dt=self.ref_dt)

        self.assertEqual(result.window_start, self.ref_dt)
        self.assertEqual(result.window_end, dt.datetime(2027, 1, 4, 0, 0, 0, tzinfo=APP_TZ))
        self.assertEqual(len(result.items), 2)

        first, second = result.items
        self.assertEqual(first["moodle_event_id"], "1001")
        self.assertEqual(first["course_name"], "Web Programming")
        self.assertEqual(first["activity_name"], "Lab 03, Advanced Topics")
        self.assertEqual(first["event_kind"], "due")
        self.assertEqual(first["activity_url"], "https://elearning.tdtu.edu.vn/mod/assign/view.php?id=555")
        self.assertEqual(first["due_date_dt"], dt.datetime(2026, 12, 30, 23, 59, 0, tzinfo=APP_TZ))
        self.assertEqual(first["source_signature"], "moodle_event:1001")

        self.assertEqual(second["moodle_event_id"], "1002")
        self.assertEqual(second["course_name"], "Database Systems")
        self.assertEqual(second["activity_name"], "Midterm Quiz")
        self.assertEqual(second["event_kind"], "quiz_close")
        self.assertEqual(second["due_date_dt"], dt.datetime(2026, 12, 31, 17, 0, 0, tzinfo=APP_TZ))

    @patch("elearning.ical_crawler.requests.get")
    def test_due_event_without_activity_url_is_classified_as_due(self, mock_get: MagicMock) -> None:
        ics_payload = (
            "BEGIN:VCALENDAR\r\n"
            "BEGIN:VEVENT\r\n"
            "UID:2001@elearning.tdtu.edu.vn\r\n"
            "SUMMARY:Bài tập 1 đến hạn\r\n"
            "DESCRIPTION:Nộp file PDF\r\n"
            "CATEGORIES:Software Engineering\r\n"
            "DTSTART:20261230T165900Z\r\n"
            "END:VEVENT\r\n"
            "END:VCALENDAR\r\n"
        )
        mock_get.return_value = _make_response(status_code=200, text=ics_payload)

        result = self.crawler.crawl_deadlines(self.url, ref_dt=self.ref_dt)
        self.assertEqual(len(result.items), 1)
        self.assertEqual(result.items[0]["event_kind"], "due")
        self.assertEqual(result.items[0]["activity_name"], "Bài tập 1")
        self.assertEqual(result.items[0]["activity_url"], "")

    @patch("elearning.ical_crawler.requests.get")
    def test_auth_error_on_401_403_or_html_login(self, mock_get: MagicMock) -> None:
        for resp in (
            _make_response(status_code=401, text="Unauthorized"),
            _make_response(status_code=403, text="Forbidden"),
            _make_response(
                status_code=200,
                text="<!DOCTYPE html><html><body><form action='/login/index.php'></form></body></html>",
                headers={"Content-Type": "text/html"},
            ),
        ):
            mock_get.return_value = resp
            with self.assertRaises(ElearningAuthError):
                self.crawler.crawl_deadlines(self.url, ref_dt=self.ref_dt)

    @patch("elearning.ical_crawler.requests.get")
    def test_crawl_error_on_http_500_network_invalid_ics_or_bad_uid(self, mock_get: MagicMock) -> None:
        mock_get.return_value = _make_response(status_code=500, text="Server Error")
        with self.assertRaises(ElearningCrawlError):
            self.crawler.crawl_deadlines(self.url, ref_dt=self.ref_dt)

        mock_get.side_effect = requests.RequestException("timeout")
        with self.assertRaises(ElearningCrawlError):
            self.crawler.crawl_deadlines(self.url, ref_dt=self.ref_dt)

        mock_get.side_effect = None
        mock_get.return_value = _make_response(status_code=200, text="NOT A CALENDAR")
        with self.assertRaises(ElearningCrawlError):
            self.crawler.crawl_deadlines(self.url, ref_dt=self.ref_dt)

        bad_uid_ics = (
            "BEGIN:VCALENDAR\r\n"
            "BEGIN:VEVENT\r\n"
            "UID:not-numeric@elearning.tdtu.edu.vn\r\n"
            "SUMMARY:Lab 01 is due\r\n"
            "DTSTART:20261230T165900Z\r\n"
            "END:VEVENT\r\n"
            "END:VCALENDAR\r\n"
        )
        mock_get.return_value = _make_response(status_code=200, text=bad_uid_ics)
        with self.assertRaises(ElearningCrawlError):
            self.crawler.crawl_deadlines(self.url, ref_dt=self.ref_dt)
