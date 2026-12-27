import datetime as dt
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch

from crawler import _fetch_schedule_playwright, fetch_exam_schedule, fetch_schedule
from tdtu.snapshot import fetch_portal_snapshot


class TestCrawlerCompatibility(unittest.TestCase):

    @patch("tdtu.snapshot.TDTUClient")
    @patch("tdtu.snapshot.get_current_semester_http")
    @patch("tdtu.snapshot.fetch_schedule_http")
    @patch("tdtu.snapshot.fetch_exam_schedule_http")
    def test_portal_snapshot_orchestration(
        self,
        mock_fetch_exams: MagicMock,
        mock_fetch_sched: MagicMock,
        mock_get_sem: MagicMock,
        mock_client_cls: MagicMock,
    ) -> None:
        mock_client_instance = MagicMock()
        mock_client_cls.return_value.__enter__.return_value = mock_client_instance

        mock_get_sem.return_value = "HK1/2026-2027"
        mock_fetch_sched.return_value = [{"subject_name": "Math"}]
        mock_fetch_exams.return_value = [{"subject_name": "Math Exam"}]

        snapshot = fetch_portal_snapshot(
            "TEST_STUDENT_001", "TEST_PASSWORD_NOT_A_SECRET", expected_week_start=dt.date(2026, 8, 31)
        )

        self.assertTrue(snapshot.schedule.success)
        self.assertTrue(snapshot.exams.success)
        self.assertEqual(snapshot.semester.data, "HK1/2026-2027")
        self.assertEqual(len(snapshot.schedule.data), 1)
        self.assertEqual(len(snapshot.exams.data), 1)

        # Confirm client entered context once and fetched all 3 components
        mock_client_cls.assert_called_once_with(student_id="TEST_STUDENT_001", password="TEST_PASSWORD_NOT_A_SECRET")
        mock_get_sem.assert_called_once()
        mock_fetch_sched.assert_called_once()
        self.assertEqual(mock_fetch_sched.call_args.kwargs["expected_week_start"], dt.date(2026, 8, 31))
        mock_fetch_exams.assert_called_once()

    @patch("crawler._get_selected_semester_text", return_value="HK1/2026-2027")
    @patch("crawler._build_schedule_url", return_value="https://example.edu/schedule")
    @patch("crawler._click_portal_control")
    @patch("crawler._goto_next_week", return_value=False)
    @patch("crawler._parse_schedule_table", return_value=[])
    @patch("crawler._configure_schedule_filters")
    @patch("crawler._launch_chromium")
    @patch("crawler.sync_playwright")
    def test_playwright_schedule_early_navigation_failure_is_not_authoritative(
        self, mock_playwright, mock_browser, mock_filters, mock_parse, mock_next,
        mock_click, mock_url, mock_semester,
    ) -> None:
        page = mock_browser.return_value.new_context.return_value.new_page.return_value
        page.url = "https://example.edu/schedule"
        page.locator.return_value.count.return_value = 0
        page.content.return_value = (
            Path(__file__).parent / "fixtures/tdtu/schedule_weekly_current.html"
        ).read_text()

        with self.assertRaises(RuntimeError):
            _fetch_schedule_playwright(
                "TEST_STUDENT_001", "TEST_PASSWORD_NOT_A_SECRET",
                weeks_ahead=1, expected_week_start=dt.date(2026, 8, 31),
            )

    @patch("crawler._fetch_schedule_playwright")
    @patch("crawler.fetch_schedule_http")
    @patch("crawler.TDTUClient")
    def test_fetch_schedule_http_success_no_playwright(self, mock_client, mock_http, mock_playwright):
        mock_http.return_value = [{"subject_name": "Physics"}]
        res = fetch_schedule("TEST_STUDENT_001", "TEST_PASSWORD_NOT_A_SECRET")
        self.assertEqual(res, [{"subject_name": "Physics"}])
        mock_playwright.assert_not_called()

    @patch("crawler._fetch_schedule_playwright")
    @patch("crawler.fetch_schedule_http")
    @patch("crawler.TDTUClient")
    def test_fetch_schedule_http_failure_triggers_playwright(self, mock_client, mock_http, mock_playwright):
        mock_http.side_effect = Exception("HTTP error")
        mock_playwright.return_value = [{"subject_name": "Physics"}]
        res = fetch_schedule("TEST_STUDENT_001", "TEST_PASSWORD_NOT_A_SECRET")
        self.assertEqual(res, [{"subject_name": "Physics"}])
        mock_playwright.assert_called_once()

    @patch("crawler._fetch_schedule_playwright")
    @patch("crawler.fetch_schedule_http")
    @patch("crawler.TDTUClient")
    def test_fetch_schedule_http_empty_success_no_playwright(self, mock_client, mock_http, mock_playwright):
        mock_http.return_value = []
        res = fetch_schedule("TEST_STUDENT_001", "TEST_PASSWORD_NOT_A_SECRET")
        self.assertEqual(res, [])
        mock_playwright.assert_not_called()

    @patch("crawler._fetch_exam_schedule_from_portal")
    @patch("crawler.fetch_exam_schedule_http")
    @patch("crawler.TDTUClient")
    def test_fetch_exam_schedule_http_success_no_fallback(self, mock_client, mock_http, mock_playwright):
        mock_http.return_value = [{"subject_name": "Math Exam"}]
        res = fetch_exam_schedule("TEST_STUDENT_001", "TEST_PASSWORD_NOT_A_SECRET")
        self.assertEqual(res, [{"subject_name": "Math Exam"}])
        mock_playwright.assert_not_called()

    @patch("crawler._fetch_exam_schedule_from_elearning")
    @patch("crawler._fetch_exam_schedule_from_stdportal_announcements")
    @patch("crawler._fetch_exam_schedule_from_portal")
    @patch("crawler.fetch_exam_schedule_http")
    @patch("crawler.TDTUClient")
    def test_fetch_exam_schedule_http_empty_returns_empty_no_fallback(
        self, mock_client, mock_http, mock_portal, mock_ann, mock_elearning
    ):
        mock_http.return_value = []
        res = fetch_exam_schedule("TEST_STUDENT_001", "TEST_PASSWORD_NOT_A_SECRET")
        self.assertEqual(res, [])
        mock_portal.assert_not_called()
        mock_ann.assert_not_called()
        mock_elearning.assert_not_called()

    @patch("crawler._fetch_exam_schedule_from_portal")
    @patch("crawler.fetch_exam_schedule_http")
    @patch("crawler.TDTUClient")
    def test_fetch_exam_schedule_http_failure_triggers_portal_playwright(self, mock_client, mock_http, mock_portal):
        mock_http.side_effect = Exception("HTTP fail")
        mock_portal.return_value = [{"subject_name": "Math Exam"}]
        res = fetch_exam_schedule("TEST_STUDENT_001", "TEST_PASSWORD_NOT_A_SECRET")
        self.assertEqual(res, [{"subject_name": "Math Exam"}])
        mock_portal.assert_called_once()

    @patch.dict("os.environ", {"TDTU_HTTP_REQUIRED": "true"})
    @patch("crawler._fetch_schedule_playwright")
    @patch("crawler.fetch_schedule_http")
    @patch("crawler.TDTUClient")
    def test_fetch_schedule_http_required_failure_raises_runtime_error(self, mock_client, mock_http, mock_playwright):
        mock_http.side_effect = Exception("HTTP login fail")
        with self.assertRaises(RuntimeError) as cm:
            fetch_schedule("TEST_STUDENT_001", "TEST_PASSWORD_NOT_A_SECRET")
        self.assertIn("TDTU_HTTP_REQUIRED=true", str(cm.exception))
        mock_playwright.assert_not_called()

    @patch.dict("os.environ", {"TDTU_HTTP_REQUIRED": "true"})
    @patch("crawler._fetch_exam_schedule_from_portal")
    @patch("crawler.fetch_exam_schedule_http")
    @patch("crawler.TDTUClient")
    def test_fetch_exam_schedule_http_required_failure_raises_runtime_error(self, mock_client, mock_http, mock_portal):
        mock_http.side_effect = Exception("HTTP exam fail")
        with self.assertRaises(RuntimeError) as cm:
            fetch_exam_schedule("TEST_STUDENT_001", "TEST_PASSWORD_NOT_A_SECRET")
        self.assertIn("TDTU_HTTP_REQUIRED=true", str(cm.exception))
        mock_portal.assert_not_called()

    def test_privacy_logging_no_timetable_content_in_info_logs(self):
        from crawler import _parse_schedule_table

        mock_page = MagicMock()
        mock_page.evaluate.return_value = [
            {"doc": 0, "table": 0, "row": 1, "col": 0, "text": "Secret Subject Name 101"},
        ]
        # Return weekly entries
        with patch("crawler._parse_weekly_grid_table") as mock_grid:
            mock_grid.return_value = [
                {
                    "student_id": "S123",
                    "subject_name": "Secret Course Alpha",
                    "room": "A0101",
                    "day_of_week": "Monday",
                    "session_date": "2026-09-07",
                    "start_period": 1,
                    "end_period": 3,
                    "status": "normal",
                }
            ]
            with self.assertLogs("crawler", level="INFO") as log_ctx:
                _parse_schedule_table(mock_page, "S123")

            info_logs = "\n".join(log_ctx.output)
            self.assertNotIn("Secret Course Alpha", info_logs)
            self.assertNotIn("Secret Subject Name 101", info_logs)
            self.assertIn("Parsed 1 entries from weekly grid table.", info_logs)

    @patch.dict("os.environ", {"TARGET_SEMESTER": "  HK2/2026-2027  "})
    @patch("crawler.fetch_schedule_http", return_value=[{"subject_name": "Physics"}])
    @patch("crawler.TDTUClient")
    def test_fetch_schedule_passes_target_semester_to_http(self, mock_client, mock_http):
        res = fetch_schedule("TEST_STUDENT_001", "TEST_PASSWORD_NOT_A_SECRET", weeks_ahead=1)
        self.assertEqual(res, [{"subject_name": "Physics"}])
        self.assertEqual(mock_http.call_args.kwargs["selected_semester"], "HK2/2026-2027")
        self.assertEqual(mock_http.call_args.kwargs["max_weeks"], 2)

    @patch.dict("os.environ", {"TARGET_SEMESTER": "  HK2/2026-2027  "})
    @patch("crawler.fetch_exam_schedule_http", return_value=[{"subject_name": "Math Exam"}])
    @patch("crawler.TDTUClient")
    def test_fetch_exam_schedule_passes_target_semester_to_http(self, mock_client, mock_http):
        res = fetch_exam_schedule("TEST_STUDENT_001", "TEST_PASSWORD_NOT_A_SECRET")
        self.assertEqual(res, [{"subject_name": "Math Exam"}])
        self.assertEqual(mock_http.call_args.kwargs["selected_semester"], "HK2/2026-2027")

    @patch.dict("os.environ", {"TARGET_SEMESTER": ""})
    @patch("crawler.fetch_exam_schedule_http", return_value=[])
    @patch("crawler.fetch_schedule_http", return_value=[])
    @patch("crawler.TDTUClient")
    def test_empty_target_semester_passes_none_to_http(self, mock_client, mock_sched_http, mock_exam_http):
        fetch_schedule("TEST_STUDENT_001", "TEST_PASSWORD_NOT_A_SECRET")
        fetch_exam_schedule("TEST_STUDENT_001", "TEST_PASSWORD_NOT_A_SECRET")
        self.assertIsNone(mock_sched_http.call_args.kwargs["selected_semester"])
        self.assertIsNone(mock_exam_http.call_args.kwargs["selected_semester"])

    def test_pick_target_semester_raises_when_explicit_target_missing(self):
        from crawler import _pick_target_semester

        with self.assertRaises(RuntimeError) as cm:
            _pick_target_semester(
                [("10", "HK1/2026-2027")],
                preferred_semester="hk9/2099-2100",
                current_value="10",
            )
        self.assertIn("hk9/2099-2100", str(cm.exception))

    @patch.dict("os.environ", {"TARGET_SEMESTER": "HK2/2026-2027"})
    def test_select_semester_waits_for_postback_navigation(self):
        from contextlib import contextmanager
        from crawler import _select_semester_if_available

        events = []
        opt1 = MagicMock()
        opt1.get_attribute.return_value = "136"
        opt1.inner_text.return_value = "HK1/2026-2027"
        opt2 = MagicMock()
        opt2.get_attribute.return_value = "137"
        opt2.inner_text.return_value = "HK2/2026-2027"

        select = MagicMock()
        select.is_visible.return_value = True
        select.input_value.return_value = "136"
        select.locator.return_value.all.return_value = [opt1, opt2]
        select.select_option.side_effect = lambda val: events.append(("select", val))

        @contextmanager
        def fake_expect_navigation(**kwargs):
            events.append(("nav_enter", kwargs.get("wait_until")))
            yield
            events.append(("nav_exit",))

        page = MagicMock()
        page.locator.return_value.all.return_value = [select]
        page.expect_navigation.side_effect = fake_expect_navigation

        changed = _select_semester_if_available(page)
        self.assertTrue(changed)
        self.assertEqual(
            events,
            [("nav_enter", "domcontentloaded"), ("select", "137"), ("nav_exit",)],
        )

    def test_switch_to_week_view_waits_for_label_after_postback(self):
        from crawler import (
            WEEKLY_SCHEDULE_LABEL_SELECTOR,
            WEEKLY_SCHEDULE_RADIO_SELECTOR,
            WEEKLY_SCHEDULE_TABLE_SELECTOR,
            _switch_to_week_view_if_available,
        )

        state = {"ready": False}
        table_loc = MagicMock()
        table_loc.count.return_value = 0

        radio_loc = MagicMock()
        radio_loc.count.side_effect = lambda: 1 if state["ready"] else 0
        radio_loc.first.is_checked.return_value = False

        label_loc = MagicMock()
        label_loc.count.side_effect = lambda: 1 if state["ready"] else 0
        label_loc.first.is_visible.return_value = True

        def fake_locator(sel):
            if sel == WEEKLY_SCHEDULE_TABLE_SELECTOR:
                return table_loc
            if sel == WEEKLY_SCHEDULE_RADIO_SELECTOR:
                return radio_loc
            if sel == WEEKLY_SCHEDULE_LABEL_SELECTOR:
                return label_loc
            return MagicMock()

        def fake_wait(sel, **kwargs):
            state["ready"] = True

        page = MagicMock()
        page.locator.side_effect = fake_locator
        page.wait_for_selector.side_effect = fake_wait

        changed = _switch_to_week_view_if_available(page)
        self.assertTrue(changed)
        page.wait_for_selector.assert_called_once()
        label_loc.first.click.assert_called_once()


if __name__ == "__main__":
    unittest.main()
