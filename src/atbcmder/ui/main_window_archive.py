"""
Archive pack/extract commands.

Split out of ``main_window.py`` (issue #130).
"""
from __future__ import annotations

import os

from PySide6.QtCore import Qt

from ..core.i18n import tr
from .file_panel import FilePanel
from .main_window_support import _safe_delete_later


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
            except Exception:
                pass

        container = QWidget(self.right_panel)
        container_layout = QHBoxLayout(container)
        container_layout.setContentsMargins(2, 0, 2, 0)
        container_layout.setSpacing(4)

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

    def cmd_Pack(self) -> None:
        sources = self._get_selected_or_current_paths()
        if not sources:
            return
        dest_dir = self._opposite_panel().current_model().current_path
        panels = [self._opposite_panel()]
        if self.active_panel:
            panels.append(self.active_panel)
        self._run_archive_dialog(sources, dest_dir, extract_mode=False, panels_to_refresh=panels)

    def cmd_Extract(self) -> None:
        sources = self._get_selected_or_current_paths()
        if not sources:
            return
        dest_dir = self._opposite_panel().current_model().current_path
        panels = [self._opposite_panel()]
        if self.active_panel:
            panels.append(self.active_panel)
        self._run_archive_dialog(sources, dest_dir, extract_mode=True, panels_to_refresh=panels)

    def cmd_PackHere(self, panel: FilePanel | None = None, sources: list[str] | None = None) -> None:
        """Pack files defaulting to the directory of the selected files (for right-click context menu)."""
        target_panel = panel or self.active_panel
        if sources is None:
            sources = self._get_selected_or_current_paths(target_panel)
        if not sources:
            return

        dest_dir = os.path.dirname(os.path.normpath(sources[0]))
        if not dest_dir and target_panel and target_panel.current_model():
            path = target_panel.current_model().current_path
            if not path.startswith("search://"):
                dest_dir = path

        panels = []
        if target_panel:
            panels.append(target_panel)
        opp = self._opposite_panel()
        if opp:
            panels.append(opp)
        self._run_archive_dialog(sources, dest_dir, extract_mode=False, panels_to_refresh=panels)

    def cmd_ExtractHere(self, panel: FilePanel | None = None, sources: list[str] | None = None) -> None:
        """Extract archive defaulting to the directory of the archive (for right-click context menu)."""
        target_panel = panel or self.active_panel
        if sources is None:
            sources = self._get_selected_or_current_paths(target_panel)
        if not sources:
            return

        dest_dir = os.path.dirname(os.path.normpath(sources[0]))
        if not dest_dir and target_panel and target_panel.current_model():
            path = target_panel.current_model().current_path
            if not path.startswith("search://"):
                dest_dir = path

        panels = []
        if target_panel:
            panels.append(target_panel)
        opp = self._opposite_panel()
        if opp:
            panels.append(opp)
        self._run_archive_dialog(sources, dest_dir, extract_mode=True, panels_to_refresh=panels)
