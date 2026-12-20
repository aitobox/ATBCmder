"""Regression tests for issue #125: i18n gaps.

* Dialogs that used to bake translated text in at construction time now
  implement ``retranslate_ui`` and pick up a live language switch through the
  global :func:`atbcmder.core.retranslate.retranslate_all` walker.
* ``tr("... %s") % x`` sites are converted to ``safe_tr`` so a translation
  that drops/adds a placeholder can no longer raise inside close/error paths.
* Previously hard-coded English messages (sync stale-path errors, diff size
  limits, font styles) are translated in every shipped locale.
"""
from __future__ import annotations

import ast
import os
import re
from pathlib import Path

import pytest

from atbcmder.core import i18n
from atbcmder.core.i18n import current_language, safe_tr, set_language, tr
from atbcmder.core.retranslate import retranslate_all
from tests._paths import REPO_ROOT

ROOT = REPO_ROOT
SRC = ROOT / "src" / "atbcmder"
LOCALE_DIR = SRC / "locale"


@pytest.fixture
def lang_switch(qapp):
    """Start in English; yield a switcher that changes language and retranslates."""
    previous = current_language() or "en"
    set_language("en")

    def _switch(lang: str) -> None:
        set_language(lang)
        retranslate_all()

    yield _switch
    set_language(previous)
    retranslate_all()


def _zh(msgid: str, *args: object) -> str:
    """Expected zh_CN text (call only while zh_CN is active)."""
    text = safe_tr(msgid, *args)
    assert text != (msgid % args if args else msgid), f"no zh_CN translation for {msgid!r}"
    return text


# ---------------------------------------------------------------------------
# retranslate_ui on dialogs
# ---------------------------------------------------------------------------

def test_external_app_dialog_retranslates(qtbot, lang_switch, tmp_path):
    from atbcmder.ui.external_app_dialog import ExternalAppDialog

    dlg = ExternalAppDialog(str(tmp_path / "a.xyz"), "Preview", "/Applications/Preview.app")
    qtbot.addWidget(dlg)
    assert dlg.windowTitle() == "View — No Built-in Viewer"
    lang_switch("zh_CN")
    assert dlg.windowTitle() == _zh("View — No Built-in Viewer")
    assert dlg._btn_hex.text() == _zh("Open in Hex Mode")
    assert dlg._btn_open.text().strip() == _zh("View with %s", "Preview")
    assert dlg._remember_cb.text() == _zh('Always use %s for "%s" files', "Preview", ".xyz")


def test_no_external_app_dialog_retranslates_after_browse(qtbot, lang_switch, tmp_path, monkeypatch):
    from atbcmder.ui import external_app_dialog as mod

    dlg = mod.NoExternalAppDialog(str(tmp_path / "noext"), mode="edit")
    qtbot.addWidget(dlg)
    assert '"(no extension)"' in dlg._msg_label.text()
    monkeypatch.setattr(mod, "_browse_for_app", lambda parent=None: ("Editor", "/Apps/Editor.app"))
    dlg._on_browse()
    assert dlg._btn_open is not None
    lang_switch("zh_CN")
    assert dlg.windowTitle() == _zh("Edit — No Handler Found")
    assert dlg._btn_open.text() == _zh("Open with %s", "Editor")
    assert dlg._btn_browse.text() == _zh("Change…")
    assert tr("(no extension)") in dlg._remember_cb.text()


def test_permission_onboarding_retranslates(qtbot, lang_switch, monkeypatch):
    from atbcmder.ui import permission_onboarding as mod

    monkeypatch.setattr(mod, "has_full_disk_access", lambda: False)
    monkeypatch.setattr(mod, "is_sandboxed", lambda: False)
    dlg = mod.PermissionOnboardingDialog()
    qtbot.addWidget(dlg)
    dlg._stop_owned_timers()
    lang_switch("zh_CN")
    assert dlg.windowTitle() == _zh("Grant Filesystem Access")
    assert dlg._lbl_title.text() == _zh("Grant Filesystem Access")
    assert dlg.btn_fda.text() == _zh("Open Full Disk Access Settings…")
    assert dlg._btn_close.text() == _zh("Done")
    # Live-granted state survives a language switch.
    dlg._on_fda_granted_restart()
    lang_switch("en")
    assert "Full Disk Access granted!" in dlg._lbl_hint.text()
    assert dlg.btn_fda.text() == "Full Disk Access Granted ✓"


