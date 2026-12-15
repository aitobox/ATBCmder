"""Unit tests for Batch 3 core miscellaneous, filesystem, search, macros, toolbar, and terminal P1 fixes."""
from __future__ import annotations

import json
import os
import threading
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest
from PySide6.QtCore import Qt

from atbcmder.core.config import Config
from atbcmder.core.differ import (
    BinaryDiffer,
    DirectoryDiffer,
    TextDiffer,
    detect_file_attributes,
)
from atbcmder.core.file_associations import AssociationManager, FileAction
from atbcmder.core.fs_model import NUM_COLS, FileSystemModel
from atbcmder.core.macros import expand_macros
from atbcmder.core.media_helpers import PlaybackHistoryManager, SubtitleTrack
from atbcmder.core.search_backends import DeepScanWorker, SpotlightSearchWorker
from atbcmder.core.semantic_templates import SemanticTemplateCatalog, _ExampleEntry
from atbcmder.core.toolbar_manager import ToolbarDef, ToolbarItem, ToolbarManager
from atbcmder.platform.terminal import _open_terminal_linux, open_terminal_and_run


# ---------------------------------------------------------------------------
# P1-06: differ FIFO and special-file guards
# ---------------------------------------------------------------------------


@pytest.mark.skipif(not hasattr(os, "mkfifo"), reason="os.mkfifo requires POSIX")
def test_p1_06_differ_skips_fifos_without_hanging(tmp_path: Path) -> None:
    fifo_a = tmp_path / "pipe_a"
    fifo_b = tmp_path / "pipe_b"
    os.mkfifo(fifo_a)
    os.mkfifo(fifo_b)

    reg = tmp_path / "regular.txt"
    reg.write_text("hello\n", encoding="utf-8")

    # detect_file_attributes and TextDiffer must not open FIFOs
    assert detect_file_attributes(str(fifo_a)) == (False, "utf-8", "\n")
    info = TextDiffer.read_file_info(str(fifo_a))
    assert info.lines == []
    text_diff = TextDiffer().diff_files(str(fifo_a), str(reg))
    assert text_diff.total_left_lines == 0
    assert text_diff.total_right_lines == 1

    # BinaryDiffer must not hang on FIFO vs FIFO or FIFO vs regular file
    assert BinaryDiffer().file_hash(str(fifo_a)) == ""
    bin_same_pipes = BinaryDiffer().compare(str(fifo_a), str(fifo_b))
    assert bin_same_pipes.identical is False
    bin_mixed = BinaryDiffer().compare(str(fifo_a), str(reg))
    assert bin_mixed.identical is False

    # DirectoryDiffer must skip FIFOs inside compared directories
    left_dir = tmp_path / "left"
    right_dir = tmp_path / "right"
    left_dir.mkdir()
    right_dir.mkdir()
    os.mkfifo(left_dir / "pipe")
    os.mkfifo(right_dir / "pipe")
    (left_dir / "ok.txt").write_text("same\n", encoding="utf-8")
    (right_dir / "ok.txt").write_text("same\n", encoding="utf-8")

    dir_res = DirectoryDiffer().compare(str(left_dir), str(right_dir))
    names = [entry.name for entry in dir_res.entries]
    assert names == ["ok.txt"]
    assert dir_res.total_same == 1


def test_p1_06_differ_handles_broken_and_regular_symlinks(tmp_path: Path) -> None:
    target = tmp_path / "target.txt"
    target.write_text("alpha\nbeta\n", encoding="utf-8")
    valid_link = tmp_path / "valid_link.txt"
    valid_link.symlink_to(target)
    broken_link = tmp_path / "broken_link.txt"
    broken_link.symlink_to(tmp_path / "missing.txt")

    is_bin, enc, _ = detect_file_attributes(str(valid_link))
    assert is_bin is False
    assert enc == "utf-8"
    assert TextDiffer.read_file_info(str(valid_link)).lines == ["alpha", "beta"]

    assert detect_file_attributes(str(broken_link)) == (False, "utf-8", "\n")
    assert TextDiffer.read_file_info(str(broken_link)).lines == []
    assert BinaryDiffer().compare(str(broken_link), str(valid_link)).identical is False


# ---------------------------------------------------------------------------
# P1-07: UTF-16 BOM text classification in detect_file_attributes
# ---------------------------------------------------------------------------


