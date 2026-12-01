"""Write synthetic workbooks to measure speed and memory on large tables.

Usage: python scripts/make_big_sample.py ROWS OUTPUT.xlsx [mutate]

The table has 30 columns (an ``Id`` key, text, numbers, dates, booleans). With
``mutate`` about 1 % of the rows are changed, 0.1 % are removed and 0.1 % are
added, so a second file made this way is a realistic "next version".
"""

from __future__ import annotations

import datetime
import random
import sys

from openpyxl import Workbook


def row(i: int) -> list[object]:
    """Deterministic data of row ``i``."""
    rng = random.Random(i)
    head: list[object] = [
        f"A{i:07d}",
        f"Person {i}",
        rng.choice("ABCDE"),
        rng.randint(300000, 900000),
        round(rng.random() * 1000, 2),
        datetime.date(2010, 1, 1) + datetime.timedelta(days=i % 5000),
        rng.random() < 0.9,
    ]
    rest: list[object] = [
        rng.randint(0, 10**6) if j % 3 else f"txt{rng.randint(0, 999)}" for j in range(23)
    ]
    return head + rest


def main() -> None:
    """Create the workbook."""
    rows, out = int(sys.argv[1]), sys.argv[2]
    mutate = len(sys.argv) > 3 and sys.argv[3] == "mutate"
    book = Workbook(write_only=True)
    sheet = book.create_sheet("Data")
    sheet.append(
        ["Id", "Name", "Dept", "Salary", "Bonus", "Start", "Active"]
        + [f"Col{i}" for i in range(23)]
    )
    changes = random.Random(99)
    for i in range(rows):
        values = row(i)
        if mutate:
            if changes.random() < 0.001:
                continue
            if changes.random() < 0.01:
                values[3] = int(values[3]) + 1000  # type: ignore[call-overload]
                values[7] = -1
        sheet.append(values)
        if mutate and changes.random() < 0.001:
            sheet.append([f"N{i:07d}", *row(i)[1:]])
    book.save(out)


if __name__ == "__main__":
    main()
