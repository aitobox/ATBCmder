"""
Archive pack/extract commands.

Split out of ``main_window.py`` (issue #130).
"""
from __future__ import annotations

import logging
import os

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QMessageBox

from ..core.i18n import tr
from .file_panel import FilePanel
from .main_window_support import _safe_delete_later
from atbcmder.core.theme_metrics import insets, space

logger = logging.getLogger(__name__)


def _resolve_archive_parent_dir(path: str) -> str:
    """Resolve the parent directory of a local path or scheme URI without corrupting ``://``."""
    if not path:
        return ""
    if "://" in path:
        stripped = path.rstrip("/")
        parent, _, _ = stripped.rpartition("/")
        # Guard against stripping down to bare scheme prefix such as "vfs://" or "vfs:/".
        if not parent or parent.endswith(":/") or parent.endswith(":"):
            return ""
        return parent
    return os.path.dirname(os.path.normpath(path))


def _is_virtual_or_search_path(path: str) -> bool:
    """Return True when *path* is a virtual/remote/search URI rather than a local directory."""
    return bool(path) and (path.startswith("search://") or "://" in path)


class ArchiveMixin:
    """Archive pack/extract commands. Mixed into ``MainWindow``."""

    def _add_archive_bg_indicator(
        self,
        worker,
        dialog,
        title: str,
        panels_to_refresh: list,
    ) -> None:
        """Register a backgrounded archive operation with the mini drive-bar indicator.

        Reuses the generic _add_background_indicator machinery but also wires
        the finished signal so panels are refreshed when the worker completes.
        """
        # Remove any stale indicator for the same worker (e.g. if re-backgrounded).
        for existing in list(self._background_ops):
            if existing.get("worker") is worker:
                self._remove_bg_indicator(existing)

        # Wire finished signal once per worker to refresh panels and remove indicator.
        if getattr(worker, "_bg_finish_wired", False) is not True:
            try:
                worker._bg_finish_wired = True
            except AttributeError:
                pass

            def _on_finished(success: bool, message: str) -> None:
                # Find our bg entry and remove the indicator.
                for entry in list(self._background_ops):
                    if entry.get("worker") is worker:
                        self._remove_bg_indicator(entry)
                        break
                # Refresh panels.
                for panel in panels_to_refresh:
                    try:
                        if panel and panel.current_model():
                            panel.current_model().refresh()
                    except RuntimeError:
                        pass
                # Show error notification only if still backgrounded (foreground dialog shows its own).
                if (
                    not success
                    and getattr(dialog, "_is_backgrounded", True) is not False
                    and message
                    and message not in (tr("Cancelled."), tr("Operation stopped by user."))
                ):
                    try:
                        from PySide6.QtWidgets import QMessageBox
                        QMessageBox.critical(self, tr("Operation Failed"), message)
                    except RuntimeError:
                        pass
                if getattr(dialog, "_is_backgrounded", False) is True:
                    _safe_delete_later(dialog)

            if hasattr(worker, "finished_pack"):
                worker.finished_pack.connect(_on_finished)
            if hasattr(worker, "finished_extract"):
                worker.finished_extract.connect(_on_finished)

        # Build the mini drive-bar indicator directly (same as _add_background_indicator)
        # but keying bg_entry["worker"] on the actual worker thread so lifecycle tracking
        # and _restore_bg_dialog work correctly.
        from PySide6.QtWidgets import QWidget, QHBoxLayout, QProgressBar
        from PySide6.QtWidgets import QToolButton

        initial_pct = 0
        if hasattr(dialog, "progress_bar") and hasattr(dialog.progress_bar, "value"):
            try:
                val = dialog.progress_bar.value()
                if isinstance(val, int):
                    initial_pct = max(0, min(100, val))
            except Exception as exc:  # Progress starts at 0 instead.
                logger.debug("Failed to read archive progress bar value: %s", exc)

        container = QWidget(self.right_panel)
        container_layout = QHBoxLayout(container)
        container_layout.setContentsMargins(*insets("xxs", "none"))
        container_layout.setSpacing(space("xs"))

        btn = QToolButton(container)
        btn.setText(f"{title}  {initial_pct}%")
        btn.setToolTip(title)
        btn.setAutoRaise(True)
        btn.setFocusPolicy(Qt.FocusPolicy.NoFocus)

        mini_bar = QProgressBar(container)
        mini_bar.setFixedWidth(50)
        mini_bar.setFixedHeight(12)
        mini_bar.setRange(0, 100)
        mini_bar.setValue(initial_pct)
        mini_bar.setTextVisible(False)

        container_layout.addWidget(btn)
        container_layout.addWidget(mini_bar)

        bg_parent = self.right_panel.bg_ops_container
        bg_parent.layout().addWidget(container)

        bg_entry = {
            "worker": worker,
            "dialog": dialog,
            "title": title,
            "container": container,
            "button": btn,
            "progress_bar": mini_bar,
        }
        self._background_ops.append(bg_entry)
        self._sync_background_indicators_visibility()

        # Connect dialog's progress_updated to update the mini bar.
        # Signal: progress_updated(bytes_done: float, bytes_total: float, current_file: str)
        if hasattr(dialog, "progress_updated"):
            dialog.progress_updated.connect(
                lambda bd, bt, name, e=bg_entry: self._update_bg_progress(e, name, float(bd), float(bt))
            )

        # Click button → restore the full dialog.
        btn.clicked.connect(lambda checked, e=bg_entry: self._restore_bg_dialog(e))

    def _resolve_opposite_archive_dest(self) -> str | None:
        """Resolve a writable local destination directory from the opposite or active panel."""
        opp = self._opposite_panel()
        opp_model = opp.current_model() if opp else None
        dest_dir = opp_model.current_path if opp_model else ""
        if not dest_dir or _is_virtual_or_search_path(dest_dir):
            active_model = self.active_panel.current_model() if self.active_panel else None
            active_path = active_model.current_path if active_model else ""
            if active_path and not _is_virtual_or_search_path(active_path):
                return active_path
            QMessageBox.warning(
                self,
                tr("Warning"),
                tr("Cannot copy into search results. Choose a real folder as the target."),
            )
            return None
        return dest_dir

    def _run_archive_here(self, extract_mode: bool, panel: FilePanel | None = None, sources: list[str] | None = None) -> None:
        """Shared implementation for cmd_PackHere and cmd_ExtractHere."""
        target_panel = panel or self.active_panel
        if sources is None:
            sources = self._get_selected_or_current_paths(target_panel)
        if not sources:
            return

        dest_dir = _resolve_archive_parent_dir(sources[0])
        if not dest_dir and target_panel and target_panel.current_model():
            path = target_panel.current_model().current_path
            if path and not _is_virtual_or_search_path(path):
                dest_dir = path

        if not dest_dir or _is_virtual_or_search_path(dest_dir):
            QMessageBox.warning(
                self,
                tr("Warning"),
                tr("Cannot copy into search results. Choose a real folder as the target."),
            )
            return

        panels = []
        if target_panel:
            panels.append(target_panel)
        opp = self._opposite_panel()
        if opp and opp is not target_panel:
            panels.append(opp)
        self._run_archive_dialog(sources, dest_dir, extract_mode=extract_mode, panels_to_refresh=panels)

    def cmd_Pack(self) -> None:
        sources = self._get_selected_or_current_paths()
        if not sources:
            return
        dest_dir = self._resolve_opposite_archive_dest()
        if not dest_dir:
            return
        panels = []
        opp = self._opposite_panel()
        if opp:
            panels.append(opp)
        if self.active_panel:
            panels.append(self.active_panel)
        self._run_archive_dialog(sources, dest_dir, extract_mode=False, panels_to_refresh=panels)

    def cmd_Extract(self) -> None:
        sources = self._get_selected_or_current_paths()
        if not sources:
            return
        dest_dir = self._resolve_opposite_archive_dest()
        if not dest_dir:
            return
        panels = []
        opp = self._opposite_panel()
        if opp:
            panels.append(opp)
        if self.active_panel:
            panels.append(self.active_panel)
        self._run_archive_dialog(sources, dest_dir, extract_mode=True, panels_to_refresh=panels)

    def cmd_PackHere(self, panel: FilePanel | None = None, sources: list[str] | None = None) -> None:
        """Pack files defaulting to the directory of the selected files (for right-click context menu)."""
        self._run_archive_here(False, panel=panel, sources=sources)

    def cmd_ExtractHere(self, panel: FilePanel | None = None, sources: list[str] | None = None) -> None:
        """Extract archive defaulting to the directory of the archive (for right-click context menu)."""
        self._run_archive_here(True, panel=panel, sources=sources)
