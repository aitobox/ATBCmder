"""Unit & UI tests for MediaPanel A-B loop, embedded tracks, ASS/SSA subtitles, delay offset, true FPS, and MediaInfo."""
from __future__ import annotations

from pathlib import Path
from unittest.mock import MagicMock

import pytest
from PySide6.QtCore import QLocale, QSize, Qt
from PySide6.QtGui import QGuiApplication, QKeyEvent
from PySide6.QtMultimedia import QMediaMetaData, QMediaPlayer
from pytestqt.qtbot import QtBot

from atbcmder.core.media_helpers import (
    SubtitleTrack,
    find_subtitles_for_video,
    parse_ass_timestamp_ms,
)
from atbcmder.ui.universal_viewer.media_info_dialog import MediaInfoDialog, collect_media_info
from atbcmder.ui.universal_viewer.media_panel import MediaPanel


# ---------------------------------------------------------------------------
# 1. A-B Loop markers ([ / ] / \)
# ---------------------------------------------------------------------------


def test_ab_loop_set_wrap_clear_and_reset_on_load(
    qtbot: QtBot, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    vid = tmp_path / "clip.mp4"
    vid.write_bytes(b"video")

    panel = MediaPanel()
    qtbot.addWidget(panel)
    panel.load(str(vid))

    seeks: list[int] = []
    pos_holder = [10_000]
    monkeypatch.setattr(panel.player, "position", lambda: pos_holder[0])
    monkeypatch.setattr(panel.player, "duration", lambda: 60_000)
    monkeypatch.setattr(panel.player, "setPosition", lambda p: seeks.append(p))

    # Press '[' at 10s -> Point A set
    assert panel.handle_key_event(QKeyEvent(QEvent_KeyPress := QKeyEvent.Type.KeyPress, Qt.Key.Key_BracketLeft, Qt.KeyboardModifier.NoModifier))
    assert panel.ab_loop_a_ms == 10_000
    assert panel.ab_loop_active is False
    assert "A:00:10" in panel.osd_controls.btn_ab_loop.text()

    # Point B <= A is rejected cleanly
    pos_holder[0] = 8_000
    assert panel.handle_key_event(QKeyEvent(QEvent_KeyPress, Qt.Key.Key_BracketRight, Qt.KeyboardModifier.NoModifier))
    assert panel.ab_loop_b_ms is None
    assert panel.ab_loop_active is False

    # Press ']' at 25s -> A-B loop activates
    pos_holder[0] = 25_000
    assert panel.handle_key_event(QKeyEvent(QEvent_KeyPress, Qt.Key.Key_BracketRight, Qt.KeyboardModifier.NoModifier))
    assert panel.ab_loop_b_ms == 25_000
    assert panel.ab_loop_active is True
    assert "00:10-00:25" in panel.osd_controls.btn_ab_loop.text()

    # Position < B does not seek; position >= B wraps back to A
    panel._on_position_changed(20_000)
    assert seeks == []
    panel._on_position_changed(25_100)
    assert seeks == [10_000]

    # Press '\' clears A-B loop
    assert panel.handle_key_event(QKeyEvent(QEvent_KeyPress, Qt.Key.Key_Backslash, Qt.KeyboardModifier.NoModifier))
    assert panel.ab_loop_a_ms is None
    assert panel.ab_loop_b_ms is None
    assert panel.ab_loop_active is False
    assert panel.osd_controls.btn_ab_loop.text() == "A-B"

    # Reload resets A-B loop
    panel.set_ab_loop_a(5_000)
    panel.set_ab_loop_b(15_000)
    assert panel.ab_loop_active is True
    panel.load(str(vid))
    assert panel.ab_loop_active is False
    panel.cleanup()


# ---------------------------------------------------------------------------
# 2. Embedded Audio & Subtitle track selectors
# ---------------------------------------------------------------------------


def test_embedded_audio_and_subtitle_track_selectors(
    qtbot: QtBot, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    vid = tmp_path / "movie.mkv"
    vid.write_bytes(b"mkv")

    a0 = QMediaMetaData()
    a0.insert(QMediaMetaData.Key.Title, "Japanese 5.1")
    a0.insert(QMediaMetaData.Key.Language, QLocale.Language.Japanese)
    a1 = QMediaMetaData()
    a1.insert(QMediaMetaData.Key.Title, "English Stereo")
    a1.insert(QMediaMetaData.Key.Language, QLocale.Language.English)

    s0 = QMediaMetaData()
    s0.insert(QMediaMetaData.Key.Title, "Chinese")
    s0.insert(QMediaMetaData.Key.Language, QLocale.Language.Chinese)

    panel = MediaPanel()
    qtbot.addWidget(panel)
    panel.load(str(vid))

    active_audio = [0]
    active_sub = [-1]
    monkeypatch.setattr(panel.player, "audioTracks", lambda: [a0, a1])
    monkeypatch.setattr(panel.player, "activeAudioTrack", lambda: active_audio[0])
    monkeypatch.setattr(panel.player, "setActiveAudioTrack", lambda i: active_audio.__setitem__(0, i))
    monkeypatch.setattr(panel.player, "subtitleTracks", lambda: [s0])
    monkeypatch.setattr(panel.player, "activeSubtitleTrack", lambda: active_sub[0])
    monkeypatch.setattr(panel.player, "setActiveSubtitleTrack", lambda i: active_sub.__setitem__(0, i))

    panel._refresh_embedded_tracks()

    audio_actions = [a.text() for a in panel.osd_controls.audio_tracks_menu.actions()]
    assert any("Japanese 5.1" in t for t in audio_actions)
    assert any("English Stereo" in t for t in audio_actions)

    sub_actions = [a.text() for a in panel.osd_controls.subtitles_menu.actions()]
    assert any("Chinese" in t for t in sub_actions)

    panel.select_audio_track(1)
    assert active_audio[0] == 1

    panel.select_embedded_subtitle_track(0)
    assert active_sub[0] == 0
    assert panel.active_embedded_subtitle_index == 0

    # Selecting Off (-1) disables embedded subtitles too
    panel.select_subtitle_track(-1)
    assert active_sub[0] == -1
    assert panel.active_embedded_subtitle_index == -1
    panel.cleanup()


# ---------------------------------------------------------------------------
# 3. .ass / .ssa subtitle parsing + G / H +/-100ms timing offset
# ---------------------------------------------------------------------------


def test_ass_ssa_parser_and_auto_discovery(tmp_path: Path) -> None:
    assert parse_ass_timestamp_ms("0:01:23.45") == 83_450
    assert parse_ass_timestamp_ms("1:00:00.00") == 3_600_000
    assert parse_ass_timestamp_ms("bad") is None

    ass_content = """[Script Info]
Title: Test ASS
ScriptType: v4.00+

[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
Dialogue: 0,0:00:01.00,0:00:04.50,Default,,0,0,0,,{\\an8\\pos(320,50)}Hello, {\\i1}ASS{\\i0} world!\\NSecond line
Dialogue: 0,0:00:05.00,0:00:07.25,Default,,0,0,0,,{\\p1}m 0 0 l 100 0 100 100{\\p0}
Dialogue: 0,0:00:08.00,0:00:10.00,Default,,0,0,0,,Line with\\hhard space\\nand break
"""
    vid = tmp_path / "anime.mkv"
    ass_file = tmp_path / "anime.zh.ass"
    vid.write_bytes(b"v")
    ass_file.write_text(ass_content, encoding="utf-8")

    found = find_subtitles_for_video(str(vid))
    assert str(ass_file) in found

    track = SubtitleTrack.from_file(str(ass_file))
    assert track is not None
    assert len(track) == 2  # Drawing line skipped
    assert track.get_text_at(2_000) == "Hello, ASS world!\nSecond line"
    assert track.get_text_at(6_000) is None
    assert track.get_text_at(9_000) == "Line with hard space\nand break"


def test_subtitle_delay_g_h_offset_and_reset(
    qtbot: QtBot, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    vid = tmp_path / "ep.mp4"
    srt = tmp_path / "ep.srt"
    vid.write_bytes(b"v")
    srt.write_text("1\n00:00:02,000 --> 00:00:04,000\nTimed Line\n", encoding="utf-8")

    panel = MediaPanel()
    qtbot.addWidget(panel)
    panel.load(str(vid))
    monkeypatch.setattr(panel.player, "position", lambda: 2_050)

    panel._on_position_changed(2_050)
    assert panel.video_container.subtitle_overlay._text == "Timed Line"

    # Press H (+100ms delay -> cue now starts at 2100ms, so 2050ms is blank!)
    assert panel.handle_key_event(QKeyEvent(QKeyEvent.Type.KeyPress, Qt.Key.Key_H, Qt.KeyboardModifier.NoModifier))
    assert panel.subtitle_delay_ms == 100
    assert panel.video_container.subtitle_overlay._text == ""

    # At 2150ms, cue appears
    panel._on_position_changed(2_150)
    assert panel.video_container.subtitle_overlay._text == "Timed Line"

    # Press G twice (-200ms -> net -100ms, cue starts at 1900ms)
    panel.handle_key_event(QKeyEvent(QKeyEvent.Type.KeyPress, Qt.Key.Key_G, Qt.KeyboardModifier.NoModifier))
    panel.handle_key_event(QKeyEvent(QKeyEvent.Type.KeyPress, Qt.Key.Key_G, Qt.KeyboardModifier.NoModifier))
    assert panel.subtitle_delay_ms == -100
    panel._on_position_changed(1_950)
    assert panel.video_container.subtitle_overlay._text == "Timed Line"

    # Shift+G resets delay to 0 ms
    panel.handle_key_event(QKeyEvent(QKeyEvent.Type.KeyPress, Qt.Key.Key_G, Qt.KeyboardModifier.ShiftModifier))
    assert panel.subtitle_delay_ms == 0
    panel.cleanup()


# ---------------------------------------------------------------------------
# 4. True-FPS Frame Step
# ---------------------------------------------------------------------------


def test_true_fps_frame_step_and_fallback(
    qtbot: QtBot, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    vid = tmp_path / "fps.mp4"
    vid.write_bytes(b"v")

    panel = MediaPanel()
    qtbot.addWidget(panel)
    panel.load(str(vid))

    meta = QMediaMetaData()
    monkeypatch.setattr(panel.player, "metaData", lambda: meta)
    monkeypatch.setattr(panel.player, "duration", lambda: 60_000)
    pos = [1_000]
    monkeypatch.setattr(panel.player, "position", lambda: pos[0])
    monkeypatch.setattr(panel.player, "setPosition", lambda p: pos.__setitem__(0, p))

    # No FPS metadata -> 33 ms fallback (~30 fps)
    assert panel.frame_step_ms() == 33
    panel.step_frame(forward=True)
    assert pos[0] == 1_033

    # 24 fps -> 42 ms
    meta.insert(QMediaMetaData.Key.VideoFrameRate, 24.0)
    assert panel.frame_step_ms() == 42
    panel.step_frame(forward=True)
    assert pos[0] == 1_075
    panel.step_frame(forward=False)
    assert pos[0] == 1_033

    # 60 fps -> 17 ms
    meta.insert(QMediaMetaData.Key.VideoFrameRate, 60.0)
    assert panel.frame_step_ms() == 17
    panel.cleanup()


# ---------------------------------------------------------------------------
# 5. Media Info Dialog
# ---------------------------------------------------------------------------


def test_media_info_dialog_collects_and_copies_metadata(
    qtbot: QtBot, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    vid = tmp_path / "sample.mp4"
    vid.write_bytes(b"0" * 2048)

    meta = QMediaMetaData()
    meta.insert(QMediaMetaData.Key.VideoCodec, "H.264")
    meta.insert(QMediaMetaData.Key.Resolution, QSize(1920, 1080))
    meta.insert(QMediaMetaData.Key.VideoFrameRate, 23.976)
    meta.insert(QMediaMetaData.Key.VideoBitRate, 5_000_000)
    meta.insert(QMediaMetaData.Key.AudioCodec, "AAC")
    meta.insert(QMediaMetaData.Key.AudioBitRate, 192_000)

    a_track = QMediaMetaData()
    a_track.insert(QMediaMetaData.Key.Title, "English")

    fake_player = MagicMock(spec=QMediaPlayer)
    fake_player.metaData.return_value = meta
    fake_player.duration.return_value = 125_000
    fake_player.audioTracks.return_value = [a_track]
    fake_player.activeAudioTrack.return_value = 0
    fake_player.subtitleTracks.return_value = []
    fake_player.activeSubtitleTrack.return_value = -1

    sections = collect_media_info(str(vid), fake_player, external_subtitles=[str(tmp_path / "sample.srt")])
    flat = {k: v for _sec, rows in sections for k, v in rows}
    assert any("1920 × 1080" in v for v in flat.values())
    assert any("23.976 fps" in v for v in flat.values())
    assert any("5.00 Mbps" in v for v in flat.values())
    assert any("192 kbps" in v for v in flat.values())
    assert any("02:05" in v for v in flat.values())
    assert any("sample.srt" in v for v in flat.values())

    dlg = MediaInfoDialog(sections)
    qtbot.addWidget(dlg)
    assert dlg.table.rowCount() >= len(flat)
    dlg._copy_all()
    cb = QGuiApplication.clipboard()
    assert cb is not None and "1920 × 1080" in cb.text()
    dlg.close()