def test_p1_07_utf16_le_and_be_bom_text_not_classified_binary(tmp_path: Path) -> None:
    le_file = tmp_path / "le.txt"
    le_file.write_bytes("Hello ATBCmder\nLine 2\n".encode("utf-16"))
    is_bin, enc, nl = detect_file_attributes(str(le_file))
    assert is_bin is False
    assert enc == "utf-16-le"
    assert nl == "\n"

    be_file = tmp_path / "be.txt"
    be_file.write_bytes(b"\xfe\xff" + "Hello\r\nATBCmder\r\n".encode("utf-16-be"))
    is_bin_be, enc_be, nl_be = detect_file_attributes(str(be_file))
    assert is_bin_be is False
    assert enc_be == "utf-16-be"
    assert nl_be == "\r\n"

    info = TextDiffer.read_file_info(str(le_file))
    assert info.is_binary is False
    assert len(info.lines) == 2


def test_p1_07_utf16_bom_with_binary_or_corrupt_payload_is_binary(tmp_path: Path) -> None:
    nul_payload = tmp_path / "fake_utf16_nul.bin"
    nul_payload.write_bytes(b"\xff\xfe\x00\x00\x01\x00\x02\x00")
    is_bin, enc, _ = detect_file_attributes(str(nul_payload))
    assert is_bin is True
    assert enc == "utf-16-le"

    odd_payload = tmp_path / "fake_utf16_odd.bin"
    odd_payload.write_bytes(b"\xff\xfeA\x00B")
    is_bin_odd, enc_odd, _ = detect_file_attributes(str(odd_payload))
    assert is_bin_odd is True
    assert enc_odd == "utf-16-le"


# ---------------------------------------------------------------------------
# P1-08: remember_external_app preserves internal and custom actions
# ---------------------------------------------------------------------------


def test_p1_08_remember_external_app_preserves_internal_and_custom_actions(tmp_path: Path) -> None:
    xml_file = tmp_path / "assoc.xml"
    with patch("atbcmder.core.file_associations.associations_file_path", return_value=xml_file):
        mgr = AssociationManager()
        py_assoc_before = next(a for a in mgr.list_associations() if a.pattern == "*.py")
        custom_act = FileAction(label="Custom Py Viewer", command="pyview %f", is_internal=False, mode="view")
        py_assoc_before.actions.append(custom_act)
        mgr.save()

        # Remembering an external viewer for .py must NOT overwrite cm_View, cm_Edit, or custom_act
        mgr.remember_external_app(".py", "VS Code", "/Applications/Visual Studio Code.app", mode="view")

        py_assoc = next(a for a in mgr.list_associations() if a.pattern == "*.py")
        commands = [a.command for a in py_assoc.actions]
        assert "cm_Edit" in commands
        assert "cm_View" in commands
        assert "pyview %f" in commands
        assert len(py_assoc.actions) == 5

        remembered_view = mgr.get_remembered_app("/tmp/script.py", mode="view")
        assert remembered_view is not None
        assert "VS Code" in remembered_view.label
        assert mgr.get_action_for_mode("/tmp/script.py", mode="edit").command == "cm_Edit"

        # Updating the external viewer replaces only the [external] view entry
        mgr.remember_external_app(".py", "Zed", "/Applications/Zed.app", mode="view")
        py_assoc_after = next(a for a in mgr.list_associations() if a.pattern == "*.py")
        assert len(py_assoc_after.actions) == 5
        assert mgr.get_remembered_app("/tmp/script.py", mode="view").label == "[external] View with Zed"
        assert "cm_View" in [a.command for a in py_assoc_after.actions]


def test_p1_08_remember_external_app_distinguishes_mode_even_if_app_name_contains_edit(tmp_path: Path) -> None:
    xml_file = tmp_path / "assoc.xml"
    with patch("atbcmder.core.file_associations.associations_file_path", return_value=xml_file):
        mgr = AssociationManager()
        mgr.remember_external_app(".txt", "TextEdit", "/Applications/TextEdit.app", mode="view")
        mgr.remember_external_app(".txt", "CotEditor", "/Applications/CotEditor.app", mode="edit")

        view_act = mgr.get_remembered_app("/tmp/readme.txt", mode="view")
        edit_act = mgr.get_remembered_app("/tmp/readme.txt", mode="edit")
        assert view_act is not None and "TextEdit" in view_act.label
        assert edit_act is not None and "CotEditor" in edit_act.label

        txt_assoc = next(a for a in mgr.list_associations() if a.pattern == "*.txt")
        labels = [a.label for a in txt_assoc.actions]
        assert "View" in labels
        assert "Edit" in labels


# ---------------------------------------------------------------------------
# P1-12: FileSystemModel.setData validation and state reset
# ---------------------------------------------------------------------------