def test_pdf_properties_dialog_retranslates(qtbot, lang_switch, tmp_path):
    from atbcmder.ui.universal_viewer.pdf_properties_dialog import PdfPropertiesDialog

    pdf = tmp_path / "doc.pdf"
    pdf.write_bytes(b"%PDF-1.4\n" + b"0" * 2048)
    dlg = PdfPropertiesDialog(None, str(pdf))
    qtbot.addWidget(dlg)
    lang_switch("zh_CN")
    assert dlg.windowTitle() == _zh("Document Properties")
    assert dlg._tabs.tabText(0) == _zh("Description")
    labels = [label.text() for label, *_ in dlg._rows]
    assert _zh("Title:") in labels and _zh("File Size:") in labels
    security = [line.text() for label, _fn, line, _v in dlg._rows if label.text() == _zh("Security:")]
    assert security == [_zh("None")]


def test_upgrade_dialogs_retranslate(qtbot, lang_switch, monkeypatch):
    from atbcmder.core.upgrade_manager import VersionInfo
    from atbcmder.ui import upgrade_dialog as mod

    monkeypatch.setattr(mod.CheckUpdateDialog, "start_check", lambda self: None)
    monkeypatch.setattr(mod.DownloadProgressDialog, "_start_download_worker", lambda self: None)
    monkeypatch.setattr(mod, "IS_LINUX", False)  # the .dmg flow; Linux wording is checked below

    check = mod.CheckUpdateDialog()
    qtbot.addWidget(check)
    check.show_error("boom")
    info = VersionInfo(version="9.9.9", filename="ATBCmder-9.9.9.dmg", download_url="https://x/y.dmg")
    dl = mod.DownloadProgressDialog(info)
    qtbot.addWidget(dl)

    lang_switch("zh_CN")
    assert check.windowTitle() == _zh("Check for Updates")
    assert check.status_label.text() == f"{_zh('Error checking for updates:')}\nboom"
    assert check.action_btn.text() == _zh("Download and Install")
    assert dl.windowTitle() == _zh("Downloading Update")
    assert dl.label.text() == f"{_zh('Downloading:')} ATBCmder-9.9.9.dmg"
    assert dl.cancel_btn.text() == _zh("Cancel")


def test_linux_upgrade_dialog_retranslates(qtbot, lang_switch, monkeypatch):
    from atbcmder.core.upgrade_manager import VersionInfo
    from atbcmder.ui import upgrade_dialog as mod

    monkeypatch.setattr(mod.CheckUpdateDialog, "start_check", lambda self: None)
    monkeypatch.setattr(mod, "IS_LINUX", True)
    monkeypatch.setattr(mod, "detect_linux_install_source", lambda: "deb")
    monkeypatch.setattr(mod, "get_current_version", lambda: "1.0.0")

    check = mod.CheckUpdateDialog()
    qtbot.addWidget(check)
    check.on_result(VersionInfo("9.9.9", "https://x/atbcmder_9.9.9_amd64.deb", "atbcmder_9.9.9_amd64.deb"))

    lang_switch("zh_CN")
    assert check.action_btn.text() == _zh("Download and Update")
    assert check.download_page_btn.text() == _zh("Open Download Page")
    assert check.status_label.text().endswith(_zh("Update ATBCmder with your system's package manager."))


def test_diff_viewer_retranslates(qtbot, lang_switch, tmp_path):
    from atbcmder.ui.diff_viewer import DiffViewerDialog

    left, right = tmp_path / "l.txt", tmp_path / "r.txt"
    left.write_text("a\nb\nc\n", encoding="utf-8")
    right.write_text("a\nB\nc\n", encoding="utf-8")
    dlg = DiffViewerDialog(str(left), str(right))
    qtbot.addWidget(dlg)
    assert dlg._lbl_hunk.text() == "Difference 1 of 1"
    lang_switch("zh_CN")
    assert dlg._lbl_hunk.text() == _zh("Difference %d of %d", 1, 1)
    assert dlg._btn_save_left.text() == _zh("💾 Save Left")
    assert dlg._cb_ws.text() == _zh("Ignore &whitespace")
    assert dlg.windowTitle() == _zh("Compare — %s ↔ %s", "l.txt", "r.txt")


def test_diff_viewer_binary_info_retranslates(qtbot, lang_switch, tmp_path):
    from atbcmder.ui.diff_viewer import DiffViewerDialog

    left, right = tmp_path / "l.bin", tmp_path / "r.bin"
    left.write_bytes(b"\x00\x01\x02")
    right.write_bytes(b"\x00\x01\x03")
    dlg = DiffViewerDialog(str(left), str(right))
    qtbot.addWidget(dlg)
    assert dlg._binary_info is not None
    lang_switch("zh_CN")
    assert dlg._lbl_hunk.text() == _zh("Binary files differ (first diff at byte offset %d)", 2)
    assert dlg._editor_left.toPlainText().splitlines()[0] == _zh("=== BINARY FILE (READ-ONLY) ===")


