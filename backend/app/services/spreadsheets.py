"""Bounded spreadsheet reading shared by document and Money imports."""

from collections.abc import Iterable, Iterator


MAX_FILLED_ROWS = 20_000
MAX_TOTAL_ROWS = 100_000
MAX_COLUMNS = 200


class SpreadsheetLimitError(ValueError):
    """Raised when a sheet is too large to import completely."""


def is_filled(row: Iterable[object]) -> bool:
    return any(value is not None and str(value).strip() for value in row)


class RowBudget:
    """Counts rows across every sheet of one file while they are streamed."""

    def __init__(self) -> None:
        self.total = 0
        self.filled = 0

    def read(self, rows: Iterable[Iterable[object]]) -> Iterator[list[object]]:
        """Yield rows, stopping with an error before an oversized sheet is loaded."""
        for row in rows:
            self.total += 1
            if self.total > MAX_TOTAL_ROWS:
                raise SpreadsheetLimitError(
                    f"This file has more than {MAX_TOTAL_ROWS:,} rows, including empty ones. "
                    "Delete the unused rows and upload it again"
                )
            values = list(row)
            if len(values) > MAX_COLUMNS:
                if is_filled(values[MAX_COLUMNS:]):
                    raise SpreadsheetLimitError(f"This file has more than {MAX_COLUMNS} columns")
                values = values[:MAX_COLUMNS]
            if is_filled(values):
                self.filled += 1
                if self.filled > MAX_FILLED_ROWS:
                    raise SpreadsheetLimitError(
                        f"This file has more than {MAX_FILLED_ROWS:,} filled rows. "
                        "Split it into smaller files"
                    )
                yield values
            else:
                # Empty rows stay in place so reported row numbers remain correct.
                yield []