def test_p1_12_setdata_rejects_invalid_names_and_resets_state(qtbot, tmp_path: Path) -> None:
    sub = tmp_path / "work"
    sub.mkdir()
    orig = sub / "中文文件.txt"
    orig.write_text("payload", encoding="utf-8")

    model = FileSystemModel()
    try:
        model.navigate_to(str(sub))
        qtbot.waitUntil(lambda: any(e.name == "中文文件.txt" for e in model.entries), timeout=5000)

        row = next(i for i, e in enumerate(model.entries) if e.name == "中文文件.txt")
        entry = model.entries[row]
        # Prime cached pinyin and color tag state
        _ = entry.pinyin_initials
        _ = entry.pinyin_full
        assert entry._pinyin is not None
        assert entry._pinyin_full is not None
        model._color_tag_cache[str(orig)] = ["Blue"]

        errors: list[str] = []
        model.model_error.connect(errors.append)
        for bad_name in ("sub/evil.txt", r"sub\evil.txt", ".", "..", "bad\x00name"):
            assert model.setData(model.index(row, 0), bad_name, Qt.ItemDataRole.EditRole) is False
            assert orig.exists()
            assert entry.name == "中文文件.txt"
        assert len(errors) == 5

        assert model.setData(model.index(row, 0), "", Qt.ItemDataRole.EditRole) is False
        assert model.setData(model.index(row, 0), "   ", Qt.ItemDataRole.EditRole) is False

        changes: list[tuple[int, int, int, int]] = []
        model.dataChanged.connect(
            lambda tl, br, _roles=None: changes.append((tl.row(), tl.column(), br.row(), br.column()))
        )

        new_name = ".新名称.md"
        assert model.setData(model.index(row, 0), new_name, Qt.ItemDataRole.EditRole) is True

        new_path = str(sub / new_name)
        assert not orig.exists()
        assert Path(new_path).exists()
        assert entry.name == new_name
        assert entry.path == new_path
        assert entry.is_hidden is True
        assert entry._pinyin is None
        assert entry._pinyin_full is None
        assert str(orig) not in model._color_tag_cache
        assert model._color_tag_cache.get(new_path) == ["Blue"]
        assert (row, 0, row, NUM_COLS - 1) in changes
    finally:
        model.shutdown()


# ---------------------------------------------------------------------------
# P1-15: expand_macros single-pass substitution
# ---------------------------------------------------------------------------


def test_p1_15_expand_macros_single_pass_prevents_cascading_expansion() -> None:
    out = expand_macros(
        "cmd %p | %t | %f | %d",
        active_panel_path="/tmp/src_%t_%f_%d",
        target_panel_path="/tmp/dst_%p_%f",
        selected_file_name="item_%p_%t.txt",
    )
    expected_d = os.path.join("/tmp/src_%t_%f_%d", "item_%p_%t.txt")
    assert out == f"cmd /tmp/src_%t_%f_%d | /tmp/dst_%p_%f | item_%p_%t.txt | {expected_d}"


# ---------------------------------------------------------------------------
# P1-16: SubtitleTrack.parse_srt / parse_vtt malformed cues
# ---------------------------------------------------------------------------


def test_p1_16_subtitle_parsers_tolerate_malformed_cues_without_index_error() -> None:
    srt = (
        "1\n"
        "00:00:01,000 --> \n"
        "Missing end timestamp\n\n"
        "2\n"
        "-->\n"
        "Missing both\n\n"
        "3\n"
        "00:00:02,000 --> 00:00:04,000\n"
        "Valid SRT cue\n"
    )
    srt_items = SubtitleTrack.parse_srt(srt)
    assert len(srt_items) == 1
    assert srt_items[0].text == "Valid SRT cue"

    vtt = (
        "WEBVTT\n\n"
        "00:01.000 -->   \n"
        "Broken VTT cue\n\n"
        "00:05.000 --> 00:07.500 align:start\n"
        "Valid VTT cue\n"
    )
    vtt_items = SubtitleTrack.parse_vtt(vtt)
    assert len(vtt_items) == 1
    assert vtt_items[0].text == "Valid VTT cue"


@pytest.mark.skipif(not hasattr(os, "mkfifo"), reason="os.mkfifo requires POSIX")
def test_p1_16_subtitle_from_file_skips_fifo(tmp_path: Path) -> None:
    fifo_sub = tmp_path / "stream.srt"
    os.mkfifo(fifo_sub)
    assert SubtitleTrack.from_file(str(fifo_sub)) is None


