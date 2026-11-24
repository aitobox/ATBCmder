"""
Semantic filter, completion and AI search integration.

Split out of ``main_window.py`` (issue #130).
"""
from __future__ import annotations

import os
from typing import TYPE_CHECKING

from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import QMessageBox, QDialog
import shiboken6

from ..core import i18n
from ..core.i18n import tr, safe_tr
from ..core.fs_model import FileEntry, COL_IDX, FileSystemModel, _path_match_key
from ..core.semantic_filter import RuleBasedSemanticParser, SemanticSearchResult
from .file_panel import FilePanel
from .semantic_help_dialog import SemanticHelpDialog
from .main_window_support import _safe_delete_later, _sort_model_once

if TYPE_CHECKING:
    # Annotations only: tests patch ``main_window.SemanticSearchWorker``, so it is
    # instantiated in ``main_window`` and must not be bound here at runtime.
    from ..core.semantic_filter import SemanticSearchWorker


class SemanticFilterMixin:
    """Semantic filter, completion and AI search integration. Mixed into ``MainWindow``."""

    def _show_panel_message(self, message: str, timeout_ms: int = 3000) -> None:
        """Display *message* in the active panel's status label (right-aligned).

        This is the single routing point for all status notifications that
        previously went to the now-permanently-hidden global QStatusBar.
        Falls back silently if no panel is active.
        """
        panel = getattr(self, "active_panel", None)
        if panel is not None:
            panel.show_status_message(message, timeout_ms)

    def _show_semantic_status(self, message: str, timeout: int = 0) -> None:
        self._show_panel_message(message, timeout if timeout > 0 else 3000)

    def _show_ai_provider_setup_prompt(self) -> None:
        prompt = self._provider_setup_prompt
        if prompt is not None and prompt.isVisible():
            prompt.raise_()
            prompt.activateWindow()
            return
        title = tr("Configure AI Provider")
        text = tr("Configure an AI provider before using Semantic Filter.")
        details = tr("Set an API key, model, and API base URL in Preferences.")
        configure_label = tr("Open Preferences")
        cancel_label = tr("Cancel")
        prompt = QMessageBox(self)
        prompt.setWindowTitle(title)
        prompt.setIcon(QMessageBox.Icon.Information)
        prompt.setText(text)
        prompt.setInformativeText(details)
        configure_button = prompt.addButton(
            configure_label,
            QMessageBox.ButtonRole.ActionRole,
        )
        prompt.addButton(cancel_label, QMessageBox.ButtonRole.RejectRole)
        configure_button.clicked.connect(self._open_semantic_provider_preferences)
        prompt.finished.connect(lambda _result: setattr(self, "_provider_setup_prompt", None))
        self._provider_setup_prompt = prompt
        prompt.open()

    def _open_semantic_provider_preferences(self) -> None:
        from .options.options_dialog import OptionsDialog
        dlg = OptionsDialog(self)
        dlg._switch_to_page("Semantic Filter")
        if dlg.exec() == QDialog.DialogCode.Accepted:
            self.left_panel.current_model().refresh()
            self.right_panel.current_model().refresh()

    def _on_semantic_escape(self) -> None:
        if self._semantic_completion.close_popup():
            return
        if self._semantic_input_active:
            self.exit_semantic_filter()
        else:
            self.cmd_edit.clear()
            self._cmd_history.reset_cursor()
            self._return_focus_to_panel()

    def _return_focus_to_panel(self) -> None:
        """Return keyboard focus to the active file panel after a shell command."""
        if self.active_panel:
            self.active_panel.setFocus()

    def _do_shell_tab_completion(self) -> None:
        """Perform basic filename/path completion in shell mode (Tab key).

        Scans the current panel's model entries for names starting with the
        current word under the cursor and cycles through matches.
        """
        text = self.cmd_edit.text()
        cursor_pos = self.cmd_edit.cursorPosition()

        # Find the start of the current word (split on common shell delimiters)
        word_start = cursor_pos
        for i in range(cursor_pos - 1, -1, -1):
            if text[i] in (" ", "\t", "\"", "'", ";", "&", "|", "(", ")"):
                break
            word_start = i

        current_word = text[word_start:cursor_pos]
        if not current_word:
            return

        model = self.active_panel.current_model() if self.active_panel else None
        if model is None:
            return

        # Gather matching entries from model.entries when populated to avoid
        # synchronous os.listdir() calls on the GUI thread; fall back to disk
        # only when the model has no cached entries yet.
        model_entries = getattr(model, "entries", None) or []
        panel_dir = getattr(model, "current_path", "") or ""
        dir_names: set[str] = set()
        if model_entries:
            names: list[str] = []
            for entry in model_entries:
                name = getattr(entry, "name", "")
                if not name or name == "..":
                    continue
                names.append(name)
                if getattr(entry, "is_dir", False):
                    dir_names.add(name)
            entries = sorted(names)
        else:
            if not panel_dir or panel_dir.startswith(("vfs://", "search://")) or not os.path.isdir(panel_dir):
                return
            try:
                entries = sorted(os.listdir(panel_dir))
            except OSError:
                return
            for name in entries:
                if os.path.isdir(os.path.join(panel_dir, name)):
                    dir_names.add(name)

        matches = [e for e in entries if e.lower().startswith(current_word.lower())]
        if not matches:
            return

        # If only one match, complete immediately
        if len(matches) == 1:
            completed = matches[0]
            # Append "/" for directories
            if completed in dir_names:
                completed += "/"
            new_text = text[:word_start] + completed + text[cursor_pos:]
            self.cmd_edit.setText(new_text)
            self.cmd_edit.setCursorPosition(word_start + len(completed))
            return

        # Multiple matches — find the longest case-insensitive common prefix
        # while preserving characters from ``common`` (the original casing).
        common = matches[0]
        for m in matches[1:]:
            prefix_len = 0
            for ca, cb in zip(common, m, strict=False):
                if ca.lower() == cb.lower():
                    prefix_len += 1
                else:
                    break
            common = common[:prefix_len]
        if len(common) > len(current_word):
            new_text = text[:word_start] + common + text[cursor_pos:]
            self.cmd_edit.setText(new_text)
            self.cmd_edit.setCursorPosition(word_start + len(common))
        # Show matches in status bar (belt-and-suspenders UX)
        self._show_panel_message("  ".join(matches[:12]), 4000)

    def _update_semantic_completions(self, text: str) -> None:
        self._semantic_candidate = None
        if not self._semantic_input_active or not self._cfg.get(
            "semantic_filter", "templates_enabled", default=True
        ):
            self._semantic_completion.hide()
            return
        limit = int(self._cfg.get("semantic_filter", "completion_limit", default=8))
        candidates = self._semantic_templates.complete(
            text,
            i18n.current_language(),
            limit=max(1, min(limit, 20)),
        )
        self._semantic_completion.set_candidates(candidates)

    def _move_semantic_completion(self, offset: int) -> None:
        if self._semantic_input_active and self._semantic_completion.candidates:
            self._semantic_completion.move_selection(offset)
        else:
            if offset < 0:
                self.cmd_CmdLinePrev()
            else:
                self.cmd_CmdLineNext()

    def _accept_semantic_completion(self) -> None:
        if not self._semantic_input_active or not self._semantic_completion.candidates:
            return
        candidate = self._semantic_completion.accept_current()
        if candidate is not None:
            self._semantic_candidate = candidate

    def _stop_panel_loading(self, panel: FilePanel | None) -> None:
        """Stop the panel's loading timer and hide its loading indicator safely."""
        if panel is None:
            return
        try:
            if not shiboken6.isValid(panel):
                return
            timer = getattr(panel, "_loading_timer", None)
            if timer is not None:
                timer.stop()
            bar = getattr(panel, "loading_bar", None)
            if bar is not None:
                bar.hide()
        except RuntimeError:
            pass

    def exit_semantic_filter(self) -> None:
        worker = self._semantic_worker
        worker_panel = self._semantic_worker_panel
        if worker and worker.isRunning():
            worker.requestInterruption()
        self._stop_panel_loading(worker_panel)
        self._pending_recursive_semantic = None
        self._semantic_worker = None
        self._semantic_worker_panel = None
        self._semantic_worker_model = None
        self._semantic_input_active = False
        self._semantic_completion.hide()
        self._semantic_candidate = None
        self.cmd_edit.clear()
        self.cmd_edit.setPlaceholderText(tr("Enter shell command here..."))

        panel = self.active_panel
        model = panel.current_model() if panel else None
        if model and model.exit_semantic_results():
            panel.path_edit.setText(model.current_path)
            panel.path_edit.setToolTip("")
            view = panel.current_view()
            path_column = COL_IDX.get("path")
            if view and path_column is not None and hasattr(view, "setColumnHidden"):
                hidden = self._semantic_path_column_hidden.pop(panel, True)
                view.setColumnHidden(path_column, hidden)
            self._show_semantic_status(tr("Semantic Filter closed"), 2000)
        if panel is not worker_panel and model and not getattr(model, "is_loading", False):
            self._stop_panel_loading(panel)
        self._update_cmd_prompt()
        view = panel.current_view() if panel else None
        if view:
            view.setFocus()

    def _run_pending_recursive_semantic(self) -> None:
        pending = self._pending_recursive_semantic
        if pending is None:
            return
        text, panel, model, scope = pending
        if panel is not self.active_panel or model.current_path != scope:
            self._pending_recursive_semantic = None
            return
        if model.is_loading:
            QTimer.singleShot(50, self._run_pending_recursive_semantic)
            return
        self._pending_recursive_semantic = None
        self._run_semantic_filter(text)

    def _run_local_semantic_action(self, action_id: str, canonical: str) -> bool:
        panel = self.active_panel
        model = panel.current_model() if panel else None
        if not panel or not model:
            return False

        if action_id == "filter.clear":
            restored = model.exit_semantic_results()
            model.set_filter("")
            panel.path_edit.setText(model.current_path)
            message = tr("Filter cleared") if restored else tr("No filter is active")
        elif action_id == "help.show":
            locale = i18n.current_language()
            dialog = SemanticHelpDialog(
                self._semantic_templates.help_entries(locale),
                self,
                filter_enabled=True,
                sortable=True,
            )
            try:
                if dialog.exec() == QDialog.DialogCode.Accepted:
                    command = dialog.selected_command()
                    if command:
                        self._semantic_input_active = True
                        self.cmd_edit.blockSignals(True)
                        self.cmd_edit.setText(command)
                        self.cmd_edit.setCursorPosition(len(command))
                        self.cmd_edit.blockSignals(False)
                        self.cmd_edit.setFocus()
                        QTimer.singleShot(0, self.cmd_edit.setFocus)
            finally:
                _safe_delete_later(dialog)
            return True
        elif action_id == "history.show":
            entries = self._semantic_history.entries(self._semantic_history_limit())
            if not entries:
                self._show_semantic_status(tr("No Semantic Command history"), 3000)
                return True
            dialog = SemanticHelpDialog(
                [(entry.command, entry.executed_at) for entry in entries],
                self,
                title=tr("Semantic Command History"),
                detail_header=tr("Executed"),
                filter_enabled=True,
                sortable=True,
            )
            try:
                if dialog.exec() == QDialog.DialogCode.Accepted:
                    command = dialog.selected_command()
                    if command:
                        self._semantic_input_active = True
                        self._semantic_candidate = None
                        self._semantic_completion.set_candidates([])
                        # Block textChanged-triggered completions while setting text so
                        # the subsequent _execute_cmd runs the command directly instead of
                        # going through the completion-accept loop.
                        self.cmd_edit.blockSignals(True)
                        self.cmd_edit.setText(command)
                        self.cmd_edit.setCursorPosition(len(command))
                        self.cmd_edit.blockSignals(False)
                        self.cmd_edit.setFocus()
                        QTimer.singleShot(0, self._execute_cmd)
            finally:
                _safe_delete_later(dialog)
            return True
        elif action_id == "selection.all_visible":
            model.select_all()
            message = safe_tr("Selected %d visible items", len(model.selected_entries()))
        elif action_id == "selection.clear":
            model.deselect_all()
            message = tr("Selection cleared")
        elif action_id == "selection.invert":
            intent = RuleBasedSemanticParser().parse(canonical)
            if intent.query:
                return False
            model.invert_selection()
            message = tr("Selection inverted")
        elif action_id in ("sort.apply", "sort.reset"):
            if action_id == "sort.reset":
                column = COL_IDX["name"]
                order = Qt.SortOrder.AscendingOrder
            else:
                field_map = {
                    "extension": "ext", "size": "size", "modified": "modified",
                    "created": "modified", "path": "path", "type": "ext",
                }
                field = next((value for value in field_map if value in canonical.casefold()), "name")
                column = COL_IDX[field_map.get(field, "name")]
                order = (
                    Qt.SortOrder.DescendingOrder
                    if "descending" in canonical.casefold()
                    else Qt.SortOrder.AscendingOrder
                )
            _sort_model_once(panel.current_view(), model, column, order)
            message = tr("Sorting applied")
        elif action_id in ("group.apply", "group.clear"):
            if action_id == "group.clear":
                model.exit_semantic_results()
                panel.path_edit.setText(model.current_path)
                message = tr("Grouping cleared")
            else:
                lowered = canonical.casefold()
                group_by = (
                    "ext" if "extension" in lowered
                    else "date" if "date" in lowered
                    else "size" if "size" in lowered
                    else "directory" if "directory" in lowered
                    else "type"
                )
                entries = [entry for entry in model.entries if entry.name != ".."]
                model.set_semantic_results(entries, canonical, group_by)
                panel.path_edit.setText(safe_tr("Semantic: %s", canonical.lstrip("/")))
                message = tr("Grouping applied")
        elif action_id == "stats.calculate":
            lowered = canonical.casefold()
            entries = model.selected_entries() if "selected items" in lowered else [
                entry for entry in model.entries if entry.name != ".."
            ]
            sizes = [entry.size for entry in entries if not entry.is_dir and entry.size >= 0]
            if "average size" in lowered:
                value = sum(sizes) // len(sizes) if sizes else 0
                message = safe_tr("Average size: %d bytes", value)
            elif "minimum and maximum size" in lowered:
                minimum, maximum = (min(sizes), max(sizes)) if sizes else (0, 0)
                message = safe_tr("Size range: %d to %d bytes", minimum, maximum)
            elif "total size" in lowered:
                message = safe_tr("Total size: %d bytes", sum(sizes))
            else:
                message = safe_tr("%d items", len(entries))
        else:
            return False

        self._finish_semantic_input(message)
        return True

    def _finish_semantic_input(self, message: str) -> None:
        self._semantic_input_active = False
        self._semantic_completion.hide()
        self._semantic_candidate = None
        self.cmd_edit.clear()
        self.cmd_edit.setPlaceholderText(tr("Enter shell command here..."))
        self._show_semantic_status(message, 5000)
        self._update_cmd_prompt()
        view = self.active_panel.current_view()
        if view:
            view.setFocus()

    def _on_semantic_search_completed(
        self,
        worker: SemanticSearchWorker,
        panel: FilePanel,
        model: FileSystemModel,
        scope: str,
        result: SemanticSearchResult,
    ) -> None:
        if worker is not self._semantic_worker:
            return
        if model.current_path != scope:
            self._show_semantic_status(
                tr("Semantic Filter cancelled after navigation"), 3000
            )
            return
        paths = tuple(path for path in result.paths if os.path.exists(path))
        if not result.intent.global_scope and not result.intent.recursive_scope:
            scope_key = _path_match_key(scope)
            paths = tuple(
                path for path in paths
                if _path_match_key(os.path.dirname(path)) == scope_key
            )
        root = "/" if result.intent.global_scope else scope
        entries = [FileEntry(filepath=path, root=root) for path in paths]
        is_selection = result.intent.operation in (
            "select", "select_add", "deselect", "selection_invert"
        )
        # For non-recursive selection (current directory), select within existing model entries.
        # For recursive_scope, fall through to set_semantic_results first so the model is
        # populated with all found files before set_paths_selected runs.
        if is_selection and not result.intent.global_scope and not result.intent.recursive_scope:
            if model.is_semantic_results:
                model.exit_semantic_results()
            if result.intent.operation == "selection_invert":
                matched_count = model.invert_paths_selected(
                    paths,
                    target_type=result.intent.target_type,
                )
                action_text = tr("Inverted")
            else:
                selecting = result.intent.operation in ("select", "select_add")
                matched_count = model.set_paths_selected(
                    paths,
                    selected=selecting,
                    replace=result.intent.operation == "select",
                    target_type=result.intent.target_type,
                )
                action_text = tr("Selected") if selecting else tr("Deselected")
            panel.path_edit.setText(model.current_path)
            panel.path_edit.setToolTip(result.query)
            self._finish_semantic_input(
                safe_tr("%s %d matching items", action_text, matched_count)
            )
            return

        if result.intent.operation == "filter_exclude" and not result.intent.global_scope:
            matched_keys = {_path_match_key(path) for path in paths}
            entries = [
                entry for entry in model.entries
                if entry.name != ".." and _path_match_key(entry.path) not in matched_keys
            ]

        model.set_semantic_results(entries, result.intent.original_text, result.intent.group_by)
        if is_selection:
            if result.intent.operation == "selection_invert":
                model.invert_paths_selected(paths, target_type=result.intent.target_type)
            else:
                model.set_paths_selected(
                    paths,
                    selected=result.intent.operation in ("select", "select_add"),
                    replace=result.intent.operation == "select",
                    target_type=result.intent.target_type,
                )
        view = None
        if panel.current_model() is model:
            panel.path_edit.setText(safe_tr("Semantic: %s", result.intent.original_text))
            panel.path_edit.setToolTip(result.query)
            view = panel.current_view()
            path_column = COL_IDX.get("path")
            if view and path_column is not None and hasattr(view, "setColumnHidden"):
                if panel not in self._semantic_path_column_hidden:
                    self._semantic_path_column_hidden[panel] = view.isColumnHidden(path_column)
                view.setColumnHidden(path_column, False)
        parser_name = tr("AI") if result.used_ai else tr("local rules")
        msg = tr("%d results via %s")
        try:
            formatted_msg = msg % (len(entries), parser_name)
        except TypeError:
            formatted_msg = msg % (parser_name, len(entries))
        self._finish_semantic_input(formatted_msg)

    def _on_semantic_search_failed(
        self,
        worker: SemanticSearchWorker,
        message: str,
    ) -> None:
        if worker is not self._semantic_worker:
            return
        self._show_semantic_status(message, 8000)
        self.cmd_edit.setFocus()
        self.cmd_edit.selectAll()

    def _on_semantic_worker_finished(
        self,
        worker: SemanticSearchWorker,
        panel: FilePanel | None = None,
    ) -> None:
        target_panel = panel or (
            self._semantic_worker_panel if worker is self._semantic_worker else None
        )
        if target_panel is not None:
            self._stop_panel_loading(target_panel)
        else:
            # A cancelled/superseded worker may finish after _semantic_worker_panel
            # was cleared or reassigned; clear any idle panel still showing a spinner.
            active_semantic_panel = (
                self._semantic_worker_panel
                if self._semantic_worker is not None and self._semantic_worker.isRunning()
                else None
            )
            for candidate_panel in (
                getattr(self, "left_panel", None),
                getattr(self, "right_panel", None),
            ):
                if candidate_panel is None or candidate_panel is active_semantic_panel:
                    continue
                model = candidate_panel.current_model() if hasattr(candidate_panel, "current_model") else None
                if not getattr(model, "is_loading", False):
                    self._stop_panel_loading(candidate_panel)
        self._semantic_workers.discard(worker)
        if worker is self._semantic_worker:
            self._semantic_worker = None
            self._semantic_worker_panel = None
            self._semantic_worker_model = None
        _safe_delete_later(worker)

    def _record_semantic_command(self, command: str) -> None:
        if command.casefold() in {"/help", "/history"}:
            return
        self._semantic_history.record(command, self._semantic_history_limit())

    def _semantic_history_limit(self) -> int:
        return max(
            1, int(self._cfg.get("semantic_filter", "history_limit", default=1000))
        )
