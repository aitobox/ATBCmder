"""
Multi-Rename Tool Dialog (cm_MultiRename / fmultirename.pas).
Supports renaming files based on flexible name & extension templates, search-replace (regex),
capitalization options, and counters.
"""
from __future__ import annotations

import datetime
import logging
import os
import re
import sys
import weakref
from shiboken6 import isValid as shiboken_is_valid
from PySide6.QtCore import QEvent, Qt, QTimer
from PySide6.QtGui import QColor, QBrush
from PySide6.QtWidgets import (
    QDialog, QDialogButtonBox, QVBoxLayout, QHBoxLayout, QLabel, QLineEdit,
    QPushButton, QTableWidget, QTableWidgetItem,
    QGroupBox, QFormLayout, QComboBox, QSpinBox, QMessageBox,
    QHeaderView
)

from ..core.file_ops import rename_file
from ..core.i18n import on_language_changed, safe_ntr, safe_tr, tr, ntr
from ..core.theme_manager import ThemeManager
from atbcmder.core.theme_metrics import insets, space
from .dialog_chrome import DialogHeaderBar, FilterPillCheckBox, make_hairline_divider
from .in_window_feedback import notify_in_window
from .theme_binding import bind_style, bind_theme

logger = logging.getLogger(__name__)


class MultiRenameDialog(QDialog):
    """
    Multi-Rename dialog tool mapping to original fmultirename.pas
    """
    def __init__(self, filepaths: list[str], parent=None) -> None:
        super().__init__(parent)
        self.setWindowTitle(tr("Multi-Rename Tool"))
        self.resize(860, 560)
        self.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose, True)
        self.filepaths = list(filepaths)
        self._is_dir_cache: dict[str, bool] = {}
        self._mtime_cache: dict[str, datetime.datetime] = {}
        self._preview_timer = QTimer(self)
        self._preview_timer.setSingleShot(True)
        self._preview_timer.setInterval(60)
        self._preview_timer.timeout.connect(self._preview_rename)
        
        layout = QVBoxLayout(self)
        layout.setContentsMargins(*insets("window"))
        layout.setSpacing(space("md"))

        self._header_bar = DialogHeaderBar(
            symbol_name="edit_path",
            title=tr("Multi-Rename Tool"),
            subtitle=self._header_subtitle_text(),
            parent=self,
        )
        layout.addWidget(self._header_bar)

        # Preview grid of files being renamed (placed below the settings cards)
        self.table = QTableWidget(self)
        self.table.setColumnCount(3)
        self.table.setHorizontalHeaderLabels([tr("Old Name"), tr("New Name"), tr("Directory")])
        self.table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        self.table.setAlternatingRowColors(True)
        self.table.setShowGrid(False)
        self.table.verticalHeader().setVisible(False)

        # Settings Container: 2-column layout
        settings_layout = QHBoxLayout()
        settings_layout.setSpacing(space("lg"))

        # Left Column: Templates + Counter
        left_col = QVBoxLayout()
        left_col.setSpacing(space("md"))

        # Group 1: Rename Masks & Templates
        self.template_group = QGroupBox(tr("Rename Templates"), self)
        template_form = QFormLayout(self.template_group)
        
        self.name_mask = QLineEdit("[N]", self.template_group)
        self.name_mask.setToolTip(tr("[N]=Name, [N1-5]=Chars 1-5, [E]=Ext, [C]=Counter, [Y][M][D]=Date, [h][m][s]=Time"))
        self.name_mask.textChanged.connect(self._schedule_preview)
        self.label_name_mask = QLabel(tr("File Name Template:"), self.template_group)
        template_form.addRow(self.label_name_mask, self.name_mask)

        self.ext_mask = QLineEdit("[E]", self.template_group)
        self.ext_mask.setToolTip(tr("[E]=Extension, [C]=Counter"))
        self.ext_mask.textChanged.connect(self._schedule_preview)
        self.label_ext_mask = QLabel(tr("Extension Template:"), self.template_group)
        template_form.addRow(self.label_ext_mask, self.ext_mask)
        left_col.addWidget(self.template_group)
        
        # Group 2: Counter Settings
        self.counter_group = QGroupBox(tr("Counter Settings"), self)
        counter_layout = QHBoxLayout(self.counter_group)

        self.counter_start = QSpinBox(self.counter_group)
        self.counter_start.setRange(1, 999999)
        self.counter_start.setValue(1)
        self.counter_start.valueChanged.connect(self._preview_rename)

        self.counter_step = QSpinBox(self.counter_group)
        self.counter_step.setRange(1, 100)
        self.counter_step.setValue(1)
        self.counter_step.valueChanged.connect(self._preview_rename)

        self.counter_digits = QSpinBox(self.counter_group)
        self.counter_digits.setRange(1, 10)
        self.counter_digits.setValue(2)
        self.counter_digits.valueChanged.connect(self._preview_rename)

        self.label_start = QLabel(tr("Start At:"))
        self.label_step = QLabel(tr("Step:"))
        self.label_digits = QLabel(tr("Digits:"))
        counter_layout.addWidget(self.label_start)
        counter_layout.addWidget(self.counter_start)
        counter_layout.addWidget(self.label_step)
        counter_layout.addWidget(self.counter_step)
        counter_layout.addWidget(self.label_digits)
        counter_layout.addWidget(self.counter_digits)
        left_col.addWidget(self.counter_group)
        settings_layout.addLayout(left_col, stretch=1)
        
        # Right Column: Find/Replace + Case Conversion
        right_col = QVBoxLayout()
        right_col.setSpacing(space("md"))

        # Group 3: Find & Replace
        self.fr_group = QGroupBox(re.sub(r"(?<!&)&(?!&)", "&&", tr("Find & Replace")), self)
        fr_form = QFormLayout(self.fr_group)

        self.find_input = QLineEdit(self.fr_group)
        self.find_input.textChanged.connect(self._schedule_preview)
        self.replace_input = QLineEdit(self.fr_group)
        self.replace_input.textChanged.connect(self._schedule_preview)

        self.regex_cb = FilterPillCheckBox(tr("Use Regular Expressions (Regex)"), "accent", self.fr_group)
        self.regex_cb.stateChanged.connect(self._preview_rename)
        self.case_cb = FilterPillCheckBox(tr("Case Sensitive"), "accent", self.fr_group)
        self.case_cb.stateChanged.connect(self._preview_rename)

        # Compatibility aliases for callers/tests referencing edit/chk names
        self.find_edit = self.find_input
        self.replace_edit = self.replace_input
        self.chk_regex = self.regex_cb
        self.chk_case = self.case_cb

        self.label_find = QLabel(tr("Find:"), self.fr_group)
        self.label_replace = QLabel(tr("Replace with:"), self.fr_group)
        fr_form.addRow(self.label_find, self.find_input)
        fr_form.addRow(self.label_replace, self.replace_input)

        checkboxes_layout = QHBoxLayout()
        checkboxes_layout.setSpacing(space("sm"))
        checkboxes_layout.addWidget(self.regex_cb)
        checkboxes_layout.addWidget(self.case_cb)
        checkboxes_layout.addStretch()
        fr_form.addRow("", checkboxes_layout)
        right_col.addWidget(self.fr_group)
        
        # Group 4: Case conversion options
        self.conversion_group = QGroupBox(tr("Case Conversion"), self)
        conversion_layout = QHBoxLayout(self.conversion_group)
        self.case_conversion = QComboBox(self.conversion_group)
        self.case_conversion.addItems([
            tr("No change"),
            tr("lowercase"),
            tr("UPPERCASE"),
            tr("First letter uppercase"),
        ])
        self.case_conversion.currentIndexChanged.connect(self._preview_rename)
        self.label_convert_case = QLabel(tr("Convert Case:"))
        conversion_layout.addWidget(self.label_convert_case)
        conversion_layout.addWidget(self.case_conversion)
        right_col.addWidget(self.conversion_group)
        settings_layout.addLayout(right_col, stretch=1)

        layout.addLayout(settings_layout, stretch=0)
        layout.addWidget(self.table, stretch=1)
        layout.addWidget(make_hairline_divider(self))

        # Action Buttons: platform order via roles (macOS: Cancel left of the primary button)
        self.close_btn = QPushButton(tr("Cancel"), self)
        self.close_btn.setAutoDefault(False)
        self.close_btn.clicked.connect(self.reject)
        self.start_btn = QPushButton(tr("Start Rename"), self)
        self.start_btn.setDefault(True)
        self.start_btn.clicked.connect(self._start_rename)
        
        self.button_box = QDialogButtonBox(self)
        self.button_box.setContentsMargins(*insets("none", "xs", "none", "none"))
        self.button_box.addButton(self.close_btn, QDialogButtonBox.ButtonRole.RejectRole)
        self.button_box.addButton(self.start_btn, QDialogButtonBox.ButtonRole.AcceptRole)

        from .rich_tooltip import attach_rich_tooltip
        attach_rich_tooltip(self.start_btn, "dlg_mrename_start")

        # Footer bar: item count summary (left) + action buttons (right)
        footer_layout = QHBoxLayout()
        footer_layout.setSpacing(space("md"))
        self.summary_label = QLabel(safe_tr("%d items", len(self.filepaths)), self)
        bind_style(self.summary_label, "color: {secondary};")
        footer_layout.addWidget(self.summary_label)
        footer_layout.addStretch()
        footer_layout.addWidget(self.button_box)
        layout.addLayout(footer_layout)

        # Initialize table and load list; the preview re-runs on theme changes so
        # collision highlight colours follow the active light/dark tokens.
        self._load_table()
        bind_theme(self.table, self._preview_rename)
        dlg_ref = weakref.ref(self)
        active = [True]

        def _on_lang(_lang: str) -> None:
            dlg = dlg_ref()
            if dlg is not None and shiboken_is_valid(dlg):
                dlg.retranslate_ui()

        unsub = on_language_changed(_on_lang)

        def _disconnect_i18n(*_args: object) -> None:
            if active[0]:
                active[0] = False
                unsub()

        self._unsubscribe_i18n = _disconnect_i18n
        self.destroyed.connect(_disconnect_i18n)

    def _cleanup_i18n(self, *_args: object) -> None:
        unsub = getattr(self, "_unsubscribe_i18n", None)
        if unsub is not None:
            self._unsubscribe_i18n = None
            unsub()

    def closeEvent(self, event) -> None:
        self._cleanup_i18n()
        super().closeEvent(event)

    def changeEvent(self, event: QEvent) -> None:
        if event.type() == QEvent.Type.LanguageChange:
            self.retranslate_ui()
        super().changeEvent(event)

    def _header_subtitle_text(self) -> str:
        count = len(self.filepaths)
        dirs = {os.path.dirname(p) for p in self.filepaths}
        if len(dirs) == 1:
            only_dir = next(iter(dirs))
            if only_dir:
                return safe_ntr("%d item in %s", "%d items in %s", count, count, only_dir)
        return safe_tr("%d items", count)

    def _schedule_preview(self) -> None:
        """Debounce rapid typing on large selections; refresh immediately for <=50 files."""
        if len(self.filepaths) > 50:
            self._preview_timer.start()
        else:
            self._preview_rename()

    def _load_table(self) -> None:
        self._is_dir_cache.clear()
        self._mtime_cache.clear()
        self.table.setRowCount(len(self.filepaths))
        for i, filepath in enumerate(self.filepaths):
            self._is_dir_cache[filepath] = os.path.isdir(filepath)
            try:
                st = os.stat(filepath)
                self._mtime_cache[filepath] = datetime.datetime.fromtimestamp(st.st_mtime)
            except OSError:
                self._mtime_cache[filepath] = datetime.datetime.now()
            filename = os.path.basename(filepath)
            dirpath = os.path.dirname(filepath)
            
            item_old = QTableWidgetItem(filename)
            item_old.setFlags(item_old.flags() & ~Qt.ItemFlag.ItemIsEditable)
            
            item_new = QTableWidgetItem(filename)
            item_new.setFlags(item_new.flags() & ~Qt.ItemFlag.ItemIsEditable)
            
            item_dir = QTableWidgetItem(dirpath)
            item_dir.setFlags(item_dir.flags() & ~Qt.ItemFlag.ItemIsEditable)
            
            self.table.setItem(i, 0, item_old)
            self.table.setItem(i, 1, item_new)
            self.table.setItem(i, 2, item_dir)

    @staticmethod
    def _is_invalid_filename(name: str) -> bool:
        """Return True if *name* is empty, dot/dotdot, or contains path separators/NUL."""
        if not name or not name.strip():
            return True
        if name in (".", ".."):
            return True
        if "/" in name or "\\" in name or "\x00" in name:
            return True
        return False

    def update_preview(self) -> None:
        """Public alias for refreshing the rename preview table."""
        self._preview_rename()

    def _preview_rename(self) -> None:
        if self._preview_timer.isActive():
            self._preview_timer.stop()
        name_template = self.name_mask.text()
        ext_template = self.ext_mask.text()
        needs_date = any(
            tok in name_template or tok in ext_template
            for tok in ("[Y]", "[M]", "[D]", "[h]", "[m]", "[s]")
        )
        
        counter = self.counter_start.value()
        step = self.counter_step.value()
        digits = self.counter_digits.value()
        
        find_pattern = self.find_input.text()
        replace_text = self.replace_input.text()
        use_regex = self.regex_cb.isChecked()
        case_sensitive = self.case_cb.isChecked()
        case_idx = self.case_conversion.currentIndex()
        
        for i, filepath in enumerate(self.filepaths):
            orig_filename = os.path.basename(filepath)
            is_dir = self._is_dir_cache.get(filepath)
            if is_dir is None:
                is_dir = os.path.isdir(filepath)
                self._is_dir_cache[filepath] = is_dir
            if is_dir:
                orig_name = orig_filename
                orig_ext = ""
            else:
                orig_name, orig_ext = os.path.splitext(orig_filename)
                orig_ext = orig_ext.lstrip(".")
                
            # Process counter token
            counter_str = str(counter).zfill(digits)
            counter += step
            
            # Format Date / Time tags only when referenced by templates
            date_tags: dict[str, str] = {}
            if needs_date:
                mtime = self._mtime_cache.get(filepath)
                if mtime is None:
                    try:
                        st = os.stat(filepath)
                        mtime = datetime.datetime.fromtimestamp(st.st_mtime)
                    except OSError:
                        mtime = datetime.datetime.now()
                    self._mtime_cache[filepath] = mtime
                date_tags = {
                    "[Y]": mtime.strftime("%Y"),
                    "[M]": mtime.strftime("%m"),
                    "[D]": mtime.strftime("%d"),
                    "[h]": mtime.strftime("%H"),
                    "[m]": mtime.strftime("%M"),
                    "[s]": mtime.strftime("%S"),
                }
            
            # Expand range tags e.g. [N1-5], [N2-], [E1-2] in a single pass, so text
            # inserted from the original name is never re-parsed as a tag.
            tag_sources = {"N": orig_name, "E": orig_ext}

            def parse_slice(template: str, sources: dict[str, str]) -> str:
                prefixes = "".join(sources)
                pattern = rf"\[([{prefixes}])(\d+)?(?:-(\d+)?)?\]"

                def repl(match):
                    prefix, start_str, end_str = match.groups()
                    text = sources[prefix]
                    start = int(start_str) - 1 if start_str else 0
                    end = int(end_str) if end_str else len(text)
                    return text[start:end]

                return re.sub(pattern, repl, template)

            # Build filename template
            new_name = name_template
            # Name/extension tags and range slices
            new_name = parse_slice(new_name, tag_sources)
            # Counter and date tags
            new_name = new_name.replace("[C]", counter_str)
            for tag, val in date_tags.items():
                new_name = new_name.replace(tag, val)
                
            # Build extension template
            new_ext = ext_template
            new_ext = parse_slice(new_ext, tag_sources)
            new_ext = new_ext.replace("[C]", counter_str)
            for tag, val in date_tags.items():
                new_ext = new_ext.replace(tag, val)
                
            # Assemble full name
            if new_ext:
                new_filename = f"{new_name}.{new_ext}"
            else:
                new_filename = new_name
                
            # Find and Replace conversion
            if find_pattern:
                if use_regex:
                    try:
                        flags = 0 if case_sensitive else re.IGNORECASE
                        new_filename = re.sub(find_pattern, replace_text, new_filename, flags=flags)
                    except re.error:
                        pass
                else:
                    if case_sensitive:
                        new_filename = new_filename.replace(find_pattern, replace_text)
                    else:
                        # Case insensitive replacement (lambda keeps replace_text literal)
                        pattern = re.compile(re.escape(find_pattern), re.IGNORECASE)
                        new_filename = pattern.sub(lambda _m: replace_text, new_filename)
                        
            # Case conversion: index 0=no change, 1=lowercase, 2=UPPERCASE, 3=capitalize
            if case_idx == 1:
                new_filename = new_filename.lower()
            elif case_idx == 2:
                new_filename = new_filename.upper()
            elif case_idx == 3:
                new_filename = new_filename.capitalize()
                
            self.table.item(i, 1).setText(new_filename)

        # Check for duplicate target filenames and external disk collisions
        case_insensitive_fs = sys.platform in ("darwin", "win32") or os.path.normcase("A") != "A"

        def _norm_key(d: str, n: str) -> tuple[str, str]:
            return (d, n.casefold() if case_insensitive_fs else n)

        seen_targets: dict[tuple[str, str], list[int]] = {}
        batch_sources: set[tuple[str, str]] = set()
        row_old_names: dict[int, str] = {}
        row_new_names: dict[int, str] = {}
        for i in range(self.table.rowCount()):
            old_item = self.table.item(i, 0)
            name_item = self.table.item(i, 1)
            dir_item = self.table.item(i, 2)
            old_name = old_item.text() if old_item else ""
            new_name = name_item.text() if name_item else ""
            dirpath = dir_item.text() if dir_item else ""
            row_old_names[i] = old_name
            row_new_names[i] = new_name
            if dirpath and old_name:
                batch_sources.add(_norm_key(dirpath, old_name))
            seen_targets.setdefault(_norm_key(dirpath, new_name), []).append(i)

        has_collisions = False
        has_invalid = False
        theme = ThemeManager.instance()
        tokens = theme.tokens()
        accent_fg = QColor(tokens.accent)
        secondary_fg = QColor(tokens.secondary)
        collision_fg = QColor(tokens.danger)
        collision_bg = QColor(collision_fg)
        collision_bg.setAlpha(56 if theme.is_dark() else 32)

        for (dirpath, _norm_new), rows in seen_targets.items():
            first_new = row_new_names.get(rows[0], "") if rows else ""
            dup_in_batch = (len(rows) > 1) or (not first_new.strip())
            for r in rows:
                old_name = row_old_names.get(r, "")
                new_name = row_new_names.get(r, "")
                is_invalid = self._is_invalid_filename(new_name)
                disk_coll = False
                if not is_invalid and not dup_in_batch and dirpath and new_name != old_name:
                    new_path = os.path.join(dirpath, new_name)
                    old_path = os.path.join(dirpath, old_name)
                    if _norm_key(dirpath, new_name) not in batch_sources and os.path.lexists(new_path):
                        try:
                            disk_coll = not os.path.samestat(os.lstat(old_path), os.lstat(new_path))
                        except OSError:
                            disk_coll = True
                is_coll = is_invalid or dup_in_batch or disk_coll
                if is_invalid:
                    has_invalid = True
                if is_coll:
                    has_collisions = True
                item_new = self.table.item(r, 1)
                if item_new:
                    if is_coll:
                        item_new.setBackground(collision_bg)
                        item_new.setForeground(collision_fg)
                        item_new.setToolTip(
                            tr("Enter a valid file name without path separators.")
                            if is_invalid
                            else tr("Name collisions detected. Please resolve duplicates before renaming.")
                        )
                    elif new_name != old_name:
                        item_new.setBackground(QBrush(Qt.BrushStyle.NoBrush))
                        item_new.setForeground(accent_fg)
                        item_new.setToolTip("")
                    else:
                        item_new.setBackground(QBrush(Qt.BrushStyle.NoBrush))
                        item_new.setForeground(QBrush(Qt.BrushStyle.NoBrush))
                        item_new.setToolTip("")
                item_dir = self.table.item(r, 2)
                if item_dir:
                    item_dir.setForeground(secondary_fg)

        self.start_btn.setEnabled(not has_collisions)
        if has_invalid:
            self.start_btn.setToolTip(tr("Enter a valid file name without path separators."))
        elif has_collisions:
            self.start_btn.setToolTip(tr("Name collisions detected. Please resolve duplicates before renaming."))
        else:
            self.start_btn.setToolTip("")

    def _commit_row_rename(self, row_idx: int, new_path: str, new_name: str) -> None:
        """Sync table cell and backing filepaths after a rename lands on disk."""
        old_item = self.table.item(row_idx, 0)
        if old_item is not None:
            old_item.setText(new_name)
        if 0 <= row_idx < len(self.filepaths):
            old_path = self.filepaths[row_idx]
            self.filepaths[row_idx] = new_path
            if old_path in self._is_dir_cache:
                self._is_dir_cache[new_path] = self._is_dir_cache.pop(old_path)
            if old_path in self._mtime_cache:
                self._mtime_cache[new_path] = self._mtime_cache.pop(old_path)

    def _start_rename(self) -> None:
        if self._preview_timer.isActive():
            self._preview_timer.stop()
            self._preview_rename()
        errors = []
        renamed_count = 0

        ops: list[tuple[int, str, str, str, str, str]] = []
        batch_old_paths: set[str] = set()
        batch_old_paths_ci: set[str] = set()
        for i in range(self.table.rowCount()):
            old_name = self.table.item(i, 0).text()
            new_name = self.table.item(i, 1).text()
            dirpath = self.table.item(i, 2).text()
            if old_name == new_name:
                continue
            if self._is_invalid_filename(new_name):
                errors.append(
                    f"{old_name} -> {new_name}: {tr('Enter a valid file name without path separators.')}"
                )
                continue
            old_path = os.path.join(dirpath, old_name)
            new_path = os.path.join(dirpath, new_name)
            ops.append((i, old_name, new_name, dirpath, old_path, new_path))
            batch_old_paths.add(old_path)
            batch_old_paths_ci.add(old_path.casefold())

        needs_two_phase = any(
            new_path in batch_old_paths or new_path.casefold() in batch_old_paths_ci
            for _, _, _, _, _, new_path in ops
        )
        if needs_two_phase:
            staged: list[tuple[int, str, str, str, str, str]] = []
            phase1_failed = False
            for idx, (row_idx, old_name, new_name, dirpath, old_path, new_path) in enumerate(ops):
                tmp_path = os.path.join(dirpath, f".atb_mr_{os.getpid()}_{idx}.tmp")
                res = rename_file(old_path, tmp_path)
                if not res.success:
                    errors.append(f"{old_name} -> {new_name}: {res.message}")
                    phase1_failed = True
                    break
                staged.append((row_idx, old_name, new_name, old_path, tmp_path, new_path))

            if phase1_failed:
                # Roll back already-staged items in reverse order so no .tmp files remain
                for r_idx, _old_name, _new_name, old_path, tmp_path, _new_path in reversed(staged):
                    rb_res = rename_file(tmp_path, old_path)
                    if not rb_res.success:
                        errors.append(f"{os.path.basename(tmp_path)} -> {_old_name}: {rb_res.message}")
                        if os.path.lexists(tmp_path) and not os.path.lexists(old_path):
                            self._commit_row_rename(r_idx, tmp_path, os.path.basename(tmp_path))
            else:
                committed: list[tuple[int, str, str, str, str, str]] = []
                for item in staged:
                    row_idx, old_name, new_name, old_path, tmp_path, new_path = item
                    res = rename_file(tmp_path, new_path)
                    if not res.success:
                        errors.append(f"{old_name} -> {new_name}: {res.message}")
                        # Roll back committed items to their tmp_path first so no old_path is occupied,
                        # then restore all staged items back to their original old_path.
                        for c_r, _on, c_nn, _op, c_tmp, c_new in reversed(committed):
                            rb_c = rename_file(c_new, c_tmp)
                            if not rb_c.success:
                                errors.append(f"{c_nn} -> {os.path.basename(c_tmp)}: {rb_c.message}")
                                if os.path.lexists(c_new) and not os.path.lexists(c_tmp):
                                    self._commit_row_rename(c_r, c_new, c_nn)
                        for s_r, s_on, _nn, s_old, s_tmp, _np in reversed(staged):
                            if os.path.lexists(s_tmp):
                                rb_s = rename_file(s_tmp, s_old)
                                if not rb_s.success:
                                    errors.append(f"{os.path.basename(s_tmp)} -> {s_on}: {rb_s.message}")
                                    if os.path.lexists(s_tmp) and not os.path.lexists(s_old):
                                        self._commit_row_rename(s_r, s_tmp, os.path.basename(s_tmp))
                        committed.clear()
                        break
                    committed.append(item)

                for row_idx, _old_name, new_name, _old_path, _tmp_path, new_path in committed:
                    self._commit_row_rename(row_idx, new_path, new_name)
                    renamed_count += 1
        else:
            for row_idx, old_name, new_name, _dirpath, old_path, new_path in ops:
                res = rename_file(old_path, new_path)
                if not res.success:
                    errors.append(f"{old_name} -> {new_name}: {res.message}")
                else:
                    self._commit_row_rename(row_idx, new_path, new_name)
                    renamed_count += 1
                
        if errors:
            err_msg = "\n".join(errors[:10])
            if len(errors) > 10:
                more_cnt = len(errors) - 10
                try:
                    err_msg += "\n" + (safe_tr("... and %d more errors.", more_cnt))
                except (TypeError, ValueError):
                    err_msg += f"\n... and {more_cnt} more errors."
            QMessageBox.warning(self, tr("Rename Errors"), err_msg)
        else:
            try:
                success_msg = str(ntr("Successfully renamed %d file.", "Successfully renamed %d files.", renamed_count) % renamed_count)
            except (TypeError, ValueError):
                success_msg = f"Successfully renamed {renamed_count} files."
            notify_in_window(self.parentWidget() or self, success_msg)
            self.accept()

    def retranslate_ui(self) -> None:
        self.setWindowTitle(tr("Multi-Rename Tool"))
        self._header_bar.set_title(tr("Multi-Rename Tool"))
        self._header_bar.set_subtitle(self._header_subtitle_text())
        self.summary_label.setText(safe_tr("%d items", len(self.filepaths)))
        self.table.setHorizontalHeaderLabels(
            [tr("Old Name"), tr("New Name"), tr("Directory")]
        )
        self.template_group.setTitle(tr("Rename Templates"))
        self.label_name_mask.setText(tr("File Name Template:"))
        self.label_ext_mask.setText(tr("Extension Template:"))
        self.name_mask.setToolTip(tr("[N]=Name, [N1-5]=Chars 1-5, [E]=Ext, [C]=Counter, [Y][M][D]=Date, [h][m][s]=Time"))
        self.ext_mask.setToolTip(tr("[E]=Extension, [C]=Counter"))
        self.counter_group.setTitle(tr("Counter Settings"))
        self.label_start.setText(tr("Start At:"))
        self.label_step.setText(tr("Step:"))
        self.label_digits.setText(tr("Digits:"))
        self.fr_group.setTitle(re.sub(r"(?<!&)&(?!&)", "&&", tr("Find & Replace")))
        self.label_find.setText(tr("Find:"))
        self.label_replace.setText(tr("Replace with:"))
        self.regex_cb.setText(tr("Use Regular Expressions (Regex)"))
        self.case_cb.setText(tr("Case Sensitive"))
        self.conversion_group.setTitle(tr("Case Conversion"))
        self.label_convert_case.setText(tr("Convert Case:"))
        for i, label in enumerate((
            tr("No change"),
            tr("lowercase"),
            tr("UPPERCASE"),
            tr("First letter uppercase"),
        )):
            if i < self.case_conversion.count():
                self.case_conversion.setItemText(i, label)
        self.start_btn.setText(tr("Start Rename"))
        self.close_btn.setText(tr("Cancel"))
