"""Batch 9 regression tests covering remaining Core/Perf/Platform/Editor/Terminal/Viewer P2 items."""

from __future__ import annotations

import os
import stat
import sys
import types
from pathlib import Path
from unittest.mock import MagicMock

import pytest
from PIL import Image
from PySide6.QtCore import QDateTime, Qt
from PySide6.QtGui import QKeyEvent

from atbcmder.core.file_ops import CopyMoveWorker
from atbcmder.core.fs_model import FileSystemModel
from atbcmder.core.session_manager import PanelState, SessionManager, SessionState, TabState
from atbcmder.core.theme_manager import ThemeManager
from atbcmder.core.theme_styles import build_stylish_qss
from atbcmder.core.thumbnail_manager import ThumbnailManager, _save_png_atomic
from atbcmder.tool.benchmark_tool import BenchmarkWorker
from atbcmder.ui.command_parser import CommandParser
from atbcmder.ui.diff_viewer import DiffEditor
from atbcmder.ui.editor.code_editor import CodeEditorWidget
from atbcmder.ui.editor.status_bar import EditorStatusBar
from atbcmder.ui.multi_rename import MultiRenameDialog
from atbcmder.ui.quick_view_panel import QuickViewContainer, QuickViewPropertiesWidget
from atbcmder.ui.system_tools.clean_panel import CleanCategory, CleanPanel
from atbcmder.ui.terminal_widget import TerminalWidget
from atbcmder.ui.tooltip_registry import format_badge_shortcut, get_tooltip_data
from atbcmder.ui.universal_viewer.code_viewer import CodeViewerWidget
from atbcmder.ui.universal_viewer.document_panel import DocumentPanel, _build_doc_css
from atbcmder.ui.universal_viewer.pdf_password_dialog import PdfPasswordDialog
from atbcmder.ui.universal_viewer.pdf_properties_dialog import PdfPropertiesDialog
from atbcmder.ui.universal_viewer.status_bar import ViewerStatusBar
from atbcmder.ui.universal_viewer.subtitle_overlay import SubtitleOverlayWidget
from atbcmder.ui.universal_viewer.video_osd_overlay import VideoOsdControls
from atbcmder.ui.viewer import ViewerDialog
from atbcmder.worker.io_engine import ProcessIOEngine


def test_p2_20_copy_move_worker_throttles_chunk_progress(qapp, tmp_path: Path) -> None:
    """P2-20: Chunked copy throttles intermediate chunk signals by monotonic interval."""
    src = tmp_path / "big.bin"
    dest = tmp_path / "out.bin"
    src.write_bytes(b"x" * 2048)

    worker = CopyMoveWorker([str(src)], str(tmp_path), move=False)
    worker._buffer_size = 64
    worker._progress_interval = 10.0

    emits: list[int] = []
    worker.progress_detailed.connect(lambda _f, done, *_rest: emits.append(int(done)))
    assert worker._copy_file_chunked(str(src), str(dest), verify=False) is True
    # Only the first chunk (last_emit=0.0) plus final completion emit occur for fast copy.
    assert len(emits) <= 2
    assert emits[-1] == 2048


