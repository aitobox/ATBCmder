"""Lazy, typed adapter around the embedded ATBOffice engine (``atboffice.embed``).

This is the only module that imports ``atboffice``. Everything is loaded on first
use, so the application starts and Quick View runs without it, and every function
degrades to "unsupported" when the package is absent.
"""
from __future__ import annotations

import importlib
import logging
import os
import shutil
import subprocess
import sys
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING, Any, Optional, Protocol, cast

from atbcmder.core.file_type_registry import EditorKind, PanelId, panel_for_extension, resolve_editor_kind
from atbcmder.core.i18n import tr

if TYPE_CHECKING:
    from PySide6.QtWidgets import QWidget

_log = logging.getLogger(__name__)

OFFICE_WEBSITE_URL = "https://office.aitobox.com"
MACOS_APP_PATH = "/Applications/ATBOffice.app"
LINUX_BINARY_NAME = "atboffice"

#: Office-like files that always stay with the built-in viewers.
OFFICE_FALLBACK_EXCLUDED_EXTENSIONS: frozenset[str] = frozenset({".csv", ".tsv", ".pages", ".numbers", ".key"})

#: Documents are parsed on the GUI thread; larger files use the older panels.
MAX_OFFICE_RENDER_SIZE: dict[PanelId, int] = {
    PanelId.DOCUMENT: 50 * 1024 * 1024,
    PanelId.SPREADSHEET: 30 * 1024 * 1024,
    PanelId.PRESENTATION: 50 * 1024 * 1024,
}

PasswordProvider = Callable[[str], Optional[str]]


@dataclass(frozen=True)
class OfficeCapabilities:
    """What the embedded engine can do with one file (mirrors ``EmbedCapabilities``)."""

    supported: bool = False
    kind: Optional[str] = None
    adapter_id: Optional[str] = None
    can_read: bool = False
    can_write: bool = False
    supports_encrypted: bool = False
    suggested_save_ext: Optional[str] = None


UNSUPPORTED = OfficeCapabilities()


class OfficeEmbedProtocol(Protocol):
    """The part of ``OfficeEmbedWidget`` ATBCmder uses; the object is also a ``QWidget``."""

    document_loaded: Any
    load_failed: Any
    dirty_changed: Any
    saved: Any
    zoom_changed: Any
    page_or_sheet_changed: Any
    selection_format_changed: Any

    def load_file(self, path: str | Path, *, password: str | None = None,
                  password_provider: PasswordProvider | None = None) -> None: ...
    def save(self, target: str | Path | None = None) -> Path: ...
    def is_dirty(self) -> bool: ...
    def capabilities(self) -> Any: ...
    def cleanup(self) -> None: ...
    def set_zoom(self, factor: float) -> None: ...
    def zoom_in(self) -> None: ...
    def zoom_out(self) -> None: ...
    def reset_zoom(self) -> None: ...
    def find(self, query: str, *, forward: bool = True, case_sensitive: bool = False) -> tuple[int, int]: ...
    def clear_find(self) -> None: ...
    def copy_selection(self) -> None: ...
    def cut(self) -> None: ...
    def paste(self) -> None: ...
    def undo(self) -> None: ...
    def redo(self) -> None: ...
    def can_undo(self) -> bool: ...
    def can_redo(self) -> bool: ...
    def set_bold(self, enabled: bool) -> None: ...
    def set_italic(self, enabled: bool) -> None: ...
    def set_underline(self, enabled: bool) -> None: ...
    def set_font_family(self, family: str) -> None: ...
    def set_font_size(self, size_pt: float) -> None: ...
    def set_alignment(self, alignment: Any) -> None: ...


# ---------------------------------------------------------------------------
# Loading
# ---------------------------------------------------------------------------

_embed: Any = None
_import_attempted = False
_initialized = False


