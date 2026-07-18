"""
Reference solution for history.py — off-by-one bug is fixed.
"""

from typing import List


class CalculatorHistory:
    def __init__(self):
        self._records: List[str] = []

    def record(self, entry: str) -> None:
        self._records.append(entry)

    def get_all(self) -> List[str]:
        return list(self._records)

    def get_last_n_results(self, n: int) -> List[str]:
        """Return the last n entries (fixed — uses self._records[-n:])."""
        if n <= 0:
            return []
        if n >= len(self._records):
            return list(self._records)
        return self._records[-n:]

    def clear(self) -> None:
        self._records.clear()

    def __len__(self) -> int:
        return len(self._records)
