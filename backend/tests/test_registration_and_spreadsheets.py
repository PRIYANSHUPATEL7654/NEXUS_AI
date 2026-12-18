import csv
import io
import tempfile
import tracemalloc
import unittest
from pathlib import Path

from openpyxl import Workbook

from app.schemas import UserProfileUpdate, UserRegister
from app.services.document_extraction import extract_document
from app.services.money_file_parser import parse_money_file


HEADER = ["Date", "Description", "Amount"]
ROW = ["01/12/2026", "Synthetic shop", "-10"]


class RegistrationTimezoneTests(unittest.TestCase):
    def timezone(self, **extra) -> str:
        return UserRegister(name="Synthetic", email="a@example.com", age=30, password="x" * 12, **extra).timezone

    def test_browser_timezone_is_used_with_an_india_default(self):
        cases = {
            "Europe/Paris": "Europe/Paris", "Asia/Calcutta": "Asia/Kolkata",
            "": "Asia/Kolkata", None: "Asia/Kolkata", "Not/AZone": "Asia/Kolkata",
            "../../etc/passwd": "Asia/Kolkata", "x" * 500: "Asia/Kolkata",
        }
        self.assertEqual(self.timezone(), "Asia/Kolkata")
        for supplied, expected in cases.items():
            with self.subTest(supplied=supplied):
                self.assertEqual(self.timezone(timezone=supplied), expected)

    def test_profile_edits_still_reject_unknown_timezones(self):
        self.assertEqual(UserProfileUpdate(timezone="Asia/Calcutta").timezone, "Asia/Kolkata")
        with self.assertRaises(ValueError):
            UserProfileUpdate(timezone="Not/AZone")


class SpreadsheetLimitTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.directory = Path(directory.name)

    def csv_file(self, rows) -> Path:
        path = self.directory / "sample.csv"
        output = io.StringIO()
        csv.writer(output, lineterminator="\n").writerows(rows)
        path.write_text(output.getvalue(), encoding="utf-8")
        return path

    def sparse_workbook(self, cell: str, sheets: int = 1) -> Path:
        """A tiny workbook whose last used cell is far from the data."""
        workbook = Workbook()
        for index in range(sheets):
            sheet = workbook.active if index == 0 else workbook.create_sheet()
            sheet.append(HEADER)
            sheet.append(ROW)
            sheet[cell] = "far away"
        path = self.directory / "sparse.xlsx"
        workbook.save(path)
        return path

    def test_filled_row_limit(self):
        # The header counts as a filled row.
        allowed = parse_money_file(self.csv_file([HEADER] + [ROW] * 19_999), ".csv")
        self.assertEqual(len(allowed.transactions), 19_999)
        with self.assertRaisesRegex(ValueError, "20,000 filled rows"):
            parse_money_file(self.csv_file([HEADER] + [ROW] * 20_000), ".csv")

    def test_total_row_limit_includes_empty_rows(self):
        with self.assertRaisesRegex(ValueError, "100,000 rows"):
            parse_money_file(self.csv_file([HEADER, ROW] + [["", "", ""]] * 100_000), ".csv")

    def test_column_limit(self):
        with self.assertRaisesRegex(ValueError, "200 columns"):
            parse_money_file(self.csv_file([HEADER + ["x"] * 198, ROW]), ".csv")
        with self.assertRaisesRegex(ValueError, "200 columns"):
            parse_money_file(self.sparse_workbook("GS1"), ".xlsx")
        self.assertEqual(len(parse_money_file(self.csv_file([HEADER + [""] * 300, ROW]), ".csv").transactions), 1)

    def test_tiny_file_with_a_distant_cell_is_refused_without_high_memory(self):
        path = self.sparse_workbook("CV1048576")
        self.assertLess(path.stat().st_size, 10_000)
        tracemalloc.start()
        self.addCleanup(tracemalloc.stop)
        with self.assertRaisesRegex(ValueError, "100,000 rows"):
            parse_money_file(path, ".xlsx")
        self.assertLess(tracemalloc.get_traced_memory()[1], 60 * 1024 * 1024)

    def test_text_extraction_stops_scanning_distant_cells(self):
        result = extract_document(self.sparse_workbook("XFD1048576"), ".xlsx")
        self.assertIn("Synthetic shop", result.text)
        self.assertIn("100000 rows", result.warnings[0])

    def test_limits_count_every_sheet_together(self):
        with self.assertRaisesRegex(ValueError, "100,000 rows"):
            parse_money_file(self.sparse_workbook("A60000", sheets=2), ".xlsx")

    def test_empty_rows_do_not_shift_reported_row_numbers(self):
        result = parse_money_file(self.csv_file([HEADER, ["", "", ""], ROW]), ".csv")
        self.assertEqual(result.transactions[0].source_location, "CSV, row 3")


if __name__ == "__main__":
    unittest.main()
