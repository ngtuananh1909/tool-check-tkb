"""
Service-level unit tests for schedule and exam HTTP orchestration.
Tests weekly control missing, weekly parser None, valid empty weekly page,
malformed exam tab, valid empty exam tab, and semester verification by label and value.
"""

import datetime as dt
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch

from tdtu.exams.service import fetch_exam_schedule_http
from tdtu.exceptions import TDTUProtocolError
from tdtu.schedule.service import fetch_schedule_http
from tdtu.semester import (
    find_next_semester_options,
    is_near_semester_end,
    resolve_target_semester,
)


class TestServicesOrchestration(unittest.TestCase):

    def _make_mock_client(self, initial_html: str) -> MagicMock:
        client = MagicMock()
        client.student_id = "TEST_STUDENT_001"
        page = MagicMock()
        page.html = initial_html
        client.open_schedule_page.return_value = page
        client.open_exam_page.return_value = page
        return client, page

    def test_schedule_weekly_control_missing_raises_protocol_error(self) -> None:
        html = """
        <select name="ThoiKhoaBieu1$cboHocKy"><option selected="selected" value="136">HK1/2026-2027</option></select>
        <div>No weekly radio control here</div>
        """
        client, page = self._make_mock_client(html)
        with self.assertRaises(TDTUProtocolError) as ctx:
            fetch_schedule_http(client)
        self.assertIn("radXemTKBTheoTuan", str(ctx.exception))

    def test_schedule_weekly_parser_none_raises_protocol_error(self) -> None:
        html = """
        <input type="radio" name="ThoiKhoaBieu1$radChonLua" id="ThoiKhoaBieu1_radXemTKBTheoTuan" value="radXemTKBTheoTuan" />
        <div>Malformed weekly page without btnTuanHienTai or headers</div>
        """
        client, page = self._make_mock_client(html)
        with self.assertRaises(TDTUProtocolError) as ctx:
            fetch_schedule_http(client)
        self.assertIn("grid table missing or malformed", str(ctx.exception))

    def test_schedule_valid_empty_weekly_page_returns_empty_list(self) -> None:
        html = """
        <input type="radio" name="ThoiKhoaBieu1$radChonLua" id="ThoiKhoaBieu1_radXemTKBTheoTuan" value="radXemTKBTheoTuan" />
        <input type="submit" name="ThoiKhoaBieu1$btnTuanHienTai" value="Tuần: 14/09/2026 - 20/09/2026" />
        <table id="ThoiKhoaBieu1_Table1">
            <tr class="Headerrow">
                <td>Tiết</td>
                <td>Thứ 2 (14/09)</td><td>Thứ 3 (15/09)</td><td>Thứ 4 (16/09)</td>
                <td>Thứ 5 (17/09)</td><td>Thứ 6 (18/09)</td><td>Thứ 7 (19/09)</td><td>Chủ nhật (20/09)</td>
            </tr>
            <tr><td>Tiết 1</td><td>-</td><td>-</td><td>-</td><td>-</td><td>-</td><td>-</td><td>-</td></tr>
        </table>
        """
        client, page = self._make_mock_client(html)
        entries = fetch_schedule_http(client)
        self.assertEqual(entries, [])

    def test_schedule_missing_next_week_fails_instead_of_returning_partial_rows(self) -> None:
        html = (Path(__file__).parent / "fixtures/tdtu/schedule_weekly_next.html").read_text()
        client, page = self._make_mock_client(html)

        with self.assertRaises(TDTUProtocolError):
            fetch_schedule_http(client, max_weeks=2, expected_week_start=dt.date(2026, 9, 7))

    def test_schedule_wrong_initial_week_fails_closed(self) -> None:
        html = (Path(__file__).parent / "fixtures/tdtu/schedule_weekly_current.html").read_text()
        client, page = self._make_mock_client(html)

        with self.assertRaises(TDTUProtocolError):
            fetch_schedule_http(client, max_weeks=1, expected_week_start=dt.date(2026, 9, 7))

    def test_schedule_repeated_week_fails_closed(self) -> None:
        html = (Path(__file__).parent / "fixtures/tdtu/schedule_weekly_current.html").read_text()
        client, page = self._make_mock_client(html)

        with self.assertRaises(TDTUProtocolError):
            fetch_schedule_http(client, max_weeks=2, expected_week_start=dt.date(2026, 8, 31))

    def test_schedule_complete_two_week_crawl_succeeds(self) -> None:
        fixtures = Path(__file__).parent / "fixtures/tdtu"
        current_html = (fixtures / "schedule_weekly_current.html").read_text()
        next_html = (fixtures / "schedule_weekly_next.html").read_text()
        client, page = self._make_mock_client(current_html)

        def postback(*args, **kwargs):
            if kwargs.get("event_target") == "ThoiKhoaBieu1$btnTuanSau":
                page.html = next_html

        page.postback.side_effect = postback

        rows = fetch_schedule_http(client, max_weeks=2, expected_week_start=dt.date(2026, 8, 31))

        self.assertEqual({row["session_date"] for row in rows}, {"2026-08-31", "2026-09-08"})

    def test_schedule_semester_verification_by_label_and_value(self) -> None:
        html_before = """
        <select name="ThoiKhoaBieu1$cboHocKy">
            <option value="135">HK3/2025-2026</option>
            <option value="136">HK1/2026-2027</option>
        </select>
        <input type="radio" name="ThoiKhoaBieu1$radChonLua" id="ThoiKhoaBieu1_radXemTKBTheoTuan" value="radXemTKBTheoTuan" />
        <input type="submit" name="ThoiKhoaBieu1$btnTuanHienTai" value="Tuần: 14/09/2026 - 20/09/2026" />
        <table id="ThoiKhoaBieu1_Table1">
            <tr class="Headerrow"><td>Tiết</td><td>Thứ 2 (14/09)</td><td>Thứ 3 (15/09)</td><td>Thứ 4 (16/09)</td><td>Thứ 5 (17/09)</td><td>Thứ 6 (18/09)</td><td>Thứ 7 (19/09)</td><td>Chủ nhật (20/09)</td></tr>
        </table>
        """
        html_after = """
        <select name="ThoiKhoaBieu1$cboHocKy">
            <option value="135">HK3/2025-2026</option>
            <option value="136" selected="selected">HK1/2026-2027</option>
        </select>
        <input type="radio" name="ThoiKhoaBieu1$radChonLua" id="ThoiKhoaBieu1_radXemTKBTheoTuan" value="radXemTKBTheoTuan" />
        <input type="submit" name="ThoiKhoaBieu1$btnTuanHienTai" value="Tuần: 14/09/2026 - 20/09/2026" />
        <table id="ThoiKhoaBieu1_Table1">
            <tr class="Headerrow"><td>Tiết</td><td>Thứ 2 (14/09)</td><td>Thứ 3 (15/09)</td><td>Thứ 4 (16/09)</td><td>Thứ 5 (17/09)</td><td>Thứ 6 (18/09)</td><td>Thứ 7 (19/09)</td><td>Chủ nhật (20/09)</td></tr>
        </table>
        """
        # Test by option value "136"
        client, page = self._make_mock_client(html_before)
        def mock_postback(*args, **kwargs):
            page.html = html_after
        page.postback.side_effect = mock_postback

        entries = fetch_schedule_http(client, selected_semester="136")
        self.assertEqual(entries, [])

        # Test by option label "HK1/2026-2027"
        client, page = self._make_mock_client(html_before)
        page.postback.side_effect = mock_postback
        entries = fetch_schedule_http(client, selected_semester="HK1/2026-2027")
        self.assertEqual(entries, [])

    def test_exam_malformed_tab_raises_protocol_error(self) -> None:
        html = """
        <select name="LichThi1$cboHocKy"><option selected="selected" value="136">HK1/2026-2027</option></select>
        <table id="LichThi1_Menu1">
            <tr><td><a href="javascript:__doPostBack('LichThi1$Menu1','0')">Midterm</a></td></tr>
        </table>
        <div>Missing LichThi1_GiuaKyTable container here</div>
        """
        client, page = self._make_mock_client(html)
        with self.assertRaises(TDTUProtocolError) as ctx:
            fetch_exam_schedule_http(client)
        self.assertIn("Expected exam table container", str(ctx.exception))

    def test_exam_valid_empty_tab_returns_empty_list(self) -> None:
        html = """
        <select name="LichThi1$cboHocKy"><option selected="selected" value="136">HK1/2026-2027</option></select>
        <table id="LichThi1_Menu1">
            <tr><td><a href="javascript:__doPostBack('LichThi1$Menu1','0')">Midterm</a></td></tr>
        </table>
        <table id="LichThi1_GiuaKyTable">
            <tr class="Headerrow"><td>Môn học</td><td>Ngày thi</td><td>Giờ thi</td></tr>
        </table>
        """
        client, page = self._make_mock_client(html)
        with patch.dict("os.environ", {"TARGET_EXAM_TYPES": "midterm"}):
            exams = fetch_exam_schedule_http(client)
        self.assertEqual(exams, [])

    def test_exam_semester_verification_by_label_and_value(self) -> None:
        html_before = """
        <select name="LichThi1$cboHocKy">
            <option value="135">HK3/2025-2026</option>
            <option value="136">HK1/2026-2027</option>
        </select>
        <table id="LichThi1_Menu1">
            <tr><td><a href="javascript:__doPostBack('LichThi1$Menu1','0')">Midterm</a></td></tr>
        </table>
        <table id="LichThi1_GiuaKyTable"><tr class="Headerrow"><td>Môn</td></tr></table>
        """
        html_after = """
        <select name="LichThi1$cboHocKy">
            <option value="135">HK3/2025-2026</option>
            <option value="136" selected="selected">HK1/2026-2027</option>
        </select>
        <table id="LichThi1_Menu1">
            <tr><td><a href="javascript:__doPostBack('LichThi1$Menu1','0')">Midterm</a></td></tr>
        </table>
        <table id="LichThi1_GiuaKyTable"><tr class="Headerrow"><td>Môn</td></tr></table>
        """
        client, page = self._make_mock_client(html_before)
        def mock_postback(*args, **kwargs):
            page.html = html_after
        page.postback.side_effect = mock_postback

        with patch.dict("os.environ", {"TARGET_EXAM_TYPES": "midterm"}):
            # Test by value "136"
            exams = fetch_exam_schedule_http(client, selected_semester="136")
            self.assertEqual(exams, [])

            # Test by text "HK1/2026-2027"
            client, page = self._make_mock_client(html_before)
            page.postback.side_effect = mock_postback
            exams = fetch_exam_schedule_http(client, selected_semester="HK1/2026-2027")
            self.assertEqual(exams, [])

    @staticmethod
    def _build_weekly_html(
        options: list[tuple[str, str, bool]],
        week_start: dt.date = dt.date(2026, 8, 31),
        course_text: str | None = None,
        include_next_btn: bool = False,
    ) -> str:
        opt_tags = "\n".join(
            '<option value="{val}"{sel}>{txt}</option>'.format(
                val=val,
                sel=' selected="selected"' if sel else "",
                txt=txt,
            )
            for val, txt, sel in options
        )
        week_end = week_start + dt.timedelta(days=6)
        week_label = f"Tuần: {week_start.strftime('%d/%m/%Y')} - {week_end.strftime('%d/%m/%Y')}"
        day_names = ["Thứ 2", "Thứ 3", "Thứ 4", "Thứ 5", "Thứ 6", "Thứ 7", "Chủ nhật"]
        day_headers = "".join(
            f"<td>{day_names[i]} ({(week_start + dt.timedelta(days=i)).strftime('%d/%m')})</td>"
            for i in range(7)
        )
        next_btn = '<input type="submit" name="ThoiKhoaBieu1$btnTuanSau" value=">>" />' if include_next_btn else ""
        cell = f"<span>{course_text}<br/>Phòng: A0101<br/>Tiết: 123</span>" if course_text else "-"
        return f"""
        <select name="ThoiKhoaBieu1$cboHocKy">{opt_tags}</select>
        <input type="radio" name="ThoiKhoaBieu1$radChonLua" id="ThoiKhoaBieu1_radXemTKBTheoTuan" value="radXemTKBTheoTuan" />
        <input type="submit" name="ThoiKhoaBieu1$btnTuanHienTai" value="{week_label}" />
        {next_btn}
        <table id="ThoiKhoaBieu1_Table1">
            <tr class="Headerrow">
                <td>Tiết</td>
                {day_headers}
            </tr>
            <tr><td>Tiết 1</td><td>{cell}</td><td>-</td><td>-</td><td>-</td><td>-</td><td>-</td><td>-</td></tr>
        </table>
        """

    def test_schedule_reads_target_semester_env_and_trims_whitespace(self) -> None:
        html_before = self._build_weekly_html([("135", "HK3/2025-2026", True), ("136", "HK1/2026-2027", False)])
        html_after = self._build_weekly_html([("135", "HK3/2025-2026", False), ("136", "HK1/2026-2027", True)])
        client, page = self._make_mock_client(html_before)
        postback_targets = []

        def mock_postback(*args, **kwargs):
            postback_targets.append(kwargs.get("event_target"))
            if kwargs.get("event_target") == "ThoiKhoaBieu1$cboHocKy":
                page.html = html_after

        page.postback.side_effect = mock_postback
        with patch.dict("os.environ", {"TARGET_SEMESTER": "  HK1/2026-2027  "}):
            entries = fetch_schedule_http(client, selected_semester=None)

        self.assertEqual(entries, [])
        self.assertIn("ThoiKhoaBieu1$cboHocKy", postback_targets)

    def test_schedule_raises_protocol_error_when_target_semester_not_found(self) -> None:
        html = self._build_weekly_html([("136", "HK1/2026-2027", True)])
        client, _ = self._make_mock_client(html)
        with patch.dict("os.environ", {"TARGET_SEMESTER": "HK2/2099-2100"}):
            with self.assertRaises(TDTUProtocolError) as ctx:
                fetch_schedule_http(client)
        self.assertIn("not found in dropdown options", str(ctx.exception))

    def test_schedule_skips_expected_week_start_when_target_semester_set_but_enforces_next_week(self) -> None:
        html_w1 = self._build_weekly_html(
            [("136", "HK1/2026-2027", True)],
            week_start=dt.date(2027, 1, 18),
            course_text="Toán rời rạc",
            include_next_btn=True,
        )
        html_w2_bad = self._build_weekly_html(
            [("136", "HK1/2026-2027", True)],
            week_start=dt.date(2027, 1, 18),
            course_text="Toán rời rạc",
            include_next_btn=True,
        )
        client, page = self._make_mock_client(html_w1)

        def mock_postback(*args, **kwargs):
            if kwargs.get("event_target") == "ThoiKhoaBieu1$btnTuanSau":
                page.html = html_w2_bad

        page.postback.side_effect = mock_postback
        with patch.dict("os.environ", {"TARGET_SEMESTER": "HK1/2026-2027"}):
            # Initial week differs from expected_week_start (2026-08-31 vs 2027-01-18),
            # which is allowed when TARGET_SEMESTER is set, but +1 week must still advance!
            with self.assertRaises(TDTUProtocolError) as ctx:
                fetch_schedule_http(client, max_weeks=2, expected_week_start=dt.date(2026, 8, 31))
        self.assertIn("Schedule week +1", str(ctx.exception))

    def test_auto_switch_month_12_hk1_empty_switches_to_hk2(self) -> None:
        opts_hk1 = [("136", "HK1/2026-2027", True), ("137", "HK2/2026-2027", False)]
        opts_hk2 = [("136", "HK1/2026-2027", False), ("137", "HK2/2026-2027", True)]
        html_hk1 = self._build_weekly_html(opts_hk1, course_text=None)
        html_hk2 = self._build_weekly_html(opts_hk2, course_text="Lập trình Web")

        client, page = self._make_mock_client(html_hk1)

        def mock_postback(*args, **kwargs):
            if kwargs.get("event_target") == "ThoiKhoaBieu1$cboHocKy":
                page.html = html_hk2

        page.postback.side_effect = mock_postback
        with (
            patch.dict("os.environ", {}, clear=False),
            patch("time_utils.local_today", return_value=dt.date(2026, 12, 20)),
        ):
            import os
            os.environ.pop("TARGET_SEMESTER", None)
            rows = fetch_schedule_http(client)

        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["subject_name"], "Lập trình Web")

    def test_auto_switch_month_5_hk2_empty_he_empty_switches_to_hk1_next_year(self) -> None:
        opts_hk2 = [("137", "HK2/2026-2027", True), ("138", "HK Hè/2026-2027", False), ("139", "HK1/2027-2028", False)]
        opts_he = [("137", "HK2/2026-2027", False), ("138", "HK Hè/2026-2027", True), ("139", "HK1/2027-2028", False)]
        opts_hk1 = [("137", "HK2/2026-2027", False), ("138", "HK Hè/2026-2027", False), ("139", "HK1/2027-2028", True)]

        html_hk2 = self._build_weekly_html(opts_hk2, course_text=None)
        html_he = self._build_weekly_html(opts_he, course_text=None)
        html_hk1 = self._build_weekly_html(opts_hk1, course_text="Cơ sở dữ liệu")

        client, page = self._make_mock_client(html_hk2)
        switched_values = []

        def mock_postback(*args, **kwargs):
            if kwargs.get("event_target") == "ThoiKhoaBieu1$cboHocKy":
                val = kwargs["extra"]["ThoiKhoaBieu1$cboHocKy"]
                switched_values.append(val)
                page.html = html_he if val == "138" else html_hk1

        page.postback.side_effect = mock_postback
        with (
            patch.dict("os.environ", {}, clear=False),
            patch("time_utils.local_today", return_value=dt.date(2027, 5, 25)),
        ):
            import os
            os.environ.pop("TARGET_SEMESTER", None)
            rows = fetch_schedule_http(client)

        self.assertEqual(switched_values, ["138", "139"])
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["subject_name"], "Cơ sở dữ liệu")

    def test_auto_switch_does_not_run_outside_transition_months(self) -> None:
        opts = [("136", "HK1/2026-2027", True), ("137", "HK2/2026-2027", False)]
        html = self._build_weekly_html(opts, course_text=None)
        client, page = self._make_mock_client(html)

        with (
            patch.dict("os.environ", {}, clear=False),
            patch("time_utils.local_today", return_value=dt.date(2026, 9, 15)),
        ):
            import os
            os.environ.pop("TARGET_SEMESTER", None)
            rows = fetch_schedule_http(client)

        self.assertEqual(rows, [])
        targets = [c.kwargs.get("event_target") for c in page.postback.call_args_list]
        self.assertNotIn("ThoiKhoaBieu1$cboHocKy", targets)

    def test_auto_switch_does_not_run_when_target_semester_explicit(self) -> None:
        opts = [("136", "HK1/2026-2027", True), ("137", "HK2/2026-2027", False)]
        html = self._build_weekly_html(opts, course_text=None)
        client, page = self._make_mock_client(html)

        with (
            patch.dict("os.environ", {"TARGET_SEMESTER": "HK1/2026-2027"}),
            patch("time_utils.local_today", return_value=dt.date(2026, 12, 20)),
        ):
            rows = fetch_schedule_http(client)

        self.assertEqual(rows, [])
        targets = [c.kwargs.get("event_target") for c in page.postback.call_args_list]
        self.assertNotIn("ThoiKhoaBieu1$cboHocKy", targets)

    def test_auto_switch_returns_empty_when_next_semester_also_empty(self) -> None:
        opts_hk1 = [("136", "HK1/2026-2027", True), ("137", "HK2/2026-2027", False)]
        opts_hk2 = [("136", "HK1/2026-2027", False), ("137", "HK2/2026-2027", True)]
        html_hk1 = self._build_weekly_html(opts_hk1, course_text=None)
        html_hk2 = self._build_weekly_html(opts_hk2, course_text=None)

        client, page = self._make_mock_client(html_hk1)

        def mock_postback(*args, **kwargs):
            if kwargs.get("event_target") == "ThoiKhoaBieu1$cboHocKy":
                page.html = html_hk2

        page.postback.side_effect = mock_postback
        with (
            patch.dict("os.environ", {}, clear=False),
            patch("time_utils.local_today", return_value=dt.date(2026, 12, 20)),
        ):
            import os
            os.environ.pop("TARGET_SEMESTER", None)
            rows = fetch_schedule_http(client)

        self.assertEqual(rows, [])

    def test_semester_helpers(self) -> None:
        with patch.dict("os.environ", {"TARGET_SEMESTER": "  HK2/2026-2027  "}):
            self.assertEqual(resolve_target_semester(None), "HK2/2026-2027")
            self.assertEqual(resolve_target_semester("  "), "HK2/2026-2027")
            self.assertEqual(resolve_target_semester(" HK1/2026-2027 "), "HK1/2026-2027")

        with patch.dict("os.environ", {"TARGET_SEMESTER": "   "}):
            self.assertIsNone(resolve_target_semester(None))

        self.assertTrue(is_near_semester_end(dt.date(2026, 5, 1)))
        self.assertTrue(is_near_semester_end(dt.date(2026, 7, 15)))
        self.assertTrue(is_near_semester_end(dt.date(2026, 12, 31)))
        self.assertFalse(is_near_semester_end(dt.date(2026, 9, 1)))

        options = [
            {"value": "136", "text": "HK1/2026-2027"},
            {"value": "137", "text": "HK2/2026-2027"},
            {"value": "138", "text": "HK Hè/2026-2027"},
            {"value": "139", "text": "HK1/2027-2028"},
        ]
        self.assertEqual(
            [o["value"] for o in find_next_semester_options(options, options[0])],
            ["137"],
        )
        self.assertEqual(
            [o["value"] for o in find_next_semester_options(options, options[1])],
            ["138", "139"],
        )
        self.assertEqual(
            [o["value"] for o in find_next_semester_options(options, options[2])],
            ["139"],
        )
        # Fallback to today.month when current_opt is None
        self.assertEqual(
            [o["value"] for o in find_next_semester_options(options, None, today=dt.date(2026, 12, 20))],
            ["137"],
        )
        # HK3 recognized as summer; unrelated word containing "he" (e.g. "other") not misclassified
        hk3_options = [
            {"value": "135", "text": "HK3/2025-2026"},
            {"value": "136", "text": "HK1/2026-2027"},
            {"value": "999", "text": "other/2025-2026"},
        ]
        self.assertEqual(
            [o["value"] for o in find_next_semester_options(hk3_options, hk3_options[0])],
            ["136"],
        )
        self.assertEqual(
            [o["value"] for o in find_next_semester_options(hk3_options, hk3_options[2], today=dt.date(2026, 12, 20))],
            [],
        )
        # Audit semesters ("HK dự thính") must never match regular HK1/HK2
        duthinh_options = [
            {"value": "139", "text": "HK dự thính 1/2026-2027"},
            {"value": "140", "text": "HK dự thính 2/2026-2027"},
            {"value": "136", "text": "HK1/2026-2027"},
            {"value": "137", "text": "HK2/2026-2027"},
        ]
        self.assertEqual(
            [o["value"] for o in find_next_semester_options(duthinh_options, duthinh_options[2])],
            ["137"],
        )


if __name__ == "__main__":
    unittest.main()
