"""Tests for the lazy ATBOffice adapter and the Office entries of the file-type registry."""
from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

from atbcmder.core import office_bridge
from atbcmder.core.file_type_registry import EditorKind, PanelId, panel_for_extension, resolve_editor_kind

SOURCE_TEXTS = (
    "密码不正确，无法打开文档。",
    "此文档受密码保护，需要输入密码才能打开。",
    "找不到指定的文件：{path}",
    "无法打开文件“{name}”：文件已损坏或无法读取。",
    "无法打开 {0}：{1}",
    "不支持的旧版二进制文件格式。",
    "您输入的值不在所允许的有效性范围内。",
)


@pytest.fixture
def fresh_bridge(monkeypatch: pytest.MonkeyPatch):
    """The bridge as at startup: nothing imported or initialized yet."""
    monkeypatch.setattr(office_bridge, "_embed", None)
    monkeypatch.setattr(office_bridge, "_import_attempted", False)
    monkeypatch.setattr(office_bridge, "_initialized", False)
    return office_bridge


@pytest.fixture
def missing_engine(fresh_bridge, monkeypatch: pytest.MonkeyPatch):
    calls: list[str] = []

    def blocked(name: str):
        calls.append(name)
        raise ImportError(name)

    monkeypatch.setattr(office_bridge.importlib, "import_module", blocked)
    return calls


@pytest.fixture
def docx_file(tmp_path: Path) -> Path:
    import docx
    path = tmp_path / "a.docx"
    docx.Document().save(str(path))
    return path


def test_empty_files_are_left_to_other_applications(tmp_path: Path) -> None:
    path = tmp_path / "new.docx"
    path.touch()
    assert not office_bridge.can_view(path) and not office_bridge.can_edit(path)


# --- engine missing -----------------------------------------------------------

def test_missing_engine_degrades_and_is_tried_once(missing_engine, docx_file: Path) -> None:
    assert office_bridge.is_available() is False
    assert office_bridge.ensure_initialized() is False
    assert office_bridge.probe_office_file(docx_file) == office_bridge.UNSUPPORTED
    assert not office_bridge.can_view(docx_file)
    assert not office_bridge.can_edit(docx_file)
    with pytest.raises(RuntimeError):
        office_bridge.create_office_widget(docx_file)
    assert missing_engine == ["atboffice.embed"]


def test_importing_the_bridge_does_not_load_the_engine() -> None:
    code = "import sys, atbcmder.core.office_bridge; sys.exit('atboffice' in sys.modules)"
    assert subprocess.run([sys.executable, "-c", code], env={**os.environ, "PYTHONPATH": os.pathsep.join(sys.path)}).returncode == 0


def test_probe_failure_is_unsupported(fresh_bridge, monkeypatch: pytest.MonkeyPatch) -> None:
    def broken(*_args, **_kwargs):
        raise ValueError("damaged")

    monkeypatch.setattr(office_bridge, "_load_embed", lambda: SimpleNamespace(probe=broken))
    assert office_bridge.probe_office_file("x.docx") == office_bridge.UNSUPPORTED


# --- engine present -------------------------------------------------------------

def test_initialization_is_idempotent_and_translates(fresh_bridge, monkeypatch: pytest.MonkeyPatch) -> None:
    calls: list[object] = []
    fake = SimpleNamespace(
        init_embedded_runtime=lambda **kw: calls.append(kw),
        set_embed_translator=lambda fn: calls.append(fn),
    )
    monkeypatch.setattr(office_bridge, "_load_embed", lambda: fake)
    assert office_bridge.ensure_initialized() and office_bridge.ensure_initialized()
    assert calls == [{"load_bundled_fonts": True, "disable_spellcheck": True}, office_bridge._translate]