def test_sync_secondary_dialogs_retranslate(qtbot, lang_switch):
    from atbcmder.ui.sync_dirs_dlg import OverwriteConfirmDialog, SyncErrorsDialog, SyncPerformDialog

    ow = OverwriteConfirmDialog("/s/a", "/d/a", 10, 0.0, 20, 0.0)
    perf = SyncPerformDialog([], "/left", "/right", skipped_count=3)
    errs = SyncErrorsDialog(["x"], "summary")
    for w in (ow, perf, errs):
        qtbot.addWidget(w)
    lang_switch("zh_CN")
    assert ow.windowTitle() == _zh("Confirm File Overwrite")
    assert ow._btn_skip_all.text() == _zh("Skip All")
    assert ow._lbl_target.text().startswith(f"<b>{_zh('Target:')}</b>")
    assert perf.windowTitle() == _zh("Synchronize")
    assert perf._ops_gb.title() == _zh("Operations")
    assert perf.lbl_skipped is not None
    assert perf.lbl_skipped.text() == _zh("Skipped / Conflicts: %d items (will not be synchronized)", 3)
    assert errs.windowTitle() == _zh("Sync Errors Summary")
    assert errs._copy_btn.text() == _zh("Copy All")


def test_font_panel_styles_line_retranslates(qtbot, lang_switch):
    from atbcmder.ui.universal_viewer.font_panel import FontPanel

    panel = FontPanel()
    qtbot.addWidget(panel)
    panel._font_info = ("TTF", 2048, "demo.ttf", ["Regular", "Bold"])
    panel._render_font_info()
    assert panel.font_info_label.text().endswith("Styles: Regular, Bold")
    lang_switch("zh_CN")
    assert panel.font_info_label.text().endswith(_zh("Styles: %s", "Regular, Bold"))


# ---------------------------------------------------------------------------
# Previously untranslated messages
# ---------------------------------------------------------------------------

def test_differ_truncation_marker_is_translated(lang_switch, tmp_path, monkeypatch):
    from atbcmder.core.differ import TextDiffer

    f = tmp_path / "big.txt"
    f.write_text("\n".join(str(i) for i in range(10)), encoding="utf-8")
    monkeypatch.setattr(TextDiffer, "MAX_DIFF_LINES", 3)
    lang_switch("zh_CN")
    lines, *_rest, truncated = TextDiffer.read_file_safe(str(f))
    assert truncated is True
    assert lines[-1] == _zh("[Truncated: Exceeded %d lines limit]", 3)


def test_sync_stale_path_error_is_translated(lang_switch, tmp_path):
    from atbcmder.ui.sync_dirs_dlg import SyncExecuteWorker, _StaleSyncActionError

    root = tmp_path / "root"
    root.mkdir()
    outside = tmp_path / "elsewhere" / "f.txt"
    lang_switch("zh_CN")
    with pytest.raises(_StaleSyncActionError) as excinfo:
        SyncExecuteWorker._assert_path_within_root(
            SyncExecuteWorker.__new__(SyncExecuteWorker), str(outside), str(root), os.path.realpath(root)
        )
    assert str(excinfo.value) == _zh("%s is outside its synchronization root", str(outside))


ISSUE_125_IDS = [
    "%s changed during synchronization; item preserved at %s",
    "%s; item preserved at %s",
    "%s is outside its synchronization root",
    "%s: entry changed while it was being compared",
    "%s was replaced after comparison",
    "%s was replaced before staging",
    "Invalid path component in %s",
    "%s changed during cleanup",
    "%s changed type during synchronization",
    "%s changed after comparison",
    "%s changed during synchronization",
    "%s disappeared after comparison",
    "%s disappeared during synchronization",
    "%s has no captured source snapshot",
    "%s appeared after comparison and was not reviewed",
    "[File '%s' exceeds maximum diff size limit]",
    "[Truncated: Exceeded %d lines limit]",
    "Styles: %s",
]

_PH = re.compile(r"%[-#0 +]*\d*(?:\.\d+)?[sdif]")


def _locales() -> list[Path]:
    return sorted(p for p in LOCALE_DIR.glob("*/LC_MESSAGES/atbcmder.po"))


@pytest.mark.parametrize("po_path", _locales(), ids=lambda p: p.parent.parent.name)
def test_new_strings_translated_with_matching_placeholders(po_path):
    content = po_path.read_text(encoding="utf-8")
    for msgid in ISSUE_125_IDS:
        esc = msgid.replace("\\", "\\\\").replace('"', '\\"')
        m = re.search(r'^msgid "%s"\nmsgstr "(.*)"$' % re.escape(esc), content, re.M)
        assert m, f"{po_path.parent.parent.name}: missing {msgid!r}"
        msgstr = m.group(1)
        assert msgstr and msgstr != esc, f"{po_path.parent.parent.name}: untranslated {msgid!r}"
        assert sorted(_PH.findall(msgstr)) == sorted(_PH.findall(msgid)), (po_path, msgid, msgstr)


