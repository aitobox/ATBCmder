"""Filters and sort order of table rows, for sheets in memory and CSV files on disk. Qt-free."""
from __future__ import annotations

from array import array
from dataclasses import dataclass
from enum import Enum
from operator import itemgetter
from typing import Callable, Iterable, Optional, Sequence

from .spreadsheet_helpers import parse_numeric_cell

Row = Sequence[str]


class FilterKind(Enum):
    CONTAINS = "contains"
    EQUALS = "equals"
    EMPTY = "empty"
    NOT_EMPTY = "not_empty"

    @property
    def needs_value(self) -> bool:
        return self in (FilterKind.CONTAINS, FilterKind.EQUALS)


@dataclass(frozen=True)
class ColumnFilter:
    """A condition on the cells of one column; letter case does not matter."""

    column: int
    kind: FilterKind
    value: str = ""

    def matcher(self) -> Callable[[Row], bool]:
        column, needle = self.column, self.value.strip().casefold()

        def cell(row: Row) -> str:
            return row[column].strip() if column < len(row) else ""

        if self.kind is FilterKind.EMPTY:
            return lambda row: not cell(row)
        if self.kind is FilterKind.NOT_EMPTY:
            return lambda row: bool(cell(row))
        if self.kind is FilterKind.CONTAINS:
            return lambda row: needle in cell(row).casefold()
        number = parse_numeric_cell(needle)
        if number is None:
            return lambda row: cell(row).casefold() == needle
        return lambda row: cell(row).casefold() == needle or parse_numeric_cell(cell(row)) == number


@dataclass(frozen=True)
class Arrangement:
    """Which rows are shown and in what order. The first row always stays on top."""

    text: str = ""
    filters: tuple[ColumnFilter, ...] = ()
    #: Column and whether it is ascending.
    sort: Optional[tuple[int, bool]] = None

    @property
    def is_plain(self) -> bool:
        return not (self.text.strip() or self.filters or self.sort)

    def apply(self, rows: Iterable[tuple[int, Row]]) -> array:
        """Numbers of the shown rows among the numbered *rows*."""
        matchers = [condition.matcher() for condition in self.filters]
        if needle := self.text.strip().casefold():
            matchers.append(lambda row: any(needle in cell.casefold() for cell in row))
        shown = array("Q")
        column, ascending = self.sort or (-1, True)
        numbers: list[tuple[float, int]] = []
        texts: list[tuple[str, int]] = []
        empty: list[int] = []
        for number, row in rows:
            if number == 0:
                shown.append(0)
                continue
            if not all(matches(row) for matches in matchers):
                continue
            if column < 0:
                shown.append(number)
                continue
            cell = row[column].strip() if column < len(row) else ""
            if not cell:
                empty.append(number)
            elif (value := parse_numeric_cell(cell)) is not None:
                numbers.append((value, number))
            else:
                texts.append((cell.casefold(), number))
        for group in (numbers, texts) if ascending else (texts, numbers):
            group.sort(key=itemgetter(0), reverse=not ascending)
            shown.extend(number for _key, number in group)
        shown.extend(empty)
        return shown