def test_p2_25_26_fs_model_header_alignment_and_root_cancel(qapp) -> None:
    """P2-25 & P2-26: Header TextAlignmentRole matches column data; root cancel spares other dirs."""
    model = FileSystemModel()
    try:
        name_align = model.headerData(0, Qt.Orientation.Horizontal, Qt.ItemDataRole.TextAlignmentRole)
        size_align = model.headerData(2, Qt.Orientation.Horizontal, Qt.ItemDataRole.TextAlignmentRole)
        assert name_align == int(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
        assert size_align == int(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
    finally:
        model.shutdown()

    mgr = ThumbnailManager()
    try:
        root_child = MagicMock()
        nested = MagicMock()
        mgr._in_flight = {
            "/top.png:96": root_child,
            "/sub/deep.png:96": nested,
        }
        mgr.cancel_pending("/")
        root_child.cancel.assert_called_once()
        nested.cancel.assert_not_called()
        assert "/sub/deep.png:96" in mgr._in_flight
    finally:
        mgr.shutdown()


def test_p2_29_31_32_session_atomic_mask_qss_and_thumb_atomic(qapp, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """P2-29/31/32: Dynamic SessionManager path & atomic write; #MaskStatusLabel QSS; atomic PNG save."""
    monkeypatch.setattr("atbcmder.core.session_manager.config_directory", lambda: tmp_path)
    monkeypatch.setattr(SessionManager, "SESSION_FILE", None)
    assert SessionManager.session_file() == tmp_path / "atbcmder_session.xml"

    st = SessionState(
        window_x=None,
        window_y=None,
        window_width=900,
        window_height=700,
        maximized=False,
        splitter_ratio=0.5,
        left=PanelState(tabs=[TabState(path=str(tmp_path), view_mode="columns", sort_col=0, sort_order="asc")], active_tab=0),
        right=PanelState(tabs=[TabState(path=str(tmp_path), view_mode="columns", sort_col=0, sort_order="asc")], active_tab=0),
    )
    SessionManager.save(st)
    mode = stat.S_IMODE((tmp_path / "atbcmder_session.xml").stat().st_mode)
    assert mode == 0o600
    loaded = SessionManager.load()
    assert loaded is not None and loaded.window_width == 900

    qss = build_stylish_qss(ThemeManager.instance().tokens())
    assert "#MaskStatusLabel" in qss

    img_file = tmp_path / "src.png"
    Image.new("RGB", (32, 32), color=(20, 120, 220)).save(img_file)
    thumb = ThumbnailManager._generate_image(str(img_file), 16)
    assert thumb is not None and not thumb.isNull()
    disk_png = tmp_path / "cache" / "out.png"
    assert _save_png_atomic(thumb, disk_png) is True
    assert disk_png.exists() and not list((tmp_path / "cache").glob("*.tmp"))


def test_p2_34_io_engine_scan_stats_and_files_copied(tmp_path: Path) -> None:
    """P2-34: ProcessIOEngine counts files across copies so IPC carries accurate files_done/total."""
    src = tmp_path / "src"
    src.mkdir()
    (src / "a.txt").write_text("alpha", encoding="utf-8")
    (src / "b.txt").write_text("beta", encoding="utf-8")
    dest = tmp_path / "dest"

    events: list[tuple[str, int, int]] = []
    engine = ProcessIOEngine(on_progress=lambda p, d, t: events.append((p, d, t)))
    cnt, total_b = engine.scan_stats(str(src))
    assert cnt == 2
    assert total_b == 9
    from atbcmder.core.copy_options import CopyOptions

    ok, _ = engine.copy_path(str(src), str(dest), CopyOptions(), is_move=False)
    assert ok is True
    assert engine.files_copied == 2
    assert len(events) >= 2


def test_p2_50_57_78_benchmark_command_parser_and_reveal(qapp, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """P2-50/57/78: Benchmark temp hygiene & cancel stats; CommandParser cwd/output/tr; Popen Finder."""
    bw = BenchmarkWorker()
    res = bw.run_all(str(tmp_path), size_mb=0.1, buffer_kb=16)
    assert len(res) == 4
    assert not (tmp_path / "dc_benchmark.tmp").exists()
    assert not list(tmp_path.glob(".atb_bench_*"))

    parser = CommandParser(base_dir_provider=lambda: str(tmp_path))
    cmd_res = parser._do_external(f"{sys.executable} -c \"import os; print(os.getcwd())\"")
    assert cmd_res.success is True
    assert cmd_res.output_lines and os.path.realpath(cmd_res.output_lines[0]) == os.path.realpath(tmp_path)

    from atbcmder.ui.main_window_menus import MenusMixin
    f_reveal = tmp_path / "show.txt"
    f_reveal.write_text("hi", encoding="utf-8")
    popen_calls: list[list[str]] = []
    monkeypatch.setattr(sys, "platform", "darwin")
    monkeypatch.setattr("subprocess.Popen", lambda cmd, **_kw: popen_calls.append(cmd))
    MenusMixin._reveal_in_finder(types.SimpleNamespace(), [str(f_reveal), "vfs://skip/me"])  # type: ignore[arg-type]
    assert popen_calls == [["open", "-R", str(f_reveal)]]


def test_p2_60_61_62_diff_unicode_code_editor_and_status_bars(qapp) -> None:
    """P2-60/61/62: Astral Unicode diff offset mapping; CodeEditor margin calc; hidden SelLabel."""
    left_editor = DiffEditor(side="left")
    left_editor.setPlainText("😀_AAA_end")
    from atbcmder.core.differ import DiffHunk, DiffType

    hunk = DiffHunk(
        diff_type=DiffType.CHANGED,
        left_start=1,
        left_end=1,
        right_start=1,
        right_end=1,
        left_lines=["😀_AAA_end"],
        right_lines=["😀_BBB_end"],
    )
    left_editor.apply_hunks([hunk])
    assert left_editor._inline_selections
    assert left_editor._inline_selections[0].cursor.selectedText() == "AAA"
    left_editor.deleteLater()

    ce = CodeEditorWidget()
    ce._right_edge = 80
    ce.resize(400, 200)
    ce.repaint()
    ce.deleteLater()

    esb = EditorStatusBar()
    vsb = ViewerStatusBar()
    assert esb.sel_label.isHidden()
    assert vsb.sel_label.isHidden()
    esb.update_selection(5, 10)
    vsb.update_selection(5, 10)
    assert not esb.sel_label.isHidden()
    assert not vsb.sel_label.isHidden()
    esb.update_selection(0, 0)
    vsb.update_selection(0, 0)
    assert esb.sel_label.isHidden()
    assert vsb.sel_label.isHidden()
    esb.deleteLater()
    vsb.deleteLater()


def test_p2_84_95_96_101_108_109_perf_terminal_and_tooltips(qapp, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """P2-84/95/96/101/108/109: MultiRename cache, QuickView dir worker, CleanPanel whitelist cache, Terminal input, Tooltips."""
    f = tmp_path / "alpha.txt"
    f.write_text("hi", encoding="utf-8")
    mr = MultiRenameDialog([str(f)])
    assert str(f) in mr._is_dir_cache
    mr._preview_timer.stop()
    mr.close()

    sub = tmp_path / "subdir"
    sub.mkdir()
    (sub / "x.txt").write_text("1", encoding="utf-8")
    qvc = QuickViewContainer()
    qvc.load_file(str(sub))
    pw: QuickViewPropertiesWidget = qvc.properties_widget
    assert pw._dir_stats_worker is not None
    pw._dir_stats_worker.wait(2000)
    qapp.processEvents()
    assert pw._dir_counts == (1, 0)
    pw.retranslate_ui()
    assert pw.lbl_md5_title.text() != ""
    pw.cleanup()
    qvc.deleteLater()

    cp = CleanPanel(whitelist_file=tmp_path / "wl.txt")
    p1, p2 = str(tmp_path / "a.log"), str(tmp_path / "b.log")
    cp.set_whitelist([p1])
    cp.load_scan_results([CleanCategory(id="logs", name="Logs", size_bytes=2000, paths=[p1, p2])])
    assert len(cp._whitelist_real) == 1
    assert cp.get_selected_clean_paths() == [p2]
    assert cp.execute_button.isEnabled() is True
    cp.close()

    tw = TerminalWidget()
    sent: list[str] = []
    tw.send_input = sent.append  # type: ignore[method-assign]
    tw._display.input_submitted.connect(tw.send_input)
    ev = QKeyEvent(QKeyEvent.Type.KeyPress, Qt.Key.Key_Return, Qt.KeyboardModifier.NoModifier, "\r")
    tw._display.keyPressEvent(ev)
    assert sent and tw._display.maximumBlockCount() == 5000
    assert tw.close() is True

    monkeypatch.setattr(sys, "platform", "linux")
    assert format_badge_shortcut("F3 / Fn+F3") == "F3"
    assert get_tooltip_data("cm_Exchange").shortcut == "Ctrl+U"


def test_p2_113_115_116_117_118_119_120_123_viewers(qapp, tmp_path: Path) -> None:
    """P2-113..123: CodeViewer reset, DocPanel CSS/anchor/timer, PdfDialogs, Subtitle wrap, OSD, Viewer cap."""
    cw = CodeViewerWidget()
    cw._default_font_size = 15
    cw.zoom_in()
    cw.zoom_reset()
    assert cw.font().pointSize() == 15
    cw.deleteLater()

    assert "#1e1e1e" in _build_doc_css(True)
    dp = DocumentPanel()
    dp._render_pages(["<p>Page 1 / 2 decoy text in body</p>", "<p>Second page</p>"], total_words=10)
    assert len(dp._page_start_blocks) == 2
    assert dp._page_start_blocks[1] > dp._page_start_blocks[0]
    dp.jump_to_page(2)
    assert dp._jump_timer.isActive()
    dp.cleanup()
    dp.deleteLater()

    pwd_dlg = PdfPasswordDialog("secret.pdf")
    pwd_dlg.show_error()
    pwd_dlg.retranslate_ui()
    assert pwd_dlg.ok_btn.text() != ""
    pwd_dlg.deleteLater()

    fake_doc = types.SimpleNamespace(
        metaData=lambda _field: QDateTime.fromString("2026-11-25T10:20:30", Qt.DateFormat.ISODate)
    )
    pp = PdfPropertiesDialog.__new__(PdfPropertiesDialog)
    pp.doc = fake_doc  # type: ignore[assignment]
    assert pp._get_meta(0).startswith("2026-11-25")

    sub = SubtitleOverlayWidget()
    sub.resize(300, 120)
    sub.set_text("This is a very long subtitle sentence that should wrap cleanly inside 300px")
    sub.repaint()
    assert sub.width() == 300
    sub.deleteLater()

    osd = VideoOsdControls()
    osd.update_time(5000, 10000)
    assert osd.progress_slider.maximum() == 10000
    assert osd.progress_slider.value() == 5000
    osd.set_play_state(True)
    osd.set_loop_mode("single")
    osd.retranslate_ui()
    assert "Single" in osd.btn_loop.toolTip() or "(L)" in osd.btn_loop.toolTip()
    osd.deleteLater()

    big = tmp_path / "big.txt"
    big.write_bytes(b"A" * 128)
    with pytest.warns(DeprecationWarning):
        vd = ViewerDialog(str(big))
    vd.MAX_TEXT_SIZE = 32  # type: ignore[misc]
    vd._load_file(hex_mode=False)
    assert "truncated" in vd.text_edit.toPlainText().lower() or "截断" in vd.text_edit.toPlainText()
    vd.close()
