import datetime as dt
import os
import unittest
from unittest.mock import ANY, MagicMock, patch
from zoneinfo import ZoneInfo

import calendar_sync
import run_hour
from elearning import DeadlineCrawlResult
from tdtu.snapshot import FetchResult, PortalSnapshot

TZ = ZoneInfo("Asia/Ho_Chi_Minh")
NOW = dt.datetime(2026, 9, 7, 8, 0, 0, tzinfo=TZ)
WINDOW_END = dt.datetime(2026, 11, 1, 0, 0, 0, tzinfo=TZ)
MOCK_CRAWL_RESULT = DeadlineCrawlResult(items=[], window_start=NOW, window_end=WINDOW_END)


class RunHourlySyncTests(unittest.TestCase):

    @patch.dict(os.environ, {"STUDENT_ID": "TEST_STUDENT_001", "PASSWORD": "TEST_PASSWORD_NOT_A_SECRET"})
    @patch("tdtu.fetch_portal_snapshot")
    @patch.object(calendar_sync, "sync_crawled_data_to_google_calendar", return_value=("", True))
    @patch("elearning.PlaywrightElearningCrawler")
    @patch.object(run_hour, "_load_dotenv")
    def test_snapshot_both_successful_sends_data_to_calendar(
        self, mock_dotenv: MagicMock, mock_crawler_cls: MagicMock, mock_sync: MagicMock, mock_snapshot: MagicMock
    ) -> None:
        mock_crawler = MagicMock()
        mock_crawler.crawl_deadlines.return_value = MOCK_CRAWL_RESULT
        mock_crawler_cls.return_value = mock_crawler

        mock_snapshot.return_value = PortalSnapshot(
            semester=FetchResult(success=True, data="HK1/2026-2027"),
            schedule=FetchResult(success=True, data=[{"subject_name": "CSDL"}]),
            exams=FetchResult(success=True, data=[{"subject_name": "Exam CSDL"}]),
        )

        run_hour.run_hourly_sync()

        mock_sync.assert_called_once_with(
            [{"subject_name": "CSDL"}],
            [{"subject_name": "Exam CSDL"}],
            student_id="TEST_STUDENT_001",
            deadlines=[],
            deadline_window=(NOW, WINDOW_END),
            schedule_window=ANY,
        )

    @patch.dict(os.environ, {"STUDENT_ID": "TEST_STUDENT_001", "PASSWORD": "TEST_PASSWORD_NOT_A_SECRET"})
    @patch("tdtu.fetch_portal_snapshot")
    @patch.object(calendar_sync, "sync_crawled_data_to_google_calendar", return_value=("", True))
    @patch("elearning.PlaywrightElearningCrawler")
    @patch.object(run_hour, "_load_dotenv")
    def test_snapshot_both_empty_sends_empty_lists_no_fallback(
        self, mock_dotenv: MagicMock, mock_crawler_cls: MagicMock, mock_sync: MagicMock, mock_snapshot: MagicMock
    ) -> None:
        mock_crawler = MagicMock()
        mock_crawler.crawl_deadlines.return_value = MOCK_CRAWL_RESULT
        mock_crawler_cls.return_value = mock_crawler

        mock_snapshot.return_value = PortalSnapshot(
            semester=FetchResult(success=True, data="HK1/2026-2027"),
            schedule=FetchResult(success=True, data=[]),
            exams=FetchResult(success=True, data=[]),
        )

        with (
            patch.dict(os.environ, {"CRAWLER_WEEKS_AHEAD": "2"}),
            patch("time_utils.local_today", return_value=dt.date(2026, 9, 28)),
        ):
            run_hour.run_hourly_sync()

        mock_sync.assert_called_once_with(
            [],
            [],
            student_id="TEST_STUDENT_001",
            deadlines=[],
            deadline_window=(NOW, WINDOW_END),
            schedule_window=(
                dt.datetime(2026, 9, 28, tzinfo=TZ),
                dt.datetime(2026, 10, 19, tzinfo=TZ),
            ),
        )
        self.assertEqual(mock_snapshot.call_args.kwargs["weeks_ahead"], 3)
        self.assertEqual(mock_snapshot.call_args.kwargs["expected_week_start"], dt.date(2026, 9, 28))

    @patch.dict(os.environ, {"STUDENT_ID": "TEST_STUDENT_001", "PASSWORD": "TEST_PASSWORD_NOT_A_SECRET"})
    @patch("crawler._fetch_schedule_playwright", return_value=[{"subject_name": "Fallback Class"}])
    @patch("tdtu.fetch_portal_snapshot")
    @patch.object(calendar_sync, "sync_crawled_data_to_google_calendar", return_value=("", True))
    @patch("elearning.PlaywrightElearningCrawler")
    @patch.object(run_hour, "_load_dotenv")
    def test_snapshot_schedule_failed_triggers_schedule_fallback_only(
        self, mock_dotenv: MagicMock, mock_crawler_cls: MagicMock, mock_sync: MagicMock, mock_snapshot: MagicMock, mock_pw_sched: MagicMock
    ) -> None:
        mock_crawler = MagicMock()
        mock_crawler.crawl_deadlines.return_value = MOCK_CRAWL_RESULT
        mock_crawler_cls.return_value = mock_crawler

        mock_snapshot.return_value = PortalSnapshot(
            semester=FetchResult(success=True, data="HK1/2026-2027"),
            schedule=FetchResult(success=False, data=None, error="Timeout"),
            exams=FetchResult(success=True, data=[{"subject_name": "Exam CSDL"}]),
        )

        run_hour.run_hourly_sync()

        mock_pw_sched.assert_called_once()
        self.assertIn("expected_week_start", mock_pw_sched.call_args.kwargs)
        mock_sync.assert_called_once_with(
            [{"subject_name": "Fallback Class"}],
            [{"subject_name": "Exam CSDL"}],
            student_id="TEST_STUDENT_001",
            deadlines=[],
            deadline_window=(NOW, WINDOW_END),
            schedule_window=ANY,
        )

    @patch.dict(os.environ, {"STUDENT_ID": "TEST_STUDENT_001", "PASSWORD": "TEST_PASSWORD_NOT_A_SECRET"})
    @patch("crawler._fetch_exam_schedule_from_portal", return_value=[{"subject_name": "Fallback Exam"}])
    @patch("tdtu.fetch_portal_snapshot")
    @patch.object(calendar_sync, "sync_crawled_data_to_google_calendar", return_value=("", True))
    @patch("elearning.PlaywrightElearningCrawler")
    @patch.object(run_hour, "_load_dotenv")
    def test_snapshot_exam_failed_triggers_exam_fallback_only(
        self, mock_dotenv: MagicMock, mock_crawler_cls: MagicMock, mock_sync: MagicMock, mock_snapshot: MagicMock, mock_pw_exam: MagicMock
    ) -> None:
        mock_crawler = MagicMock()
        mock_crawler.crawl_deadlines.return_value = MOCK_CRAWL_RESULT
        mock_crawler_cls.return_value = mock_crawler

        mock_snapshot.return_value = PortalSnapshot(
            semester=FetchResult(success=True, data="HK1/2026-2027"),
            schedule=FetchResult(success=True, data=[{"subject_name": "CSDL"}]),
            exams=FetchResult(success=False, data=None, error="Timeout"),
        )

        run_hour.run_hourly_sync()

        mock_pw_exam.assert_called_once()
        mock_sync.assert_called_once_with(
            [{"subject_name": "CSDL"}],
            [{"subject_name": "Fallback Exam"}],
            student_id="TEST_STUDENT_001",
            deadlines=[],
            deadline_window=(NOW, WINDOW_END),
            schedule_window=ANY,
        )

    @patch.dict(os.environ, {"STUDENT_ID": "TEST_STUDENT_001", "PASSWORD": "TEST_PASSWORD_NOT_A_SECRET"})
    @patch("crawler._fetch_exam_schedule_from_portal", return_value=[])
    @patch("tdtu.fetch_portal_snapshot")
    @patch.object(calendar_sync, "sync_crawled_data_to_google_calendar", return_value=("", True))
    @patch("elearning.PlaywrightElearningCrawler")
    @patch.object(run_hour, "_load_dotenv")
    def test_exam_http_failure_and_empty_fallback_preserves_existing_exams(
        self, mock_dotenv: MagicMock, mock_crawler_cls: MagicMock, mock_sync: MagicMock,
        mock_snapshot: MagicMock, mock_pw_exam: MagicMock,
    ) -> None:
        mock_crawler_cls.return_value.crawl_deadlines.return_value = MOCK_CRAWL_RESULT
        mock_snapshot.return_value = PortalSnapshot(
            semester=FetchResult(success=True, data="HK1/2026-2027"),
            schedule=FetchResult(success=True, data=[]),
            exams=FetchResult(success=False, data=None, error="HTTP unavailable"),
        )

        run_hour.run_hourly_sync()

        mock_pw_exam.assert_called_once()
        self.assertIsNone(mock_sync.call_args.args[1])
        self.assertIsNotNone(mock_sync.call_args.kwargs["schedule_window"])

    @patch.dict(os.environ, {"STUDENT_ID": "TEST_STUDENT_001", "PASSWORD": "TEST_PASSWORD_NOT_A_SECRET"})
    @patch("crawler._fetch_schedule_playwright", side_effect=RuntimeError("Playwright failed"))
    @patch("crawler._fetch_exam_schedule_from_portal", side_effect=RuntimeError("Playwright failed"))
    @patch("tdtu.fetch_portal_snapshot")
    @patch.object(calendar_sync, "sync_crawled_data_to_google_calendar", return_value=("", True))
    @patch("elearning.PlaywrightElearningCrawler")
    @patch.object(run_hour, "_load_dotenv")
    def test_snapshot_and_fallback_failed_passes_none_to_calendar(
        self, mock_dotenv: MagicMock, mock_crawler_cls: MagicMock, mock_sync: MagicMock, mock_snapshot: MagicMock, mock_pw_exam: MagicMock, mock_pw_sched: MagicMock
    ) -> None:
        mock_crawler = MagicMock()
        mock_crawler.crawl_deadlines.return_value = MOCK_CRAWL_RESULT
        mock_crawler_cls.return_value = mock_crawler

        mock_snapshot.return_value = PortalSnapshot(
            semester=FetchResult(success=False, data=None, error="HTTP fail"),
            schedule=FetchResult(success=False, data=None, error="HTTP fail"),
            exams=FetchResult(success=False, data=None, error="HTTP fail"),
        )

        run_hour.run_hourly_sync()

        # Both schedule and exams failed: passes None to calendar so events are NOT deleted!
        mock_sync.assert_called_once_with(
            None,
            None,
            student_id="TEST_STUDENT_001",
            deadlines=[],
            deadline_window=(NOW, WINDOW_END),
            schedule_window=None,
        )

    @patch.dict(os.environ, {"STUDENT_ID": "TEST_STUDENT_001", "PASSWORD": "TEST_PASSWORD_NOT_A_SECRET"})
    @patch("tdtu.fetch_portal_snapshot")
    @patch.object(calendar_sync, "sync_crawled_data_to_google_calendar", return_value=("", True))
    @patch("elearning.PlaywrightElearningCrawler")
    @patch.object(run_hour, "_load_dotenv")
    def test_crawler_failure_passes_none_to_calendar(
        self, mock_dotenv: MagicMock, mock_crawler_cls: MagicMock, mock_sync: MagicMock, mock_snapshot: MagicMock
    ) -> None:
        mock_crawler = MagicMock()
        mock_crawler.crawl_deadlines.side_effect = RuntimeError("Playwright connect timeout")
        mock_crawler_cls.return_value = mock_crawler

        mock_snapshot.return_value = PortalSnapshot(
            semester=FetchResult(success=True, data="HK1/2026-2027"),
            schedule=FetchResult(success=True, data=[{"subject_name": "CSDL"}]),
            exams=FetchResult(success=True, data=[]),
        )

        run_hour.run_hourly_sync()

        # Crawler failure must fail-safe: pass deadlines=None and deadline_window=None!
        mock_sync.assert_called_once_with(
            [{"subject_name": "CSDL"}],
            [],
            student_id="TEST_STUDENT_001",
            deadlines=None,
            deadline_window=None,
            schedule_window=ANY,
        )

    @patch.dict(os.environ, {"STUDENT_ID": "TEST_STUDENT_001", "PASSWORD": "TEST_PASSWORD_NOT_A_SECRET", "TDTU_HTTP_REQUIRED": "true"})
    @patch("crawler._fetch_schedule_playwright")
    @patch("crawler._fetch_exam_schedule_from_portal")
    @patch("tdtu.fetch_portal_snapshot")
    @patch.object(calendar_sync, "sync_crawled_data_to_google_calendar")
    @patch("elearning.PlaywrightElearningCrawler")
    @patch.object(run_hour, "_load_dotenv")
    def test_http_required_fails_fast_without_playwright_fallback(
        self, mock_dotenv: MagicMock, mock_crawler_cls: MagicMock, mock_sync: MagicMock, mock_snapshot: MagicMock, mock_pw_exam: MagicMock, mock_pw_sched: MagicMock
    ) -> None:
        mock_snapshot.return_value = PortalSnapshot(
            semester=FetchResult(success=True, data="HK1/2026-2027"),
            schedule=FetchResult(success=False, data=None, error="HTTP Schedule Fail"),
            exams=FetchResult(success=True, data=[]),
        )

        with self.assertRaises(SystemExit) as cm:
            run_hour.run_hourly_sync()

        self.assertEqual(cm.exception.code, 1)
        mock_pw_sched.assert_not_called()
        mock_pw_exam.assert_not_called()
        mock_sync.assert_not_called()

    @patch.dict(
        os.environ,
        {
            "STUDENT_ID": "TEST_STUDENT_001",
            "PASSWORD": "TEST_PASSWORD_NOT_A_SECRET",
            "TARGET_SEMESTER": "  HK2/2026-2027  ",
        },
    )
    @patch("crawler._fetch_schedule_playwright", return_value=[{"subject_name": "Fallback Class"}])
    @patch("tdtu.fetch_portal_snapshot")
    @patch.object(calendar_sync, "sync_crawled_data_to_google_calendar", return_value=("", True))
    @patch("elearning.PlaywrightElearningCrawler")
    @patch.object(run_hour, "_load_dotenv")
    def test_target_semester_override_passed_to_snapshot_and_disables_expected_week_start(
        self,
        mock_dotenv: MagicMock,
        mock_crawler_cls: MagicMock,
        mock_sync: MagicMock,
        mock_snapshot: MagicMock,
        mock_pw_sched: MagicMock,
    ) -> None:
        mock_crawler_cls.return_value.crawl_deadlines.return_value = MOCK_CRAWL_RESULT
        mock_snapshot.return_value = PortalSnapshot(
            semester=FetchResult(success=True, data="HK2/2026-2027"),
            schedule=FetchResult(success=False, data=None, error="Fallback"),
            exams=FetchResult(success=True, data=[]),
        )

        with patch("time_utils.local_today", return_value=dt.date(2026, 9, 28)):
            run_hour.run_hourly_sync()

        self.assertEqual(mock_snapshot.call_args.kwargs["selected_semester"], "HK2/2026-2027")
        self.assertIsNone(mock_snapshot.call_args.kwargs["expected_week_start"])
        self.assertIsNone(mock_pw_sched.call_args.kwargs["expected_week_start"])

    @patch.dict(
        os.environ,
        {
            "STUDENT_ID": "TEST_STUDENT_001",
            "PASSWORD": "TEST_PASSWORD_NOT_A_SECRET",
            "TARGET_SEMESTER": "   ",
        },
    )
    @patch("tdtu.fetch_portal_snapshot")
    @patch.object(calendar_sync, "sync_crawled_data_to_google_calendar", return_value=("", True))
    @patch("elearning.PlaywrightElearningCrawler")
    @patch.object(run_hour, "_load_dotenv")
    def test_empty_target_semester_passes_none_and_keeps_expected_week_start(
        self,
        mock_dotenv: MagicMock,
        mock_crawler_cls: MagicMock,
        mock_sync: MagicMock,
        mock_snapshot: MagicMock,
    ) -> None:
        mock_crawler_cls.return_value.crawl_deadlines.return_value = MOCK_CRAWL_RESULT
        mock_snapshot.return_value = PortalSnapshot(
            semester=FetchResult(success=True, data="HK1/2026-2027"),
            schedule=FetchResult(success=True, data=[]),
            exams=FetchResult(success=True, data=[]),
        )

        with patch("time_utils.local_today", return_value=dt.date(2026, 9, 28)):
            run_hour.run_hourly_sync()

        self.assertIsNone(mock_snapshot.call_args.kwargs["selected_semester"])
        self.assertEqual(mock_snapshot.call_args.kwargs["expected_week_start"], dt.date(2026, 9, 28))

    @patch.dict(
        os.environ,
        {
            "STUDENT_ID": "TEST_STUDENT_001",
            "PASSWORD": "TEST_PASSWORD_NOT_A_SECRET",
            "TARGET_SEMESTER": "HK2/2026-2027",
            "CRAWLER_WEEKS_AHEAD": "2",
        },
    )
    @patch("tdtu.fetch_portal_snapshot")
    @patch.object(calendar_sync, "sync_crawled_data_to_google_calendar", return_value=("", True))
    @patch("elearning.PlaywrightElearningCrawler")
    @patch.object(run_hour, "_load_dotenv")
    def test_schedule_window_adjusted_when_crawled_sessions_outside_today_window(
        self,
        mock_dotenv: MagicMock,
        mock_crawler_cls: MagicMock,
        mock_sync: MagicMock,
        mock_snapshot: MagicMock,
    ) -> None:
        mock_crawler_cls.return_value.crawl_deadlines.return_value = MOCK_CRAWL_RESULT
        mock_snapshot.return_value = PortalSnapshot(
            semester=FetchResult(success=True, data="HK2/2026-2027"),
            schedule=FetchResult(
                success=True,
                data=[
                    {"subject_name": "CSDL", "session_date": "2027-01-19"},
                    {"subject_name": "HDH", "session_date": "2027-02-02"},
                ],
            ),
            exams=FetchResult(success=True, data=[]),
        )

        with patch("time_utils.local_today", return_value=dt.date(2026, 9, 28)):
            run_hour.run_hourly_sync()

        self.assertEqual(
            mock_sync.call_args.kwargs["schedule_window"],
            (
                dt.datetime(2027, 1, 18, tzinfo=TZ),
                dt.datetime(2027, 2, 8, tzinfo=TZ),
            ),
        )

    @patch.dict(
        os.environ,
        {
            "STUDENT_ID": "TEST_STUDENT_001",
            "PASSWORD": "TEST_PASSWORD_NOT_A_SECRET",
            "TARGET_SEMESTER": "HK2/2026-2027",
            "CRAWLER_WEEKS_AHEAD": "2",
        },
    )
    @patch("tdtu.fetch_portal_snapshot")
    @patch.object(calendar_sync, "sync_crawled_data_to_google_calendar", return_value=("", True))
    @patch("elearning.PlaywrightElearningCrawler")
    @patch.object(run_hour, "_load_dotenv")
    def test_schedule_window_unchanged_when_schedule_empty_with_target_semester(
        self,
        mock_dotenv: MagicMock,
        mock_crawler_cls: MagicMock,
        mock_sync: MagicMock,
        mock_snapshot: MagicMock,
    ) -> None:
        mock_crawler_cls.return_value.crawl_deadlines.return_value = MOCK_CRAWL_RESULT
        mock_snapshot.return_value = PortalSnapshot(
            semester=FetchResult(success=True, data="HK2/2026-2027"),
            schedule=FetchResult(success=True, data=[]),
            exams=FetchResult(success=True, data=[]),
        )

        with patch("time_utils.local_today", return_value=dt.date(2026, 9, 28)):
            run_hour.run_hourly_sync()

        self.assertEqual(
            mock_sync.call_args.kwargs["schedule_window"],
            (
                dt.datetime(2026, 9, 28, tzinfo=TZ),
                dt.datetime(2026, 10, 19, tzinfo=TZ),
            ),
        )

    @patch.dict(
        os.environ,
        {
            "STUDENT_ID": "TEST_STUDENT_001",
            "PASSWORD": "TEST_PASSWORD_NOT_A_SECRET",
            "EXPORT_CALENDAR": "https://elearning.tdtu.edu.vn/calendar/export_execute.php?userid=1&authtoken=tok&preset_what=all&preset_time=weeknow",
        },
    )
    @patch("tdtu.fetch_portal_snapshot")
    @patch.object(calendar_sync, "sync_crawled_data_to_google_calendar", return_value=("", True))
    @patch("elearning.PlaywrightElearningCrawler")
    @patch("elearning.IcalElearningCrawler")
    @patch.object(run_hour, "_load_dotenv")
    def test_export_calendar_env_uses_ical_crawler_and_skips_playwright(
        self,
        mock_dotenv: MagicMock,
        mock_ical_cls: MagicMock,
        mock_pw_cls: MagicMock,
        mock_sync: MagicMock,
        mock_snapshot: MagicMock,
    ) -> None:
        mock_ical_cls.return_value.crawl_deadlines.return_value = MOCK_CRAWL_RESULT
        mock_snapshot.return_value = PortalSnapshot(
            semester=FetchResult(success=True, data="HK2/2026-2027"),
            schedule=FetchResult(success=True, data=[]),
            exams=FetchResult(success=True, data=[]),
        )

        run_hour.run_hourly_sync()

        mock_ical_cls.return_value.crawl_deadlines.assert_called_once_with(
            "https://elearning.tdtu.edu.vn/calendar/export_execute.php?userid=1&authtoken=tok&preset_what=all&preset_time=weeknow"
        )
        mock_pw_cls.assert_not_called()
        self.assertEqual(mock_sync.call_args.kwargs["deadlines"], [])
        self.assertEqual(mock_sync.call_args.kwargs["deadline_window"], (NOW, WINDOW_END))

    @patch.dict(
        os.environ,
        {
            "STUDENT_ID": "TEST_STUDENT_001",
            "PASSWORD": "TEST_PASSWORD_NOT_A_SECRET",
            "EXPORT_CALENDAR": "https://elearning.tdtu.edu.vn/calendar/export_execute.php?userid=1&authtoken=tok",
        },
    )
    @patch("tdtu.fetch_portal_snapshot")
    @patch.object(calendar_sync, "sync_crawled_data_to_google_calendar", return_value=("", True))
    @patch("elearning.PlaywrightElearningCrawler")
    @patch("elearning.IcalElearningCrawler")
    @patch.object(run_hour, "_load_dotenv")
    def test_ical_crawler_failure_fails_safe_with_none_deadlines(
        self,
        mock_dotenv: MagicMock,
        mock_ical_cls: MagicMock,
        mock_pw_cls: MagicMock,
        mock_sync: MagicMock,
        mock_snapshot: MagicMock,
    ) -> None:
        from elearning.exceptions import ElearningCrawlError

        mock_ical_cls.return_value.crawl_deadlines.side_effect = ElearningCrawlError("feed error")
        mock_snapshot.return_value = PortalSnapshot(
            semester=FetchResult(success=True, data="HK2/2026-2027"),
            schedule=FetchResult(success=True, data=[]),
            exams=FetchResult(success=True, data=[]),
        )

        run_hour.run_hourly_sync()

        mock_pw_cls.assert_not_called()
        self.assertIsNone(mock_sync.call_args.kwargs["deadlines"])
        self.assertIsNone(mock_sync.call_args.kwargs["deadline_window"])


if __name__ == "__main__":
    unittest.main()
