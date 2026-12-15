"""Tests for terminal formatting helpers (pure logic, no I/O)."""

from __future__ import annotations

import os
import unittest
from unittest import mock

from modelmanage.formatting import (
    Style,
    format_bytes,
    format_duration,
    render_table,
    use_color,
)


class FormatBytesTests(unittest.TestCase):
    def test_bytes_are_integers_without_decimals(self):
        self.assertEqual(format_bytes(0), "0 B")
        self.assertEqual(format_bytes(512), "512 B")
        self.assertEqual(format_bytes(1023), "1023 B")

    def test_unit_boundaries(self):
        self.assertEqual(format_bytes(1024), "1.00 KB")
        self.assertEqual(format_bytes(1536), "1.50 KB")
        self.assertEqual(format_bytes(1024**2), "1.00 MB")
        self.assertEqual(format_bytes(1024**3), "1.00 GB")

    def test_huge_values_stay_in_pb(self):
        self.assertTrue(format_bytes(1024**6).endswith(" PB"))


class FormatDurationTests(unittest.TestCase):
    def test_sub_minute(self):
        self.assertEqual(format_duration(0), "0s")
        self.assertEqual(format_duration(45), "45s")

    def test_minutes_hours_days(self):
        self.assertEqual(format_duration(125), "2m 5s")
        self.assertEqual(format_duration(3725), "1h 2m")
        self.assertEqual(format_duration(90061), "1d 1h")

    def test_negative_clamps_to_zero(self):
        self.assertEqual(format_duration(-5), "0s")


class RenderTableTests(unittest.TestCase):
    def test_columns_align_to_widest_cell(self):
        table = render_table(["A", "BB"], [["1", "22"], ["333", "4"]])
        lines = table.splitlines()
        self.assertEqual(len(lines), 4)  # header, separator, 2 rows
        self.assertIn("333", lines[3])
        self.assertTrue(lines[3].endswith("4"))

    def test_right_align_pads_left(self):
        table = render_table(["N"], [["7"], ["42"]], right_align={0})
        rows = table.splitlines()[2:]
        self.assertEqual([r.strip() for r in rows], ["7", "42"])
        self.assertTrue(rows[0].startswith(" "), rows)

    def test_row_wider_than_headers_does_not_crash(self):
        # Regression: widths were sized by the header row only, so a wider
        # data row raised IndexError in fmt_row.
        table = render_table(["A"], [["1", "22"]])
        self.assertIn("22", table.splitlines()[-1])

    def test_empty_rows_still_renders_header(self):
        table = render_table(["A", "B"], [])
        self.assertEqual(len(table.splitlines()), 2)


class UseColorTests(unittest.TestCase):
    def test_no_color_wins_over_force_color(self):
        env = {"NO_COLOR": "1", "FORCE_COLOR": "1"}
        with mock.patch.dict(os.environ, env, clear=True):
            self.assertFalse(use_color())

    def test_force_color_enables_for_pipe(self):
        with mock.patch.dict(os.environ, {"FORCE_COLOR": "1"}, clear=True):
            self.assertTrue(use_color())

    def test_non_tty_stream_disables_color(self):
        class FakePipe:
            def isatty(self):
                return False

        with mock.patch.dict(os.environ, {}, clear=True):
            self.assertFalse(use_color(FakePipe()))


class StyleWrapTests(unittest.TestCase):
    def test_disabled_or_no_codes_returns_text_unchanged(self):
        self.assertEqual(Style.wrap("hi", Style.BOLD, enabled=False), "hi")
        self.assertEqual(Style.wrap("hi", enabled=True), "hi")

    def test_enabled_wraps_with_codes_and_reset(self):
        self.assertEqual(
            Style.wrap("hi", Style.BOLD, enabled=True),
            f"{Style.BOLD}hi{Style.RESET}",
        )


if __name__ == "__main__":
    unittest.main()
