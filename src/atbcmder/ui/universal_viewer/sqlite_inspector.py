"""SQLite Cell/BLOB inspector dialog and structured Schema Explorer widget."""
from __future__ import annotations

import json
import logging
import sqlite3
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any, Optional

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QFontDatabase, QPixmap
from PySide6.QtWidgets import (
    QApplication,
    QCheckBox,
    QDialog,
    QFileDialog,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QPlainTextEdit,
    QPushButton,
    QScrollArea,
    QTableWidget,
    QTableWidgetItem,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from atbcmder.core.i18n import safe_tr, tr
from atbcmder.core.theme_manager import ThemeManager
from atbcmder.core.theme_metrics import font_px, insets, space
from .highlighter_pygments import PygmentsHighlighter
from .sqlite_readonly import quote_sqlite_identifier

_log = logging.getLogger(__name__)

#: Cap hex preview rendering to keep huge BLOBs responsive.
MAX_HEX_PREVIEW_BYTES = 256 * 1024


def format_hex_dump(data: bytes, max_bytes: int = MAX_HEX_PREVIEW_BYTES) -> str:
    """Format *data* as a classic 16-byte-per-row hex + ASCII dump."""
    view = memoryview(data)[:max_bytes]
    lines: list[str] = []
    for offset in range(0, len(view), 16):
        chunk = bytes(view[offset:offset + 16])
        left = " ".join(f"{b:02X}" for b in chunk[:8])
        right = " ".join(f"{b:02X}" for b in chunk[8:])
        hex_part = f"{left:<23}  {right:<23}"
        ascii_part = "".join(chr(b) if 32 <= b < 127 else "." for b in chunk)
        lines.append(f"{offset:08X}  {hex_part}  |{ascii_part}|")
    if len(data) > max_bytes:
        lines.append(safe_tr("... truncated (%d bytes total)", len(data)))
    return "\n".join(lines)


def try_format_json(value: Any) -> Optional[str]:
    """Return pretty-printed JSON if *value* is a JSON object or array string/bytes."""
    raw_text: Optional[str] = None
    if isinstance(value, str):
        raw_text = value
    elif isinstance(value, (bytes, bytearray, memoryview)):
        try:
            raw_text = bytes(value).decode("utf-8")
        except UnicodeDecodeError:
            return None
    if not raw_text:
        return None
    stripped = raw_text.strip()
    if not stripped or stripped[0] not in ("{", "["):
        return None
    try:
        parsed = json.loads(stripped)
    except (ValueError, TypeError):
        return None
    if not isinstance(parsed, (dict, list)):
        return None
    return json.dumps(parsed, indent=2, ensure_ascii=False)


@dataclass(frozen=True)
class DecodedTimestamp:
    local: str
    utc: str
    milliseconds: bool


class TimestampDecoder:
    """Recognizes integers that look like Unix epoch times between 2001 and 2100."""

    SECONDS = (1_000_000_000, 4_102_444_800)
    MILLISECONDS = (1_000_000_000_000, 4_102_444_800_000)

    @classmethod
    def decode(cls, value: Any) -> Optional[DecodedTimestamp]:
        if isinstance(value, str) and value.isascii() and value.isdecimal() and len(value) <= 13:
            value = int(value)
        if isinstance(value, bool) or not isinstance(value, (int, float)):
            return None
        if cls.SECONDS[0] <= value <= cls.SECONDS[1]:
            milliseconds = False
        elif cls.MILLISECONDS[0] <= value <= cls.MILLISECONDS[1]:
            milliseconds = True
        else:
            return None
        moment = datetime.fromtimestamp(value / 1000 if milliseconds else value, tz=timezone.utc)
        precision = "milliseconds" if milliseconds else "seconds"
        return DecodedTimestamp(
            local=moment.astimezone().isoformat(timespec=precision),
            utc=moment.isoformat(timespec=precision).replace("+00:00", "Z"),
            milliseconds=milliseconds,
        )


class CellBlobInspectorDialog(QDialog):
    """Inspect a single SQLite cell value (full text, pretty JSON, image, hex dump, Save BLOB)."""

    def __init__(
        self,
        column_name: str,
        raw_value: Any,
        parent: Optional[QWidget] = None,
    ) -> None:
        super().__init__(parent)
        self.setObjectName("CellBlobInspectorDialog")
        self._column_name = column_name
        self._raw_value = raw_value
        self._raw_bytes: Optional[bytes] = None
        self._pixmap: Optional[QPixmap] = None
        self._pretty_json: Optional[str] = None

        if isinstance(raw_value, (bytes, bytearray, memoryview)):
            self._raw_bytes = bytes(raw_value)
            pm = QPixmap()
            if self._raw_bytes and pm.loadFromData(self._raw_bytes) and not pm.isNull():
                self._pixmap = pm
        elif raw_value is not None:
            self._raw_bytes = str(raw_value).encode("utf-8")

        self._pretty_json = try_format_json(raw_value)

        self.resize(680, 480)
        self._setup_ui()
        self.retranslate_ui()

    @property
    def has_json_tab(self) -> bool:
        return self._pretty_json is not None

    @property
    def has_image_tab(self) -> bool:
        return self._pixmap is not None

    @property
    def raw_bytes(self) -> Optional[bytes]:
        return self._raw_bytes

    def _value_type_label(self) -> str:
        val = self._raw_value
        if val is None:
            return "NULL"
        if isinstance(val, (bytes, bytearray, memoryview)):
            return f"BLOB ({len(val):,} B)"
        if isinstance(val, int):
            return "INTEGER"
        if isinstance(val, float):
            return "REAL"
        text = str(val)
        return f"TEXT ({len(text):,} chars)"

    def _setup_ui(self) -> None:
        layout = QVBoxLayout(self)
        layout.setContentsMargins(*insets("md", "md"))
        layout.setSpacing(space("sm"))

        # Metadata header
        header = QHBoxLayout()
        self.meta_label = QLabel(self)
        self.meta_label.setStyleSheet(f"font-weight: 600; font-size: {font_px('body')}px;")
        header.addWidget(self.meta_label)
        header.addStretch(1)

        self.wrap_checkbox = QCheckBox(self)
        self.wrap_checkbox.setChecked(True)
        self.wrap_checkbox.toggled.connect(self._on_wrap_toggled)
        header.addWidget(self.wrap_checkbox)
        layout.addLayout(header)

        mono_font = QFontDatabase.systemFont(QFontDatabase.SystemFont.FixedFont)
        mono_font.setPointSize(11)
        is_dark = ThemeManager.instance().is_dark()

        # Tabs
        self.tabs = QTabWidget(self)
        layout.addWidget(self.tabs, 1)

        # 1. Text tab
        self.text_edit = QPlainTextEdit(self)
        self.text_edit.setReadOnly(True)
        self.text_edit.setFont(mono_font)
        self.text_edit.setLineWrapMode(QPlainTextEdit.LineWrapMode.WidgetWidth)
        if self._raw_value is None:
            self.text_edit.setPlainText("NULL")
        elif isinstance(self._raw_value, (bytes, bytearray, memoryview)):
            try:
                self.text_edit.setPlainText(bytes(self._raw_value).decode("utf-8"))
            except UnicodeDecodeError:
                self.text_edit.setPlainText(bytes(self._raw_value).decode("utf-8", errors="replace"))
        else:
            self.text_edit.setPlainText(str(self._raw_value))
        self._text_tab_idx = self.tabs.addTab(self.text_edit, "")

        # 2. Pretty JSON tab (when valid JSON)
        self.json_edit: Optional[QPlainTextEdit] = None
        self._json_highlighter: Optional[PygmentsHighlighter] = None
        self._json_tab_idx = -1
        if self._pretty_json is not None:
            self.json_edit = QPlainTextEdit(self)
            self.json_edit.setReadOnly(True)
            self.json_edit.setFont(mono_font)
            self.json_edit.setPlainText(self._pretty_json)
            self._json_highlighter = PygmentsHighlighter(self.json_edit.document())
            self._json_highlighter.set_theme(is_dark)
            self._json_highlighter.set_language("json")
            self._json_tab_idx = self.tabs.addTab(self.json_edit, "")

        # 3. Image preview tab (when BLOB decodes as image)
        self.image_label: Optional[QLabel] = None
        self.image_info_label: Optional[QLabel] = None
        self._image_tab_idx = -1
        if self._pixmap is not None:
            img_container = QWidget(self)
            img_layout = QVBoxLayout(img_container)
            img_layout.setContentsMargins(*insets("sm", "sm"))
            self.image_info_label = QLabel(
                f"{self._pixmap.width()} × {self._pixmap.height()} px",
                img_container,
            )
            img_layout.addWidget(self.image_info_label)
            scroll = QScrollArea(img_container)
            scroll.setWidgetResizable(True)
            scroll.setAlignment(Qt.AlignmentFlag.AlignCenter)
            self.image_label = QLabel(scroll)
            self.image_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
            display_pm = self._pixmap
            if display_pm.width() > 600 or display_pm.height() > 360:
                display_pm = display_pm.scaled(
                    600, 360,
                    Qt.AspectRatioMode.KeepAspectRatio,
                    Qt.TransformationMode.SmoothTransformation,
                )
            self.image_label.setPixmap(display_pm)
            scroll.setWidget(self.image_label)
            img_layout.addWidget(scroll, 1)
            self._image_tab_idx = self.tabs.addTab(img_container, "")

        # 4. Hex dump tab (always available for non-NULL values, primary for binary BLOBs)
        self.hex_edit: Optional[QPlainTextEdit] = None
        self._hex_tab_idx = -1
        if self._raw_bytes is not None:
            self.hex_edit = QPlainTextEdit(self)
            self.hex_edit.setReadOnly(True)
            self.hex_edit.setFont(mono_font)
            self.hex_edit.setLineWrapMode(QPlainTextEdit.LineWrapMode.NoWrap)
            self.hex_edit.setPlainText(format_hex_dump(self._raw_bytes))
            self._hex_tab_idx = self.tabs.addTab(self.hex_edit, "")

        # Pick best default tab
        if self._image_tab_idx >= 0:
            self.tabs.setCurrentIndex(self._image_tab_idx)
        elif self._json_tab_idx >= 0:
            self.tabs.setCurrentIndex(self._json_tab_idx)
        elif isinstance(self._raw_value, (bytes, bytearray, memoryview)) and self._hex_tab_idx >= 0:
            self.tabs.setCurrentIndex(self._hex_tab_idx)

        # Footer buttons
        footer = QHBoxLayout()
        self.btn_copy = QPushButton(self)
        self.btn_copy.clicked.connect(self._copy_current_text)
        footer.addWidget(self.btn_copy)

        self.btn_save_blob = QPushButton(self)
        self.btn_save_blob.setEnabled(self._raw_bytes is not None)
        self.btn_save_blob.clicked.connect(self._save_blob_dialog)
        footer.addWidget(self.btn_save_blob)

        footer.addStretch(1)

        self.btn_close = QPushButton(self)
        self.btn_close.clicked.connect(self.accept)
        footer.addWidget(self.btn_close)
        layout.addLayout(footer)

    def _on_wrap_toggled(self, checked: bool) -> None:
        mode = QPlainTextEdit.LineWrapMode.WidgetWidth if checked else QPlainTextEdit.LineWrapMode.NoWrap
        self.text_edit.setLineWrapMode(mode)
        if self.json_edit is not None:
            self.json_edit.setLineWrapMode(mode)

    def _copy_current_text(self) -> None:
        widget = self.tabs.currentWidget()
        if isinstance(widget, QPlainTextEdit):
            text = widget.toPlainText()
        else:
            text = self.text_edit.toPlainText()
        cb = QApplication.clipboard()
        if cb:
            cb.setText(text)

    def save_blob_to_path(self, path: str) -> bool:
        """Write raw bytes to *path*. Returns True on success."""
        if not path or self._raw_bytes is None:
            return False
        with open(path, "wb") as fh:
            fh.write(self._raw_bytes)
        return True

    def _save_blob_dialog(self) -> None:
        if self._raw_bytes is None:
            return
        default_ext = ".png" if self._pixmap is not None else ".bin"
        suggested = f"{self._column_name or 'blob'}{default_ext}"
        path, _ = QFileDialog.getSaveFileName(
            self,
            tr("Save BLOB to File"),
            suggested,
            tr("All Files (*)"),
        )
        if path:
            try:
                self.save_blob_to_path(path)
            except OSError as exc:
                _log.warning("Failed to save BLOB to %s: %s", path, exc)

    def retranslate_ui(self) -> None:
        self.setWindowTitle(safe_tr("Inspect Cell — %s", self._column_name or ""))
        self.meta_label.setText(f"{self._column_name}  •  {self._value_type_label()}")
        self.wrap_checkbox.setText(tr("Word Wrap"))
        self.tabs.setTabText(self._text_tab_idx, tr("Text"))
        if self._json_tab_idx >= 0:
            self.tabs.setTabText(self._json_tab_idx, tr("JSON"))
        if self._image_tab_idx >= 0:
            self.tabs.setTabText(self._image_tab_idx, tr("Image"))
        if self._hex_tab_idx >= 0:
            self.tabs.setTabText(self._hex_tab_idx, tr("Hex"))
        self.btn_copy.setText(tr("Copy"))
        self.btn_save_blob.setText(tr("Save BLOB…"))
        self.btn_close.setText(tr("Close"))


# ---------------------------------------------------------------------------
# Schema Explorer data model & widget
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class ColumnInfo:
    cid: int
    name: str
    col_type: str
    not_null: bool
    default_value: Optional[str]
    pk: int


@dataclass(frozen=True)
class IndexInfo:
    name: str
    unique: bool
    origin: str
    columns: list[str]
    sql: str = ""


@dataclass(frozen=True)
class ForeignKeyInfo:
    fk_id: int
    from_col: str
    target_table: str
    to_col: str
    on_update: str
    on_delete: str


@dataclass(frozen=True)
class TriggerInfo:
    name: str
    sql: str


@dataclass
class TableSchema:
    table_name: str
    ddl: str = ""
    columns: list[ColumnInfo] = field(default_factory=list)
    indexes: list[IndexInfo] = field(default_factory=list)
    foreign_keys: list[ForeignKeyInfo] = field(default_factory=list)
    triggers: list[TriggerInfo] = field(default_factory=list)


def load_table_schema(conn: sqlite3.Connection, table_name: str, ddl: str = "") -> TableSchema:
    """Query structured schema metadata for *table_name* using read-only PRAGMAs."""
    quoted = quote_sqlite_identifier(table_name)
    schema = TableSchema(table_name=table_name, ddl=ddl)

    # Columns
    try:
        for row in conn.execute(f"PRAGMA table_info({quoted})").fetchall():
            schema.columns.append(
                ColumnInfo(
                    cid=int(row[0]),
                    name=str(row[1]),
                    col_type=str(row[2] or ""),
                    not_null=bool(row[3]),
                    default_value=None if row[4] is None else str(row[4]),
                    pk=int(row[5]),
                )
            )
    except sqlite3.Error as exc:
        _log.debug("PRAGMA table_info failed for %s: %s", table_name, exc)

    # Index SQL map from sqlite_master
    idx_sql_map: dict[str, str] = {}
    try:
        for idx_name, idx_sql in conn.execute(
            "SELECT name, sql FROM sqlite_master WHERE type = 'index' AND tbl_name = ?",
            (table_name,),
        ).fetchall():
            idx_sql_map[str(idx_name)] = str(idx_sql or "")
    except sqlite3.Error:
        pass

    # Indexes
    try:
        for row in conn.execute(f"PRAGMA index_list({quoted})").fetchall():
            idx_name = str(row[1])
            unique = bool(row[2])
            origin = str(row[3]) if len(row) > 3 else ""
            cols: list[str] = []
            try:
                q_idx = quote_sqlite_identifier(idx_name)
                for col_row in conn.execute(f"PRAGMA index_info({q_idx})").fetchall():
                    cols.append(str(col_row[2]) if col_row[2] is not None else "(expr)")
            except sqlite3.Error:
                pass
            schema.indexes.append(
                IndexInfo(
                    name=idx_name,
                    unique=unique,
                    origin=origin,
                    columns=cols,
                    sql=idx_sql_map.get(idx_name, ""),
                )
            )
    except sqlite3.Error as exc:
        _log.debug("PRAGMA index_list failed for %s: %s", table_name, exc)

    # Foreign Keys
    try:
        for row in conn.execute(f"PRAGMA foreign_key_list({quoted})").fetchall():
            schema.foreign_keys.append(
                ForeignKeyInfo(
                    fk_id=int(row[0]),
                    target_table=str(row[2]),
                    from_col=str(row[3]),
                    to_col=str(row[4] or ""),
                    on_update=str(row[5] or ""),
                    on_delete=str(row[6] or ""),
                )
            )
    except sqlite3.Error as exc:
        _log.debug("PRAGMA foreign_key_list failed for %s: %s", table_name, exc)

    # Triggers
    try:
        for trig_name, trig_sql in conn.execute(
            "SELECT name, sql FROM sqlite_master WHERE type = 'trigger' AND tbl_name = ? ORDER BY name",
            (table_name,),
        ).fetchall():
            schema.triggers.append(TriggerInfo(name=str(trig_name), sql=str(trig_sql or "")))
    except sqlite3.Error as exc:
        _log.debug("Trigger lookup failed for %s: %s", table_name, exc)

    # Fallback DDL lookup if caller didn't pass it
    if not schema.ddl:
        try:
            row = conn.execute(
                "SELECT sql FROM sqlite_master WHERE name = ? AND type IN ('table', 'view')",
                (table_name,),
            ).fetchone()
            if row and row[0]:
                schema.ddl = str(row[0])
        except sqlite3.Error:
            pass

    return schema


def _make_readonly_table(parent: QWidget, columns: int) -> QTableWidget:
    tbl = QTableWidget(0, columns, parent)
    tbl.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
    tbl.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
    tbl.setAlternatingRowColors(True)
    tbl.verticalHeader().setVisible(False)
    tbl.horizontalHeader().setStretchLastSection(True)
    tbl.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Interactive)
    return tbl