# ---------------------------------------------------------------------------
# P1-17: PlaybackHistoryManager uses configured directory and atomic save
# ---------------------------------------------------------------------------


def test_p1_17_playback_history_uses_resolve_config_directory_and_atomic_save(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    cfg_dir = tmp_path / "atb_cfg"
    cfg_dir.mkdir()
    monkeypatch.setenv("ATBCMDER_CONFIG_PATH", str(cfg_dir))

    mgr = PlaybackHistoryManager()
    assert Path(mgr.history_file) == cfg_dir / "video_history.json"

    video = tmp_path / "clip.mp4"
    video.write_bytes(b"0")
    mgr.save_position(str(video), 15000, 60000)

    saved = json.loads(Path(mgr.history_file).read_text(encoding="utf-8"))
    assert len(saved) == 1
    assert mgr.get_position(str(video)) == 15000

    # Corrupt JSON list on disk should recover to empty dict cleanly
    Path(mgr.history_file).write_text("[]", encoding="utf-8")
    mgr2 = PlaybackHistoryManager()
    assert mgr2.get_position(str(video)) is None


# ---------------------------------------------------------------------------
# P1-18: DeepScanWorker content search skips FIFOs
# ---------------------------------------------------------------------------


@pytest.mark.skipif(not hasattr(os, "mkfifo"), reason="os.mkfifo requires POSIX")
def test_p1_18_deep_scan_content_search_skips_fifos_and_fifo_symlinks(tmp_path: Path) -> None:
    fifo = tmp_path / "named_pipe.txt"
    os.mkfifo(fifo)
    fifo_link = tmp_path / "link_to_pipe.txt"
    fifo_link.symlink_to(fifo)
    match_file = tmp_path / "real.txt"
    match_file.write_text("contains NEEDLE here", encoding="utf-8")

    found: list[str] = []
    finished: list[tuple[int, bool]] = []
    worker = DeepScanWorker(str(tmp_path), pattern="*", content_text="NEEDLE")
    worker.file_found.connect(found.append)
    worker.finished_search.connect(lambda c, cancelled: finished.append((c, cancelled)))
    worker.run()

    assert found == [str(match_file)]
    assert finished == [(1, False)]


# ---------------------------------------------------------------------------
# P1-19: SpotlightSearchWorker cancel/Popen race guard
# ---------------------------------------------------------------------------


def test_p1_19_spotlight_cancel_before_and_during_popen(tmp_path: Path) -> None:
    # 1. Cancel before run() must never spawn subprocess.Popen
    worker_pre = SpotlightSearchWorker(str(tmp_path), pattern="*")
    worker_pre.cancel()
    finished_pre: list[tuple[int, bool]] = []
    worker_pre.finished_search.connect(lambda c, cancelled: finished_pre.append((c, cancelled)))

    with patch("sys.platform", "darwin"), \
         patch("atbcmder.platform.macos.build_mdfind_query", return_value=""), \
         patch("atbcmder.core.search_backends.subprocess.Popen") as mock_popen:
        worker_pre.run()
    mock_popen.assert_not_called()
    assert finished_pre == [(0, True)]

    # 2. Cancel arriving concurrently while Popen() is starting must terminate the spawned process
    worker_race = SpotlightSearchWorker(str(tmp_path), pattern="*")
    finished_race: list[tuple[int, bool]] = []
    worker_race.finished_search.connect(lambda c, cancelled: finished_race.append((c, cancelled)))

    fake_proc = MagicMock()
    fake_proc.poll.return_value = None
    fake_proc.stdout = iter([str(tmp_path / "a.txt") + "\n"])

    def racing_popen(*args, **kwargs):
        # Simulate another thread calling cancel() before self._process is assigned
        t = threading.Thread(target=worker_race.cancel)
        t.start()
        t.join()
        return fake_proc

    with patch("sys.platform", "darwin"), \
         patch("atbcmder.platform.macos.build_mdfind_query", return_value=""), \
         patch("atbcmder.core.search_backends.subprocess.Popen", side_effect=racing_popen):
        worker_race.run()

    fake_proc.terminate.assert_called_once()
    assert finished_race == [(0, True)]


# ---------------------------------------------------------------------------
# P1-21: SemanticTemplateCatalog.complete ignores disabled/unknown commands
# ---------------------------------------------------------------------------


def test_p1_21_semantic_catalog_complete_ignores_disabled_and_unknown_examples(tmp_path: Path) -> None:
    user_path = tmp_path / "semantic-command-templates.xml"
    user_path.write_text(
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        '<SemanticCommandTemplates SchemaVersion="1" BaseVersion="1.0">\n'
        '  <DisabledCommands><Command Id="selection.replace"/></DisabledCommands>\n'
        "</SemanticCommandTemplates>\n",
        encoding="utf-8",
    )
    catalog = SemanticTemplateCatalog(user_path=user_path, watch=False)
    # Inject an orphan example whose action_id does not exist in definitions
    catalog.examples = catalog.examples + (
        _ExampleEntry(
            action_id="nonexistent.action",
            locale="en",
            text="ghost command example",
            summary="Ghost",
            normalized_text="ghost command example",
        ),
    )

    assert catalog.action_for_text("select all files") != "selection.replace"
    assert all(
        cmd != "/select all files"
        for cmd, _ in catalog.help_entries("en")
    )

    ghost_candidates = catalog.complete("ghost command", "en")
    assert all(c.action_id != "nonexistent.action" for c in ghost_candidates)

    sel_candidates = catalog.complete("select files larger than 1MB", "en")
    assert all(c.action_id != "selection.replace" for c in sel_candidates)


# ---------------------------------------------------------------------------
# P1-26: ToolbarManager nested None serialization & "None" coercion
# ---------------------------------------------------------------------------


def test_p1_26_toolbar_nested_children_strip_none_and_coerce_legacy_none_strings() -> None:
    cfg = Config()
    mgr = ToolbarManager()
    nested = ToolbarItem(
        item_type="menu",
        tooltip="Outer",
        children=[
            ToolbarItem(
                item_type="menu",
                tooltip="Inner",
                children=[ToolbarItem(item_type="button", command_id="cm_Copy", icon_name="edit-copy")],
            )
        ],
    )
    mgr.add_toolbar(ToolbarDef(name="custom_nested", visible=True, items=[nested]))

    # Check raw saved structure has no None values at any nesting depth
    saved_toolbars = cfg.get("ui", "toolbars")
    custom_raw = next(tb for tb in saved_toolbars if tb["name"] == "custom_nested")
    inner_raw = custom_raw["items"][0]["children"][0]
    leaf_raw = inner_raw["children"][0]
    assert "icon_path" not in inner_raw
    assert "command_id" not in inner_raw
    assert "icon_path" not in leaf_raw
    assert "label_override" not in leaf_raw
    assert "tooltip" not in leaf_raw

    # Round-trip through XML on disk must NOT turn None into literal "None"
    cfg.save()
    Config._instance = None
    cfg2 = Config()
    cfg2.load()
    mgr2 = ToolbarManager()
    reloaded_tb = mgr2.get_toolbar("custom_nested")
    assert reloaded_tb is not None
    reloaded_leaf = reloaded_tb.items[0].children[0].children[0]
    assert reloaded_leaf.icon_path is None
    assert reloaded_leaf.label_override is None
    assert reloaded_leaf.tooltip is None

    # Legacy serialized literal "None" strings are coerced back to None
    legacy_item = ToolbarItem(
        item_type="menu",
        tooltip="None",
        children=[
            {
                "item_type": "button",
                "command_id": "cm_Copy",
                "icon_path": "None",
                "label_override": "None",
                "tooltip": "None",
            }
        ],
    )
    assert legacy_item.tooltip is None
    assert legacy_item.children[0].icon_path is None
    assert legacy_item.children[0].label_override is None
    assert legacy_item.children[0].tooltip is None


# ---------------------------------------------------------------------------
# P1-31: _open_terminal_linux passes separate argv elements to -e
# ---------------------------------------------------------------------------


def test_p1_31_open_terminal_linux_passes_separate_bash_argv() -> None:
    with patch("sys.platform", "linux"), patch("subprocess.Popen") as mock_popen:
        ok = open_terminal_and_run("ls -la", "/tmp/dir with spaces", "kitty")
    assert ok is True
    args = mock_popen.call_args[0][0]
    assert args == [
        "kitty",
        "bash",
        "-c",
        'cd \'/tmp/dir with spaces\' && ls -la; exec "${SHELL:-/bin/bash}"',
    ]
    assert mock_popen.call_args.kwargs["cwd"] == "/tmp/dir with spaces"

    with patch("subprocess.Popen") as mock_popen2:
        assert _open_terminal_linux("echo hi", "", "xterm") is True
    assert mock_popen2.call_args[0][0] == [
        "xterm",
        "-e",
        "bash",
        "-c",
        'echo hi; exec "${SHELL:-/bin/bash}"',
    ]
