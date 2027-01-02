"""Find in a document that is shown in parts: counts and steps through all of them."""
from __future__ import annotations

import re
from typing import Callable, Optional

from .document_search import DocumentSearch, TextWidget, compile_query
from .html_slices import slices_to_text
from .paged_preview import PagedPreview
from .panel_job import JobContext, PanelJobSlot
from .search_bar import ViewerSearchBar

_Query = tuple[str, bool, bool, bool]


class PagedSearch(DocumentSearch):
    """Searches the part in view in the browser, and the text of the other parts on a worker."""

    def __init__(
        self, search_bar: ViewerSearchBar, widget_provider: Callable[[], TextWidget],
        preview: PagedPreview,
    ) -> None:
        super().__init__(search_bar, widget_provider)
        self._preview = preview
        self._job = PanelJobSlot(self)
        self._query: Optional[_Query] = None
        #: Matches in each part; None until they have been counted.
        self._counts: Optional[list[int]] = None
        self._texts: list[str] = []
        #: After a step to another part: 1 selects its first match, -1 its last one.
        self._direction = 0
        preview.filled.connect(self._on_part_filled)
        preview.parts_changed.connect(self._on_parts_changed)

    # -- results ----------------------------------------------------------------

    def refresh(self) -> None:
        bar = self._bar
        query = None if bar is None else (bar.search_text, bar.case_sensitive, bar.whole_word, bar.is_regex)
        if query != self._query:
            self._query = query
            self._forget_counts()
        super().refresh()
        if not self._is_paged() or bar is None or not bar.search_text or bar.regex_error:
            return
        if self._counts is None:
            self._count_all()
        else:
            self._settle()

    def _report(self) -> None:
        bar = self._bar
        if bar is None or not self._is_paged():
            super()._report()
            return
        found, counts = len(self._matches), self._counts
        if counts is None:
            bar.set_match_info(self._index + 1, found, counting=True)
            return
        counts[self._preview.index] = found  # what Qt shows is decisive
        bar.set_match_info(
            sum(counts[:self._preview.index]) + self._index + 1 if found else 0, sum(counts))

    def _settle(self) -> None:
        """Choose the match to show in the part that is now in view."""
        direction, self._direction = self._direction, 0
        if self._matches:
            if direction < 0:
                self._index = len(self._matches) - 1
                self._show_current()
        elif not self._preview.is_filling:
            self._go(direction or 1)

    # -- stepping ---------------------------------------------------------------

    def find_next(self) -> None:
        if not self._step_to_other_part(1):
            super().find_next()

    def find_prev(self) -> None:
        if not self._step_to_other_part(-1):
            super().find_prev()

    def _step_to_other_part(self, direction: int) -> bool:
        if self._direction:
            return True  # the other part is still being filled
        if not self._is_paged() or not self._counts or self._debounce.isActive():
            return False
        edge = len(self._matches) - 1 if direction > 0 else 0
        return (not self._matches or self._index == edge) and self._go(direction)

    def _go(self, direction: int) -> bool:
        """Show the nearest other part with matches; False if there is none."""
        counts, here = self._counts or [], self._preview.index
        for distance in range(1, len(counts)):
            part = (here + direction * distance) % len(counts)
            if counts[part]:
                self._direction = direction
                self._preview.show_part(part)
                return True
        return False

    # -- counting -----------------------------------------------------------------

    def _is_paged(self) -> bool:
        provider = self._widget_provider
        return len(self._preview.parts) > 1 and provider is not None and provider() is self._preview.browser

    def _forget_counts(self) -> None:
        self._job.cancel()
        self._counts = None
        self._direction = 0

    def _count_all(self) -> None:
        if not self._preview.is_complete or self._query is None:
            return  # the preview says when it is
        text, case_sensitive, whole_word, is_regex = self._query
        pattern = compile_query(
            text, case_sensitive=case_sensitive, whole_word=whole_word, is_regex=is_regex)
        parts = [part.slices for part in self._preview.parts]
        known, limit = self._texts, self.MAX_MATCHES

        def work(context: JobContext) -> tuple[list[str], list[int]]:
            texts = known or [slices_to_text(slices, context.check_and_yield) for slices in parts]
            return texts, [_count(pattern, part_text, limit, context) for part_text in texts]

        self._job.start(work, on_done=self._show_counts)

    def _show_counts(self, result: tuple[list[str], list[int]]) -> None:
        self._texts, self._counts = result
        if self._preview.is_filling:
            return  # the search runs again once the part is in place
        self._report()
        self._settle()

    def _on_part_filled(self) -> None:
        bar = self._bar
        if bar is not None and not bar.isHidden() and bar.search_text:
            self.refresh()  # matches found so far point into the replaced text

    def _on_parts_changed(self) -> None:
        if not self._preview.parts:  # another document, or the same one rendered again
            self._forget_counts()
            self._texts = []
        elif (self._preview.is_complete and self._counts is None and self._query is not None
              and self._query[0] and not self._preview.is_filling):
            self._on_part_filled()

    def clear(self) -> None:
        super().clear()
        self._forget_counts()
        self._query = None

    def cleanup(self) -> None:
        self._job.cancel()
        super().cleanup()


def _count(pattern: re.Pattern[str], text: str, limit: int, context: JobContext) -> int:
    found = 0
    for index, match in enumerate(pattern.finditer(text)):
        if index % 512 == 0:
            context.check()
        found += match.end() > match.start()
        if found >= limit:
            break
    return found
