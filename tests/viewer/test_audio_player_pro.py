"""Unit & UI tests for AudioPlayerDialog visualizer, synced lyrics, drag-and-drop, and M3U/M3U8 playlists."""
from __future__ import annotations

import math
import struct
import wave
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest
from PySide6.QtCore import QMimeData, QPointF, Qt, QThreadPool, QUrl
from PySide6.QtGui import QDropEvent
from PySide6.QtMultimedia import QMediaPlayer
from PySide6.QtWidgets import QApplication
from pytestqt.qtbot import QtBot

from atbcmder.ui.audio_lyrics import (
    LyricsPanelWidget,
    active_line_index,
    extract_embedded_lyrics,
    load_lyrics_for_track,
    parse_lrc,
)
from atbcmder.ui.audio_playlist_io import (
    PlaylistEntry,
    collect_audio_files_from_paths,
    parse_m3u,
    write_m3u8,
)
from atbcmder.ui.audio_player_dialog import AudioPlayerDialog
from atbcmder.ui.audio_visualizer import AudioVisualizerWidget, extract_wav_envelope


def _write_test_wav(path: Path, *, duration_s: float = 0.2, freq: float = 440.0) -> str:
    rate = 8000
    n_frames = int(rate * duration_s)
    samples = [
        int(20000 * math.sin(2.0 * math.pi * freq * i / rate))
        for i in range(n_frames)
    ]
    with wave.open(str(path), "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(rate)
        wf.writeframes(struct.pack(f"<{n_frames}h", *samples))
    return str(path)


@pytest.fixture(autouse=True)
def _mock_audio_play(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(QMediaPlayer, "play", lambda self: None)


# ---------------------------------------------------------------------------
# 1. Waveform / Spectrum Visualizer
# ---------------------------------------------------------------------------


def test_visualizer_wav_envelope_and_spectrum_animation(qtbot: QtBot, tmp_path: Path) -> None:
    wav_path = _write_test_wav(tmp_path / "tone.wav")
    env = extract_wav_envelope(wav_path, num_bars=24)
    assert env is not None and len(env) == 24
    assert max(env) == pytest.approx(1.0)
    assert all(0.0 <= v <= 1.0 for v in env)

    vis = AudioVisualizerWidget(bar_count=24)
    qtbot.addWidget(vis)
    vis.resize(300, 62)

    # Non-WAV uses animated spectrum bars when playing
    vis.set_track(str(tmp_path / "song.mp3"))
    assert vis.has_waveform is False
    vis.set_playing(True)
    assert vis._timer.isActive()
    vis.set_progress(15_000, 120_000)
    vis._tick()
    vis.grab()  # Verify paintEvent runs cleanly offscreen
    vis.set_playing(False)
    assert not vis._timer.isActive()

    # WAV loads envelope asynchronously
    vis.set_track(wav_path)
    QThreadPool.globalInstance().waitForDone(2000)
    QApplication.processEvents()
    assert vis.has_waveform is True
    vis.set_progress(100, 200)
    vis.grab()

    vis.cleanup()
    assert not vis._timer.isActive()


# ---------------------------------------------------------------------------
# 2. Synced .lrc & embedded ID3 USLT / Vorbis / MP4 lyrics
# ---------------------------------------------------------------------------


def test_lrc_parsing_multitag_offset_and_seek(qtbot: QtBot, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    lrc_text = """[ti:Demo Song]
[ar:Tester]
[offset:500]
[00:01.00]First line
[00:05.00][00:15.250]Chorus line
[00:10.50]Second verse
"""
    doc = parse_lrc(lrc_text)
    assert doc.synced is True
    # 4 entries sorted by timestamp (offset +500ms applied)
    assert [line.timestamp_ms for line in doc.lines] == [1500, 5500, 11000, 15750]
    assert doc.lines[1].text == "Chorus line"
    assert doc.lines[3].text == "Chorus line"

    assert active_line_index(doc, 1000) == -1
    assert active_line_index(doc, 1500) == 0
    assert active_line_index(doc, 7000) == 1
    assert active_line_index(doc, 20000) == 3

    # End-to-end with AudioPlayerDialog
    mp3 = tmp_path / "demo.mp3"
    lrc = tmp_path / "demo.lrc"
    mp3.write_bytes(b"ID3")
    lrc.write_text("[00:02.00]Line One\n[00:08.00]Line Two\n", encoding="utf-8")

    dlg = AudioPlayerDialog([str(mp3)], 0)
    qtbot.addWidget(dlg)
    assert dlg.lyrics_panel.isHidden()
    dlg.lyrics_btn.setChecked(True)
    assert not dlg.lyrics_panel.isHidden()
    assert dlg.lyrics_panel.list_widget.count() == 2

    dlg._on_position_changed(9_000)
    assert dlg.lyrics_panel.active_index == 1

    # Clicking first lyric line seeks player to 2000 ms
    seeks: list[int] = []
    monkeypatch.setattr(dlg.player, "setPosition", lambda pos: seeks.append(pos))
    item0 = dlg.lyrics_panel.list_widget.item(0)
    dlg.lyrics_panel.list_widget.itemClicked.emit(item0)
    assert seeks == [2000]
    dlg.cleanup()
    dlg.close()


def test_embedded_uslt_and_vorbis_lyrics_extraction(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    audio = tmp_path / "tagged.mp3"
    audio.write_bytes(b"ID3")

    fake_file = SimpleNamespace(tags={"USLT::eng": SimpleNamespace(text="Hello from USLT\nSecond line")})
    monkeypatch.setattr("atbcmder.ui.audio_lyrics.MUTAGEN_AVAILABLE", True)
    monkeypatch.setattr("atbcmder.ui.audio_lyrics.mutagen", SimpleNamespace(File=lambda p: fake_file), raising=False)

    raw = extract_embedded_lyrics(str(audio))
    assert raw == "Hello from USLT\nSecond line"
    doc = load_lyrics_for_track(str(audio))
    assert doc is not None and doc.synced is False
    assert [ln.text for ln in doc.lines] == ["Hello from USLT", "Second line"]


# ---------------------------------------------------------------------------
# 3. Drag-and-Drop file & folder enqueue
# ---------------------------------------------------------------------------


def test_drag_and_drop_enqueues_eligible_audio_without_interrupting(
    qtbot: QtBot, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    t1 = tmp_path / "one.mp3"
    t2 = tmp_path / "two.flac"
    folder = tmp_path / "album"
    folder.mkdir()
    t3 = folder / "three.wav"
    ignored = folder / "cover.png"
    for p in (t1, t2, t3, ignored):
        p.write_bytes(b"data")

    collected = collect_audio_files_from_paths([str(t2), str(folder)])
    assert collected == [str(t2), str(t3)]

    dlg = AudioPlayerDialog([str(t1)], 0)
    qtbot.addWidget(dlg)
    monkeypatch.setattr(dlg.player, "playbackState", lambda: QMediaPlayer.PlaybackState.PlayingState)

    changed: list[str] = []
    dlg.track_changed.connect(changed.append)

    mime = QMimeData()
    mime.setUrls([QUrl.fromLocalFile(str(t2)), QUrl.fromLocalFile(str(folder))])
    drop_ev = QDropEvent(
        QPointF(10, 10),
        Qt.DropAction.CopyAction,
        mime,
        Qt.MouseButton.LeftButton,
        Qt.KeyboardModifier.NoModifier,
    )
    dlg.dropEvent(drop_ev)

    assert changed == []  # Current playback untouched
    assert dlg.filepaths == [str(t1), str(t2), str(t3)]
    assert dlg.playlist_widget.count() == 3
    dlg.cleanup()
    dlg.close()


# ---------------------------------------------------------------------------
# 4. .m3u / .m3u8 Playlist Import & Export Round-Trip
# ---------------------------------------------------------------------------


def test_m3u8_import_export_round_trip(qtbot: QtBot, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    music_dir = tmp_path / "music"
    music_dir.mkdir()
    a = music_dir / "track_a.mp3"
    b = music_dir / "track_b.ogg"
    a.write_bytes(b"a")
    b.write_bytes(b"b")

    # Relative paths & #EXTINF metadata parsing
    m3u_in = tmp_path / "mix.m3u"
    m3u_in.write_text(
        "#EXTM3U\n"
        "#EXTINF:215,Artist A - Track A\n"
        "music/track_a.mp3\n"
        "#EXTINF:180,Track B\n"
        f"{QUrl.fromLocalFile(str(b)).toString()}\n",
        encoding="utf-8",
    )

    entries = parse_m3u(str(m3u_in))
    assert len(entries) == 2
    assert entries[0] == PlaylistEntry(path=str(a), title="Artist A - Track A", duration_sec=215)
    assert entries[1] == PlaylistEntry(path=str(b), title="Track B", duration_sec=180)

    # Export via AudioPlayerDialog and re-import
    dlg = AudioPlayerDialog([str(a)], 0)
    qtbot.addWidget(dlg)
    monkeypatch.setattr(dlg.player, "playbackState", lambda: QMediaPlayer.PlaybackState.PlayingState)

    loaded = dlg.load_playlist_file(str(m3u_in))
    assert loaded == 2
    assert dlg.filepaths == [str(a), str(b)]

    out_m3u8 = tmp_path / "exported.m3u8"
    assert dlg.save_playlist_file(str(out_m3u8)) is True
    raw_out = out_m3u8.read_text(encoding="utf-8")
    assert raw_out.startswith("#EXTM3U\n")
    assert "#EXTINF:" in raw_out

    reloaded = parse_m3u(str(out_m3u8))
    assert [e.path for e in reloaded] == [str(a), str(b)]
    dlg.cleanup()
    dlg.close()