def _load_embed() -> Any:
    """``atboffice.embed``, or ``None`` when it cannot be imported (tried once)."""
    global _embed, _import_attempted
    if not _import_attempted:
        _import_attempted = True
        try:
            _embed = importlib.import_module("atboffice.embed")
        except ImportError as exc:
            _log.info("ATBOffice engine unavailable: %s", exc)
        except Exception:  # A broken optional engine must not take the file manager down.
            _log.exception("ATBOffice engine failed to import")
    return _embed


def is_available() -> bool:
    """Whether the embedded Office engine is installed."""
    return _load_embed() is not None


def _translate(source: str) -> str:
    """Translate a text the engine shows; unknown texts go through the catalog as they are."""
    known = {
        "密码不正确，无法打开文档。": tr("Incorrect password. Unable to open document."),
        "此文档受密码保护，需要输入密码才能打开。": tr(
            "This document is password-protected. Enter the password to open it."
        ),
        "找不到指定的文件：{path}": tr("File not found: {path}"),
        "无法打开文件“{name}”：文件已损坏或无法读取。": tr(
            "Unable to open “{name}”: the file is corrupted or unreadable."
        ),
        "无法打开 {0}：{1}": tr("Unable to open {0}: {1}"),
        "不支持的旧版二进制文件格式。": tr("Unsupported legacy binary file format."),
        "您输入的值不在所允许的有效性范围内。": tr("The value entered is outside the allowed validation range."),
        "页面编辑画布 (Word 2003 视图)": tr("Document page"),
        "幻灯片画布": tr("Slide"),
        "名称框：跳转至指定单元格或区域": tr("Name box: go to a cell or range"),
        "定义的名称": tr("Defined names"),
        "取消 (Esc)": tr("Cancel (Esc)"),
        "输入 (Enter)": tr("Accept entry (Enter)"),
        "在此处输入公式或内容...": tr("Type a value or formula…"),
        "第一张工作表": tr("First sheet"),
        "上一张工作表": tr("Previous sheet"),
        "下一张工作表": tr("Next sheet"),
        "最后一张工作表": tr("Last sheet"),
    }
    return known.get(source) or tr(source)  # i18n: dynamic


def _fix_xls_centering() -> None:
    """Correct how ATBOffice 1.9.0 reads vertically centred cells of an ``.xls`` workbook.

    It names them "middle", which it draws at the bottom and writes to ``.xlsx`` as a
    value the format does not have, so other applications reject the saved copy.
    """
    try:
        reader: Any = importlib.import_module("atboffice.modules.spreadsheet.io.xls_reader")
        original = reader._map_vert_align
        if original(1) == "middle":
            reader._map_vert_align = lambda value: "center" if value == 1 else original(value)
    except (ImportError, AttributeError):  # another engine version: nothing to correct
        _log.debug("No .xls alignment correction", exc_info=True)


def ensure_initialized() -> bool:
    """Prepare the engine once; call it only after the ``QApplication`` exists."""
    global _initialized
    embed = _load_embed()
    if embed is None:
        return False
    if not _initialized:
        embed.init_embedded_runtime(load_bundled_fonts=True, disable_spellcheck=True)
        embed.set_embed_translator(_translate)
        _fix_xls_centering()
        _initialized = True
    return True


# ---------------------------------------------------------------------------
# Probing and widgets
# ---------------------------------------------------------------------------

def probe_office_file(path: str | Path, *, office_only: bool = True) -> OfficeCapabilities:
    """What the engine can do with *path*; unsupported when it is absent or unreadable."""
    embed = _load_embed()
    if embed is None:
        return UNSUPPORTED
    try:
        caps = embed.probe(path, office_only=office_only)
    except Exception:  # Damaged files may raise anything; the older viewers then report it.
        _log.warning("Could not probe %s", path, exc_info=True)
        return UNSUPPORTED
    return OfficeCapabilities(
        supported=bool(caps.supported),
        kind=caps.kind,
        adapter_id=caps.adapter_id,
        can_read=bool(caps.can_read),
        can_write=bool(caps.can_write),
        supports_encrypted=bool(caps.supports_encrypted),
        suggested_save_ext=caps.suggested_save_ext,
    )