class SchemaExplorerWidget(QWidget):
    """Structured SQLite Schema Explorer: Columns, Indexes, Foreign Keys, Triggers, and DDL."""

    #: Name of the table referenced by the double-clicked foreign key.
    table_requested = Signal(str)

    def __init__(self, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.setObjectName("SqliteSchemaExplorer")
        self._schema: Optional[TableSchema] = None
        self._setup_ui()
        self.retranslate_ui()

    def _setup_ui(self) -> None:
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(space("xs"))

        self.tabs = QTabWidget(self)
        layout.addWidget(self.tabs, 1)

        self.columns_table = _make_readonly_table(self, 6)
        self.indexes_table = _make_readonly_table(self, 4)
        self.fks_table = _make_readonly_table(self, 6)
        self.triggers_table = _make_readonly_table(self, 2)

        self.ddl_view = QPlainTextEdit(self)
        self.ddl_view.setReadOnly(True)
        mono_font = QFontDatabase.systemFont(QFontDatabase.SystemFont.FixedFont)
        mono_font.setPointSize(11)
        self.ddl_view.setFont(mono_font)
        self._ddl_highlighter = PygmentsHighlighter(self.ddl_view.document())
        self._ddl_highlighter.set_theme(ThemeManager.instance().is_dark())
        self._ddl_highlighter.set_language("sql")

        self.fks_table.cellDoubleClicked.connect(self._on_fk_double_clicked)

        self.tabs.addTab(self.columns_table, "")
        self.tabs.addTab(self.indexes_table, "")
        self.tabs.addTab(self.fks_table, "")
        self.tabs.addTab(self.triggers_table, "")
        self.tabs.addTab(self.ddl_view, "")

    @property
    def current_schema(self) -> Optional[TableSchema]:
        return self._schema

    def _on_fk_double_clicked(self, row: int, _column: int) -> None:
        if self._schema is not None and 0 <= row < len(self._schema.foreign_keys):
            self.table_requested.emit(self._schema.foreign_keys[row].target_table)

    def apply_theme(self, dark: bool) -> None:
        self._ddl_highlighter.set_theme(dark)

    def set_schema(self, schema: Optional[TableSchema]) -> None:
        self._schema = schema
        for tbl in (self.columns_table, self.indexes_table, self.fks_table, self.triggers_table):
            tbl.setRowCount(0)
        self.ddl_view.clear()
        if schema is None:
            self._update_tab_titles()
            return

        # Columns
        self.columns_table.setRowCount(len(schema.columns))
        for r, col in enumerate(schema.columns):
            vals = [
                str(col.cid),
                col.name,
                col.col_type,
                "NOT NULL" if col.not_null else "",
                "" if col.default_value is None else col.default_value,
                f"PK ({col.pk})" if col.pk else "",
            ]
            for c, text in enumerate(vals):
                self.columns_table.setItem(r, c, QTableWidgetItem(text))
        self.columns_table.resizeColumnsToContents()

        # Indexes
        self.indexes_table.setRowCount(len(schema.indexes))
        for r, idx in enumerate(schema.indexes):
            vals = [
                idx.name,
                tr("Yes") if idx.unique else tr("No"),
                idx.origin,
                ", ".join(idx.columns),
            ]
            for c, text in enumerate(vals):
                self.indexes_table.setItem(r, c, QTableWidgetItem(text))
        self.indexes_table.resizeColumnsToContents()

        # Foreign Keys
        self.fks_table.setRowCount(len(schema.foreign_keys))
        for r, fk in enumerate(schema.foreign_keys):
            vals = [
                str(fk.fk_id),
                fk.from_col,
                fk.target_table,
                fk.to_col,
                fk.on_update,
                fk.on_delete,
            ]
            for c, text in enumerate(vals):
                self.fks_table.setItem(r, c, QTableWidgetItem(text))
        self.fks_table.resizeColumnsToContents()

        # Triggers
        self.triggers_table.setRowCount(len(schema.triggers))
        for r, trig in enumerate(schema.triggers):
            self.triggers_table.setItem(r, 0, QTableWidgetItem(trig.name))
            self.triggers_table.setItem(r, 1, QTableWidgetItem(trig.sql))
        self.triggers_table.resizeColumnsToContents()

        # Combined DDL
        ddl_parts = []
        if schema.ddl:
            ddl_parts.append(schema.ddl.rstrip(";") + ";")
        for idx in schema.indexes:
            if idx.sql:
                ddl_parts.append(idx.sql.rstrip(";") + ";")
        for trig in schema.triggers:
            if trig.sql:
                ddl_parts.append(trig.sql.rstrip(";") + ";")
        self.ddl_view.setPlainText("\n\n".join(ddl_parts))
        self._update_tab_titles()

    def clear(self) -> None:
        self.set_schema(None)

    def _update_tab_titles(self) -> None:
        s = self._schema
        c_cnt = len(s.columns) if s else 0
        i_cnt = len(s.indexes) if s else 0
        f_cnt = len(s.foreign_keys) if s else 0
        t_cnt = len(s.triggers) if s else 0
        self.tabs.setTabText(0, safe_tr("Columns (%d)", c_cnt))
        self.tabs.setTabText(1, safe_tr("Indexes (%d)", i_cnt))
        self.tabs.setTabText(2, safe_tr("Foreign Keys (%d)", f_cnt))
        self.tabs.setTabText(3, safe_tr("Triggers (%d)", t_cnt))
        self.tabs.setTabText(4, tr("DDL"))

    def retranslate_ui(self) -> None:
        self.columns_table.setHorizontalHeaderLabels([
            "#",
            tr("Name"),
            tr("Type"),
            tr("NOT NULL"),
            tr("Default"),
            tr("Primary Key"),
        ])
        self.indexes_table.setHorizontalHeaderLabels([
            tr("Name"),
            tr("Unique"),
            tr("Origin"),
            tr("Columns"),
        ])
        self.fks_table.setHorizontalHeaderLabels([
            tr("ID"),
            tr("From"),
            tr("Target Table"),
            tr("To"),
            tr("ON UPDATE"),
            tr("ON DELETE"),
        ])
        self.triggers_table.setHorizontalHeaderLabels([
            tr("Name"),
            tr("Event / SQL"),
        ])
        self.ddl_view.setPlaceholderText(tr("Schema definition (DDL) will appear here."))
        self._update_tab_titles()
