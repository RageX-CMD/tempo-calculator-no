from __future__ import annotations

import csv
from pathlib import Path


def _read_csv(path: Path, delimiter: str = ",") -> list[dict[str, str]]:
    """Read a spreadsheet export into a list of column-name -> value rows."""
    try:
        with path.open(mode="r", encoding="utf-8-sig", errors="replace") as f:
            rows = list(csv.reader(f, delimiter=delimiter))
    except FileNotFoundError:
        return []

    start = 0
    while start < len(rows) and all(str(value).strip() == "" for value in rows[start]):
        start += 1
    if start >= len(rows):
        return []

    header = rows[start]
    data_rows = rows[start + 1 :]
    result: list[dict[str, str]] = []
    for row in data_rows:
        if not any(str(value).strip() for value in row):
            continue
        result.append({header[i]: row[i] if i < len(row) else "" for i in range(len(header))})
    return result