@pytest.mark.parametrize("source", SOURCE_TEXTS)
def test_engine_messages_are_translated(source: str, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(office_bridge, "tr", lambda text: f"<{text}>")
    translated = office_bridge._translate(source)
    assert translated.startswith("<") and translated.isascii() or "“{name}”" in translated
    for field in ("{path}", "{name}", "{0}", "{1}"):
        assert (field in translated) == (field in source)


def test_unknown_engine_text_is_kept() -> None:
    assert office_bridge._translate("未知文本") == "未知文本"


def test_initialization_leaves_the_application_alone(qapp, fresh_bridge) -> None:
    pytest.importorskip("atboffice.embed")
    before = (qapp.styleSheet(), qapp.palette(), qapp.windowIcon().cacheKey())
    assert office_bridge.ensure_initialized()
    assert (qapp.styleSheet(), qapp.palette(), qapp.windowIcon().cacheKey()) == before


def test_centred_xls_cells_get_a_valid_alignment(qapp, fresh_bridge) -> None:
    reader = pytest.importorskip("atboffice.modules.spreadsheet.io.xls_reader")
    assert office_bridge.ensure_initialized()
    office_bridge._fix_xls_centering()  # applying it twice changes nothing
    # The values of ST_VerticalAlignment, in the order .xls numbers them.
    assert [reader._map_vert_align(i) for i in range(5)] == ["top", "center", "bottom", "justify", "distributed"]


def test_real_probe(tmp_path: Path, docx_file: Path) -> None:
    pytest.importorskip("atboffice.embed")
    caps = office_bridge.probe_office_file(docx_file)
    assert (caps.supported, caps.kind, caps.can_read, caps.can_write) == (True, "writer", True, True)
    assert not office_bridge.probe_office_file(tmp_path / "missing.docx").supported

    rtf_named_doc = tmp_path / "letter.doc"
    rtf_named_doc.write_bytes(rb"{\rtf1\ansi hi}")
    binary_doc = tmp_path / "old.doc"
    binary_doc.write_bytes(b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1" + bytes(600))
    csv = tmp_path / "a.csv"
    csv.write_text("a,b\n")
    assert office_bridge.can_edit(docx_file) and office_bridge.can_edit(rtf_named_doc)
    assert not office_bridge.can_edit(binary_doc)
    assert not office_bridge.can_view(csv) and not office_bridge.can_edit(csv)


def test_oversized_files_are_left_to_the_older_panels(docx_file: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setitem(office_bridge.MAX_OFFICE_RENDER_SIZE, PanelId.DOCUMENT, 10)
    assert office_bridge.exceeds_render_limit(docx_file)
    assert not office_bridge.can_view(docx_file)


_SHOWN_TEXT_CHECK = """
import re, sys
from pathlib import Path
import atboffice.core.i18n as engine_i18n
from atbcmder.core import office_bridge

excluded = office_bridge._load_embed().NUITKA_EXCLUDES


class Blocked:
    def find_spec(self, name, path=None, target=None):
        if any(name == entry or name.startswith(entry + ".") for entry in excluded):
            raise ImportError(name)


assert not [m for m in sys.modules if m in excluded]
sys.meta_path.insert(0, Blocked())
engine_i18n._LOCALE_DIR = Path("/nonexistent")
engine_i18n._SOURCE_EN = None
manager = engine_i18n.get_i18n_manager()
manager._catalog = type(manager._catalog)("zh-CN")
from PySide6.QtWidgets import QApplication, QWidget

app = QApplication([])
for path in sys.argv[1:]:
    widget = office_bridge.create_office_widget(path, read_only=False)
    errors = []
    widget.load_failed.connect(errors.append)
    widget.load_file(path)
    widget.show()
    app.processEvents()
    assert not errors, errors
    for child in widget.findChildren(QWidget):
        if child.isVisible():
            for name in ("text", "toolTip", "placeholderText"):
                text = getattr(child, name, str)()
                assert not re.search("[\\u4e00-\\u9fff]", text), (path, text)
    widget.cleanup()
"""


def test_stripped_build_shows_no_untranslated_text(tmp_path: Path, docx_file: Path) -> None:
    """As packaged: without the excluded modules and ATBOffice's own catalogs."""
    pytest.importorskip("atboffice.embed")
    import openpyxl
    import pptx
    openpyxl.Workbook().save(tmp_path / "a.xlsx")
    deck = pptx.Presentation()
    deck.slides.add_slide(deck.slide_layouts[0])
    deck.save(str(tmp_path / "a.pptx"))
    files = [str(docx_file), str(tmp_path / "a.xlsx"), str(tmp_path / "a.pptx")]
    env = {**os.environ, "PYTHONPATH": os.pathsep.join(sys.path), "QT_QPA_PLATFORM": "offscreen"}
    result = subprocess.run([sys.executable, "-c", _SHOWN_TEXT_CHECK, *files], env=env, capture_output=True, text=True)
    assert result.returncode == 0, result.stderr[-2000:]


# --- installed ATBOffice ----------------------------------------------------------

def test_detection_on_macos(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(office_bridge.sys, "platform", "darwin")
    monkeypatch.setattr(office_bridge.os.path, "isdir", lambda p: p == office_bridge.MACOS_APP_PATH)
    assert office_bridge.detect_local_atboffice() == "/Applications/ATBOffice.app"
    monkeypatch.setattr(office_bridge.os.path, "isdir", lambda _p: False)
    assert office_bridge.detect_local_atboffice() is None


def test_detection_on_linux(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(office_bridge.sys, "platform", "linux")
    monkeypatch.setattr(office_bridge.shutil, "which", lambda name: f"/usr/bin/{name}")
    assert office_bridge.detect_local_atboffice() == "/usr/bin/atboffice"


@pytest.mark.parametrize("platform,app,expected", [
    ("darwin", "/Applications/ATBOffice.app", ["open", "-a", "/Applications/ATBOffice.app"]),
    ("linux", "/usr/bin/atboffice", ["/usr/bin/atboffice"]),
])
def test_handoff_passes_the_path_as_one_argument(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, platform: str, app: str, expected: list[str]
) -> None:
    commands: list[list[str]] = []

    def popen(command, **kwargs):
        assert not kwargs.get("shell")
        commands.append(command)
        return SimpleNamespace(wait=lambda timeout: 0)

    monkeypatch.setattr(office_bridge, "detect_local_atboffice", lambda: app)
    monkeypatch.setattr(office_bridge.sys, "platform", platform)
    monkeypatch.setattr(office_bridge.subprocess, "Popen", popen)
    target = tmp_path / "a; rm -rf b.docx"
    assert office_bridge.open_in_local_atboffice(target)
    assert commands == [[*expected, str(target)]]


def test_handoff_failures_are_reported(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(office_bridge, "detect_local_atboffice", lambda: None)
    assert not office_bridge.open_in_local_atboffice("a.docx")

    def popen(*_args, **_kwargs):
        raise OSError("gone")

    monkeypatch.setattr(office_bridge, "detect_local_atboffice", lambda: "/x")
    monkeypatch.setattr(office_bridge.subprocess, "Popen", popen)
    assert not office_bridge.open_in_local_atboffice("a.docx")


# --- registry ---------------------------------------------------------------------

@pytest.mark.parametrize("panel,extensions", [
    (PanelId.DOCUMENT, ".docx .docm .dotx .dotm .rtf"),
    (PanelId.SPREADSHEET, ".xlsx .xlsm .xltx .xltm .xls .xlt"),
    (PanelId.PRESENTATION, ".pptx .pptm .ppsx .ppsm .potx .potm"),
])
def test_office_extensions(panel: PanelId, extensions: str) -> None:
    for ext in extensions.split():
        assert panel_for_extension(ext) is panel, ext
        assert resolve_editor_kind(f"file{ext}") is EditorKind.OFFICE, ext


def test_other_formats_keep_their_editor() -> None:
    for ext in (".csv", ".tsv"):
        assert resolve_editor_kind(f"file{ext}") is EditorKind.TEXT
    for ext in (".pages", ".numbers", ".key", ".doc", ".ppt", ".odt", ".ods", ".odp"):
        assert resolve_editor_kind(f"file{ext}") is EditorKind.EXTERNAL_ONLY