# ---------------------------------------------------------------------------
# safe_tr robustness
# ---------------------------------------------------------------------------

class _BrokenCatalog:
    """Translation that drops every placeholder (a classic translator slip)."""

    def gettext(self, message: str) -> str:
        return "BROKEN"

    def ngettext(self, s: str, p: str, n: int) -> str:
        return "BROKEN"


def test_safe_tr_falls_back_on_broken_translation(monkeypatch):
    monkeypatch.setattr(i18n, "_translation", _BrokenCatalog())
    # "BROKEN" % ("x",) raises TypeError -> English fallback
    assert safe_tr("File '%s' has unsaved changes.", "a.txt") == "File 'a.txt' has unsaved changes."


def test_safe_tr_supports_named_placeholders(monkeypatch):
    assert safe_tr("Could not save file '%(path)s':\n%(error)s", {"path": "p", "error": "e"}) == (
        "Could not save file 'p':\ne"
    )

    class _Missing(_BrokenCatalog):
        def gettext(self, message: str) -> str:
            return "%(nope)s"

    monkeypatch.setattr(i18n, "_translation", _Missing())
    assert safe_tr("Unsupported encoding '%(encoding)s': %(error)s", {"encoding": "x", "error": "y"}) == (
        "Unsupported encoding 'x': y"
    )


def test_editor_close_prompt_survives_broken_translation(qtbot, monkeypatch, tmp_path):
    """The audit's example: a bad .po entry used to raise TypeError inside closeEvent."""
    from PySide6.QtGui import QCloseEvent
    from PySide6.QtWidgets import QMessageBox

    from atbcmder.ui.editor.window import EditorWindow

    f = tmp_path / "note.txt"
    f.write_text("hi", encoding="utf-8")
    win = EditorWindow(str(f))
    qtbot.addWidget(win)
    win._is_dirty = True
    shown: list[str] = []

    def _fake_warning(parent, title, text, *a, **k):
        shown.append(text)
        return QMessageBox.StandardButton.Discard

    monkeypatch.setattr(QMessageBox, "warning", staticmethod(_fake_warning))
    monkeypatch.setattr(i18n, "_translation", _BrokenCatalog())
    win.closeEvent(QCloseEvent())
    assert shown and "note.txt" in shown[0]


# ---------------------------------------------------------------------------
# Tracking: no new unsafe ``tr(...) % ...`` sites
# ---------------------------------------------------------------------------

# Remaining tracked sites: ``worker/io_engine.py`` runs in the separate I/O
# worker process and formats with the stdlib ``gettext._`` (no app catalog is
# bound there), so it cannot raise on a bad app translation. Converting it
# needs language plumbing into the worker process (tracked separately).
# ``ui/multi_rename.py`` formats a plural ``ntr()`` result; there is no
# ``safe_ntr`` counterpart yet (tracked separately).
_ALLOWED_UNSAFE = {"worker/io_engine.py": 5, "ui/multi_rename.py": 1}


def _unsafe_tr_percent_sites() -> dict[str, int]:
    found: dict[str, int] = {}
    for path in SRC.rglob("*.py"):
        tree = ast.parse(path.read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            if not (isinstance(node, ast.BinOp) and isinstance(node.op, ast.Mod)):
                continue
            call = node.left
            if not isinstance(call, ast.Call):
                continue
            func = call.func
            name = func.id if isinstance(func, ast.Name) else getattr(func, "attr", None)
            if name in {"tr", "_tr", "_", "ntr"}:
                rel = path.relative_to(SRC).as_posix()
                found[rel] = found.get(rel, 0) + 1
    return found


def test_no_new_unsafe_tr_percent_formatting():
    assert _unsafe_tr_percent_sites() == _ALLOWED_UNSAFE


def test_safe_ntr_formats_and_falls_back(monkeypatch):
    """safe_ntr picks the plural form and never raises on a broken translation (#454)."""
    from atbcmder.core import i18n

    assert i18n.safe_ntr("Copy %d Item", "Copy %d Items", 1) == "Copy 1 Item"
    assert i18n.safe_ntr("Copy %d Item", "Copy %d Items", 12) == "Copy 12 Items"

    class Broken:
        def ngettext(self, singular, plural, n):
            return "%s %s"

    monkeypatch.setattr(i18n, "_translation", Broken())
    assert i18n.safe_ntr("Copy %d Item", "Copy %d Items", 3) == "Copy 3 Items"
