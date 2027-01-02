"""OfficeEditorDialog — the basic F4 editor for Office files, drawn by the ATBOffice engine."""
from __future__ import annotations

import logging
import os
from collections.abc import Callable
from typing import cast

from PySide6.QtCore import QEvent, QSize, Qt, Signal
from PySide6.QtGui import QAction, QActionGroup, QCloseEvent, QFont, QKeySequence, QShowEvent
from PySide6.QtWidgets import (
    QComboBox,
    QFileDialog,
    QFontComboBox,
    QHBoxLayout,
    QLabel,
    QMainWindow,
    QMenu,
    QMessageBox,
    QPushButton,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from ..core import office_bridge
from ..core.i18n import on_language_changed, safe_tr, tr
from ..core.office_bridge import OfficeEmbedProtocol
from ..core.theme_metrics import insets, space
from ..core.vfs_temp import vfs_temp_root
from .theme_binding import bind_style, bind_theme
from .universal_viewer.office_support import (
    DocumentPlaceholder,
    HostContextMenu,
    PasswordPrompt,
    copy_from,
    focused_text_field,
    localized_place,
)
from .universal_viewer.office_upsell_bar import OfficeUpsellBar
from .utils import get_app_icon_by_name
from .window_geometry import clamp_window_to_screen, restore_window_geometry, save_window_geometry

_log = logging.getLogger(__name__)

_GEOMETRY_SECTION = "office_editor"
_FONT_SIZES = (8, 9, 10, 11, 12, 14, 16, 18, 20, 24, 28, 32, 36, 48, 72)
#: Extensions offered by Save As, the usual one first.
_SAVE_AS = {"writer": (".docx", ".rtf"), "spreadsheet": (".xlsx",), "presentation": (".pptx",)}
#: Formats that cannot carry the password of a protected document.
_UNPROTECTED_EXTENSIONS = frozenset({".rtf"})


class OfficeEditorDialog(QMainWindow):
    """Non-modal window to edit one document, workbook or presentation."""

    file_saved = Signal(str)
    closed = Signal()

    def __init__(self, filepath: str, parent: QWidget | None = None) -> None:
        super().__init__(parent, Qt.WindowType.Window)
        self.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose, True)
        self.filepath = filepath
        self.embed: OfficeEmbedProtocol | None = None
        self._display_name = ""  # of a remote file edited through a temporary copy
        self._loaded = False
        self._force_unsaved = False
        self._disk_state: tuple[int, int] | None = None  # of the file as last read or written
        self._released = False
        self._clamped_on_show = False
        self._place = ""
        self._zoom = 1.0
        self._caps = office_bridge.probe_office_file(filepath)
        self._prompt = PasswordPrompt(self)

        self._build_actions()
        self._build_toolbar()
        self._build_body()
        bind_theme(self, self._refresh_icons)
        self._unsubscribe_i18n: Callable[[], None] | None = on_language_changed(self._on_language_changed)

        self.resize(1000, 720)
        restore_window_geometry(self, _GEOMETRY_SECTION)
        self.retranslate_ui()
        self._load()

    # ------------------------------------------------------------------
    # Construction
    # ------------------------------------------------------------------

    def _action(self, icon: str, slot: Callable[..., object], *, checkable: bool = False) -> QAction:
        action = QAction(self)
        action.setData(icon)
        action.setCheckable(checkable)
        action.triggered.connect((lambda on: slot(on)) if checkable else (lambda *_: slot()))
        return action

    def _build_actions(self) -> None:
        self.action_save = self._action("document-save", self.save)
        self.action_save.setShortcut(QKeySequence.StandardKey.Save)
        self.action_save_as = self._action("document-save-as", self.save_as)
        self.action_save_as.setShortcut(QKeySequence("Ctrl+Shift+S"))
        # The engine handles the keys of these itself, so they carry no shortcut here.
        self.action_undo = self._action("edit-undo", lambda: self._edit("undo"))
        self.action_redo = self._action("edit-redo", lambda: self._edit("redo"))
        self.action_cut = self._action("edit-cut", self._cut)
        self.action_copy = self._action("edit-copy", self._copy)
        self.action_paste = self._action("edit-paste", self._paste)
        self.action_bold = self._action("format-bold", lambda on: self._edit("set_bold", on), checkable=True)
        self.action_italic = self._action("format-italic", lambda on: self._edit("set_italic", on), checkable=True)
        self.action_underline = self._action(
            "format-underline", lambda on: self._edit("set_underline", on), checkable=True)
        self.alignment_actions: dict[str, QAction] = {}
        group = QActionGroup(self)
        for name in ("left", "center", "right", "justify"):
            action = self._action(
                f"align-{name}", lambda _on, side=name: self._edit("set_alignment", side), checkable=True)
            group.addAction(action)
            self.alignment_actions[name] = action
        self.action_zoom_out = self._action("viewer-zoom-out", lambda: self._edit("zoom_out"))
        self.action_zoom_reset = self._action("", lambda: self._edit("reset_zoom"))
        self.action_zoom_in = self._action("viewer-zoom-in", lambda: self._edit("zoom_in"))

    def _build_toolbar(self) -> None:
        self.toolbar = self.addToolBar("")
        self.toolbar.setObjectName("OfficeEditorToolBar")
        self.toolbar.setMovable(False)
        self.toolbar.setIconSize(QSize(20, 20))
        self.font_combo = QFontComboBox(self)
        self.font_combo.setMaximumWidth(180)
        self.font_combo.setInsertPolicy(QComboBox.InsertPolicy.NoInsert)
        self.font_combo.textActivated.connect(lambda family: self._edit("set_font_family", family))
        self.size_combo = QComboBox(self)
        self.size_combo.setEditable(True)
        self.size_combo.setInsertPolicy(QComboBox.InsertPolicy.NoInsert)
        self.size_combo.addItems([str(size) for size in _FONT_SIZES])
        self.size_combo.setMaximumWidth(72)
        self.size_combo.textActivated.connect(self._on_size_chosen)
        size_edit = self.size_combo.lineEdit()
        if size_edit is not None:  # a size that is not in the list
            size_edit.returnPressed.connect(lambda: self._on_size_chosen(self.size_combo.currentText()))

        bar = self.toolbar
        bar.addActions([self.action_save, self.action_save_as])
        bar.addSeparator()
        bar.addActions([self.action_undo, self.action_redo])
        bar.addSeparator()
        bar.addActions([self.action_cut, self.action_copy, self.action_paste])
        bar.addSeparator()
        self._font_widgets = [bar.addWidget(self.font_combo), bar.addWidget(self.size_combo)]
        for action in self._font_widgets:  # a workbook has its cells formatted by the buttons alone
            action.setVisible(self._caps.kind != "spreadsheet")
        bar.addActions([self.action_bold, self.action_italic, self.action_underline])
        bar.addSeparator()
        bar.addActions(list(self.alignment_actions.values()))
        bar.addSeparator()
        bar.addActions([self.action_zoom_out, self.action_zoom_reset, self.action_zoom_in])

    def _build_body(self) -> None:
        body = QWidget(self)
        layout = QVBoxLayout(body)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)
        self.upsell_bar = OfficeUpsellBar(
            "edit", lambda: self.filepath, before_open_external=self._before_open_external, parent=body)
        layout.addWidget(self.upsell_bar)

        self.format_banner = QWidget(body)
        self.format_banner.setObjectName("OfficeFormatBanner")
        self.format_banner.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        bind_style(self.format_banner,
                   "#OfficeFormatBanner {{ background: {surface}; border-bottom: 1px solid {border}; }}")
        banner_layout = QHBoxLayout(self.format_banner)
        banner_layout.setContentsMargins(*insets("md", "xs"))
        banner_layout.setSpacing(space("sm"))
        self.format_label = QLabel(self.format_banner)
        self.format_label.setWordWrap(True)
        self.format_button = QPushButton(self.format_banner)
        self.format_button.clicked.connect(lambda: self.save_as())
        banner_layout.addWidget(self.format_label, 1)
        banner_layout.addWidget(self.format_button)
        layout.addWidget(self.format_banner)

        self.stack = QStackedWidget(body)
        self.placeholder = DocumentPlaceholder(self.stack)
        self.placeholder.retry_requested.connect(self._open)
        self.stack.addWidget(self.placeholder)
        layout.addWidget(self.stack, 1)
        self.setCentralWidget(body)
        self.place_label = QLabel(self)
        self.statusBar().addWidget(self.place_label)

    # ------------------------------------------------------------------
    # Loading
    # ------------------------------------------------------------------

    def _load(self) -> None:
        self._sync_actions()
        if office_bridge.exceeds_render_limit(self.filepath):
            self.placeholder.explain(tr("This file is too large to edit here."), can_retry=False)
            return
        try:
            embed = office_bridge.create_office_widget(self.filepath, read_only=False, parent=self)
        except Exception as exc:  # Whatever keeps the engine from starting, the window explains it.
            _log.exception("No Office editor for %s", self.filepath)
            self.placeholder.explain(str(exc), can_retry=False)
            return
        self.embed = embed
        embed.document_loaded.connect(self._on_document_loaded)
        embed.load_failed.connect(self._on_load_failed)
        embed.dirty_changed.connect(lambda _dirty: self._update_title())
        embed.selection_format_changed.connect(self._on_format_changed)
        embed.page_or_sheet_changed.connect(self._on_place_changed)
        embed.zoom_changed.connect(self._on_zoom_changed)
        widget = cast(QWidget, embed)
        HostContextMenu(widget, self._fill_context_menu)
        self.stack.addWidget(widget)
        self._open()

    def _open(self) -> None:
        """Read the file, asking for a password when it needs one."""
        if self.embed is not None:
            self._prompt = PasswordPrompt(self)
            self.embed.load_file(self.filepath, password_provider=self._prompt)

    def _on_document_loaded(self, _info: dict) -> None:
        self._loaded = True
        self._disk_state = self._read_disk_state()
        widget = cast(QWidget, self.embed)
        self.stack.setCurrentWidget(widget)
        widget.setFocus()
        self._sync_actions()
        self._update_title()

    def _on_load_failed(self, message: str) -> None:
        self.placeholder.explain(message, locked=self._prompt.asked)
        self.stack.setCurrentWidget(self.placeholder)

    # ------------------------------------------------------------------
    # Editing
    # ------------------------------------------------------------------

    def _edit(self, method: str, *args: object) -> None:
        """Call an editing method of the document and return the keyboard to it."""
        if self.embed is not None and self._loaded:
            getattr(self.embed, method)(*args)
            cast(QWidget, self.embed).setFocus()

    def _on_size_chosen(self, text: str) -> None:
        try:
            size = float(text.replace(",", "."))
        except ValueError:
            return
        if 1 <= size <= 1638:  # the range Office accepts
            self._edit("set_font_size", size)

    def _copy(self) -> None:
        if self.embed is not None and self._loaded:
            copy_from(self.embed)

    def _cut(self) -> None:
        self._clipboard_edit("cut")

    def _paste(self) -> None:
        self._clipboard_edit("paste")

    def _clipboard_edit(self, method: str) -> None:
        """Cut or paste in the field being typed into, otherwise in the document."""
        if self.embed is None or not self._loaded:
            return
        target = focused_text_field(cast(QWidget, self.embed)) or self.embed
        getattr(target, method)()

    def _fill_context_menu(self, menu: QMenu) -> None:
        menu.addActions([self.action_cut, self.action_copy, self.action_paste])
        menu.addSeparator()
        menu.addActions([self.action_undo, self.action_redo])

    def _on_format_changed(self, state: dict) -> None:
        self.action_bold.setChecked(bool(state.get("bold")))
        self.action_italic.setChecked(bool(state.get("italic")))
        self.action_underline.setChecked(bool(state.get("underline")))
        alignment = self.alignment_actions.get(str(state.get("alignment")))
        if alignment is not None:
            alignment.setChecked(True)
        self.action_undo.setEnabled(bool(state.get("can_undo")))
        self.action_redo.setEnabled(bool(state.get("can_redo")))
        family = str(state.get("font_family") or "")
        if not self.font_combo.hasFocus():
            if family:
                self.font_combo.setCurrentFont(QFont(family))
            self.font_combo.setEditText(family)  # empty without text, and names fonts not installed
        size = float(state.get("font_size") or 0)
        if not self.size_combo.hasFocus():
            self.size_combo.setEditText(f"{size:g}" if size > 0 else "")
        self._update_title()

    def _on_place_changed(self, place: str) -> None:
        self._place = place
        self.place_label.setText(localized_place(place))

    def _on_zoom_changed(self, factor: float) -> None:
        self._zoom = factor
        self.action_zoom_reset.setText(f"{round(factor * 100)}%")

    # ------------------------------------------------------------------
    # Saving
    # ------------------------------------------------------------------

    def is_dirty(self) -> bool:
        """Whether closing would lose changes, including text still being typed."""
        return self.embed is not None and self._loaded and (self._force_unsaved or self.embed.is_dirty())

    def mark_unsaved(self) -> None:
        """Treat the document as unsaved (e.g. its upload back to a network VFS failed)."""
        self._force_unsaved = True
        self._update_title()

    def save(self) -> bool:
        """Save in place, or under a new name when the format cannot be written."""
        if self.embed is None or not self._loaded:
            return False
        if not self._caps.can_write:
            return self.save_as()
        on_disk = self._read_disk_state()
        if on_disk is not None and on_disk != self._disk_state:  # e.g. saved in ATBOffice meanwhile
            question = safe_tr("'%s' already exists. Overwrite it?", self._name())
            if not self._confirm(f"{tr('This file has been modified on disk by another program.')}\n\n{question}"):
                return False
        return self._write(None)

    def _read_disk_state(self) -> tuple[int, int] | None:
        """Modification time and size of the file, ``None`` when it is gone."""
        try:
            info = os.stat(self.filepath)
        except OSError:  # deleted or moved: saving writes the file again
            return None
        return info.st_mtime_ns, info.st_size

    def save_as(self) -> bool:
        """Ask for a name and save there; the window then edits that file."""
        if self.embed is None or not self._loaded:
            return False
        extensions = self._save_extensions()
        stem = os.path.splitext(self._name())[0]
        folder = os.path.dirname(os.path.abspath(self.filepath))
        if self._in_vfs_temp(folder):
            folder = os.path.expanduser("~")  # the temporary copy is deleted with the window
        filters = [f"{ext[1:].upper()} (*{ext})" for ext in extensions]
        target, chosen = QFileDialog.getSaveFileName(
            self, tr("Save As"), os.path.join(folder, stem + extensions[0]), ";;".join(filters))
        if not target:
            return False
        if os.path.splitext(target)[1].lower() not in extensions:
            target += extensions[filters.index(chosen)] if chosen in filters else extensions[0]
            if os.path.exists(target) and not self._confirm(
                    safe_tr("'%s' already exists. Overwrite it?", os.path.basename(target))):
                return False
        loses_password = self._prompt.asked and os.path.splitext(target)[1].lower() in _UNPROTECTED_EXTENSIONS
        if loses_password and not self._confirm(
                tr("This format cannot be protected. The copy will open without a password. Save anyway?")):
            return False
        return self._write(target)

    def _save_extensions(self) -> list[str]:
        """Formats this document can be saved in, its own or the suggested one first."""
        own = os.path.splitext(self.filepath)[1].lower()
        first = own if self._caps.can_write else self._caps.suggested_save_ext
        others = _SAVE_AS.get(self._caps.kind or "", ())
        return list(dict.fromkeys(ext for ext in (first, *others) if ext))

    @staticmethod
    def _in_vfs_temp(folder: str) -> bool:
        root = os.path.realpath(vfs_temp_root())
        try:
            return os.path.commonpath([os.path.realpath(folder), root]) == root
        except ValueError:  # different drives
            return False

    def _confirm(self, question: str) -> bool:
        yes, no = QMessageBox.StandardButton.Yes, QMessageBox.StandardButton.No
        return QMessageBox.question(self, tr("Office Editor"), question, yes | no, no) == yes

    def _write(self, target: str | None) -> bool:
        assert self.embed is not None
        destination = target or self.filepath
        try:
            # The engine replaces the file, which would also succeed on a read-only one.
            if os.path.exists(destination) and not os.access(destination, os.W_OK):
                raise PermissionError(destination)
            saved_path = str(self.embed.save(target))
        except PermissionError:
            self._save_failed(safe_tr(
                "'%s' is read-only or you do not have permission to change it.\n\n"
                "Use Save As to save a copy somewhere else.", os.path.basename(destination)))
            return False
        except Exception as exc:  # A writer may raise anything; the document stays open and unsaved.
            _log.warning("Could not save %s", destination, exc_info=True)
            reason = exc.strerror if isinstance(exc, OSError) and exc.strerror else str(exc)
            self._save_failed(safe_tr("Failed to save file '%s':\n%s", os.path.basename(destination), reason))
            return False
        self._force_unsaved = False
        if target is not None and not self._same_file(saved_path, self.filepath):
            self._display_name = ""
        self.filepath = saved_path
        self._disk_state = self._read_disk_state()
        self._caps = office_bridge.probe_office_file(saved_path)
        self._sync_actions()
        self.file_saved.emit(saved_path)  # a failed upload marks the document unsaved again
        self._update_title()
        return True

    @staticmethod
    def _same_file(a: str, b: str) -> bool:
        return os.path.realpath(a) == os.path.realpath(b)

    def _save_failed(self, message: str) -> None:
        QMessageBox.critical(self, tr("Save Failed"), message)

    # ------------------------------------------------------------------
    # Window
    # ------------------------------------------------------------------

    def set_display_name(self, name: str) -> None:
        """Show *name* in the title instead of the name of a temporary copy."""
        self._display_name = name
        self._update_title()

    def _name(self) -> str:
        return self._display_name or os.path.basename(self.filepath)

    def _update_title(self) -> None:
        marker = "* " if self.is_dirty() else ""
        self.setWindowTitle(f"{marker}{self._name()} — {tr('Office Editor')}")

    def _sync_actions(self) -> None:
        """Enable what the open document allows and explain a format that cannot be written."""
        ready = self._loaded
        for action in (self.action_save_as, self.action_cut, self.action_copy, self.action_paste,
                       self.action_bold, self.action_italic, self.action_underline,
                       self.action_zoom_in, self.action_zoom_out, self.action_zoom_reset,
                       *self.alignment_actions.values(), *self._font_widgets):
            action.setEnabled(ready)
        self.font_combo.setEnabled(ready)
        self.size_combo.setEnabled(ready)
        self.action_save.setEnabled(ready and self._caps.can_write)
        embed = self.embed
        self.action_undo.setEnabled(ready and embed is not None and embed.can_undo())
        self.action_redo.setEnabled(ready and embed is not None and embed.can_redo())
        self.format_banner.setVisible(ready and not self._caps.can_write)
        self._retranslate_banner()

    def _retranslate_banner(self) -> None:
        suggested = self._caps.suggested_save_ext or ""
        self.format_label.setText(safe_tr(
            "This format cannot be saved in place. Save a %s copy to keep your changes.", suggested))
        self.format_button.setText(safe_tr("Save As %s…", suggested))

    def _refresh_icons(self) -> None:
        for action in self.findChildren(QAction):
            icon = action.data()
            if isinstance(icon, str) and icon:
                action.setIcon(get_app_icon_by_name(icon, 20))

    def _on_language_changed(self, _lang: str | None = None) -> None:
        self.retranslate_ui()

    def retranslate_ui(self) -> None:
        """Re-apply translated texts."""
        self.toolbar.setWindowTitle(tr("Office Editor"))
        for action, text in (
            (self.action_save, tr("Save")),
            (self.action_save_as, tr("Save As")),
            (self.action_undo, tr("Undo")),
            (self.action_redo, tr("Redo")),
            (self.action_cut, tr("Cut")),
            (self.action_copy, tr("Copy")),
            (self.action_paste, tr("Paste")),
            (self.action_bold, tr("Bold")),
            (self.action_italic, tr("Italic")),
            (self.action_underline, tr("Underline")),
            (self.alignment_actions["left"], tr("Align Left")),
            (self.alignment_actions["center"], tr("Align Center")),
            (self.alignment_actions["right"], tr("Align Right")),
            (self.alignment_actions["justify"], tr("Justify")),
            (self.action_zoom_out, tr("Zoom Out")),
            (self.action_zoom_in, tr("Zoom In")),
        ):
            action.setText(text)
            action.setToolTip(text)
        self.action_zoom_reset.setText(f"{round(self._zoom * 100)}%")
        self.action_zoom_reset.setToolTip(tr("Actual Size"))
        for combo, text in ((self.font_combo, tr("Font Family")), (self.size_combo, tr("Font Size"))):
            combo.setToolTip(text)
            combo.setAccessibleName(text)
        self.place_label.setText(localized_place(self._place))
        self.placeholder.retranslate_ui()
        self.upsell_bar.retranslate_ui()
        self._retranslate_banner()
        self._update_title()

    def showEvent(self, event: QShowEvent) -> None:
        super().showEvent(event)
        if not self._clamped_on_show:
            self._clamped_on_show = True
            clamp_window_to_screen(self)

    def event(self, event: QEvent) -> bool:
        if event.type() == QEvent.Type.DeferredDelete:
            self._release()
        return super().event(event)

    def confirm_unsaved(self, question: str) -> bool:
        """Offer to save changes first; False when the user cancels or the save fails."""
        if not self.is_dirty():
            return True
        buttons = QMessageBox.StandardButton
        answer = QMessageBox.warning(
            self, tr("Unsaved Changes"), question, buttons.Save | buttons.Discard | buttons.Cancel, buttons.Save)
        if answer == buttons.Save:
            return self.save() and not self._force_unsaved
        return answer == buttons.Discard

    def _before_open_external(self) -> bool:
        """ATBOffice reads the file from disk, so save changes before it opens."""
        return self.confirm_unsaved(safe_tr(
            "File '%s' has unsaved changes.\nDo you want to save them before opening it in ATBOffice?", self._name()))

    def closeEvent(self, event: QCloseEvent) -> None:
        """Ask about unsaved changes, then release the document."""
        if not self.confirm_unsaved(safe_tr(
                "File '%s' has unsaved changes.\nDo you want to save them before closing?", self._name())):
            event.ignore()
            return
        save_window_geometry(self, _GEOMETRY_SECTION)
        self._release()
        event.accept()
        self.closed.emit()

    def _release(self) -> None:
        if self._released:
            return
        self._released = True
        if self._unsubscribe_i18n is not None:
            self._unsubscribe_i18n()
            self._unsubscribe_i18n = None
        if self.embed is not None:
            self.embed.cleanup()