def _office_panel(path: str | Path) -> PanelId | None:
    """The Office panel for *path*'s extension, or ``None`` when the engine never handles it."""
    ext = Path(path).suffix.lower()
    if ext in OFFICE_FALLBACK_EXCLUDED_EXTENSIONS:
        return None
    panel = panel_for_extension(ext)
    return panel if panel in MAX_OFFICE_RENDER_SIZE else None


def _size(path: str | Path) -> int:
    try:
        return os.path.getsize(path)
    except OSError:
        return 0


def exceeds_render_limit(path: str | Path) -> bool:
    """Whether *path* is too large to lay out on the GUI thread."""
    panel = _office_panel(path)
    return panel is not None and _size(path) > MAX_OFFICE_RENDER_SIZE[panel]


def can_view(path: str | Path) -> bool:
    """Whether F3 shows *path* with the embedded engine.

    The engine cannot open an empty file, such as one just created with Shift+F4.
    """
    panel = _office_panel(path)
    return (
        panel is not None
        and 0 < _size(path) <= MAX_OFFICE_RENDER_SIZE[panel]
        and probe_office_file(path).can_read
    )


def can_edit(path: str | Path) -> bool:
    """Whether F4 opens *path* in the Office editor.

    The content decides for legacy names: a ``.doc`` holding RTF is editable, a
    binary one is not.
    """
    kind = resolve_editor_kind(str(path))
    return kind in (EditorKind.OFFICE, EditorKind.EXTERNAL_ONLY) and can_view(path)


def create_office_widget(
    path: str | Path,
    *,
    read_only: bool = True,
    show_rulers: bool = False,
    show_formula_bar: bool = True,
    parent: QWidget | None = None,
) -> OfficeEmbedProtocol:
    """Create the embedded view for *path*. The caller opens the file with ``load_file()``."""
    if not ensure_initialized():
        raise RuntimeError("The ATBOffice engine is not available")
    embed = _load_embed()
    config = embed.EmbedConfig(
        mode=embed.EmbedMode.READ_ONLY if read_only else embed.EmbedMode.BASIC_EDIT,
        theme="blue",
        style="classic",
        show_rulers=show_rulers,
        show_formula_bar=show_formula_bar,
        disable_spellcheck=True,
    )
    widget = embed.create_embed_widget(path, config=config, parent=parent)
    # "Insert function" opens a dialog that application builds leave out (NUITKA_EXCLUDES).
    formula_bar = getattr(getattr(widget, "_view", None), "formula_bar", None)
    function_button = getattr(formula_bar, "btn_fx", None)
    if function_button is not None:
        function_button.hide()
    return cast(OfficeEmbedProtocol, widget)


# ---------------------------------------------------------------------------
# The installed ATBOffice application
# ---------------------------------------------------------------------------

def detect_local_atboffice() -> str | None:
    """Path of the installed ATBOffice application, or ``None``."""
    if sys.platform == "darwin":
        return MACOS_APP_PATH if os.path.isdir(MACOS_APP_PATH) else None
    return shutil.which(LINUX_BINARY_NAME)


def open_in_local_atboffice(filepath: str | Path) -> bool:
    """Open *filepath* in the installed ATBOffice; False when it is absent or does not start."""
    app = detect_local_atboffice()
    if app is None:
        return False
    target = os.path.abspath(filepath)  # never starts with "-", so it cannot be read as an option
    command = ["open", "-a", app, target] if sys.platform == "darwin" else [app, target]
    try:
        process = subprocess.Popen(
            command, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
            start_new_session=True,
        )
        if sys.platform == "darwin":
            return process.wait(timeout=10) == 0  # "open" returns once the app was told
    except subprocess.TimeoutExpired:
        return True  # still launching
    except OSError as exc:
        _log.warning("Could not start ATBOffice: %s", exc)
        return False
    return True
