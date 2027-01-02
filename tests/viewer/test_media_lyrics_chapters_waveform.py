"""Media player: chapters, lyrics, loudness curve, pictures above the progress bar, codec facts."""
from __future__ import annotations

import gc
import math
import struct
import threading
import wave
import weakref
from pathlib import Path

import pytest
from PySide6.QtCore import QCoreApplication, QEvent, QPointF, Qt
from PySide6.QtGui import QImage
from PySide6.QtMultimedia import QMediaPlayer, QVideoFrameFormat
from PySide6.QtWidgets import QBoxLayout

from atbcmder.core.media_chapters import Chapter, chapter_index_at, read_chapters
from atbcmder.ui.universal_viewer import audio_waveform, media_panel, seek_preview
from atbcmder.ui.universal_viewer.audio_waveform import Waveform, WaveformBar, read_waveform
from atbcmder.ui.universal_viewer.media_info_dialog import collect_media_info
from atbcmder.ui.universal_viewer.media_panel import MediaPanel
from atbcmder.ui.universal_viewer.panel_job import JobCancelled, JobContext
from atbcmder.ui.universal_viewer.video_frames import hardware_decoding
from atbcmder.ui.universal_viewer.video_osd_overlay import VideoOsdControls

TITLES = [(0, "Opening"), (20_000, "Über die Brücke"), (45_500, "")]


# -- files -----------------------------------------------------------------

def _box(kind: bytes, *parts: bytes) -> bytes:
    body = b"".join(parts)
    return struct.pack(">I4s", 8 + len(body), kind) + body


def _nero() -> bytes:
    entries = b"".join(
        struct.pack(">QB", start * 10_000, len(title.encode())) + title.encode() for start, title in TITLES)
    return _box(b"udta", _box(b"chpl", b"\1\0\0\0\0\0\0\0", bytes([len(TITLES)]), entries))


def _table(kind: bytes, *numbers: int) -> bytes:
    return _box(kind, bytes(4), struct.pack(f">{len(numbers)}I", *numbers))


def _mp4_with_track(handler: bytes = b"text") -> bytes:
    """A chapter track whose samples lie in two chunks at the start of the file."""
    samples = [struct.pack(">H", len(title.encode())) + title.encode() for _start, title in TITLES]
    media = _box(b"mdat", *samples)
    first = 8
    sizes = [len(sample) for sample in samples]
    track = _box(
        b"trak", _box(b"tkhd", bytes(12), struct.pack(">I", 2), bytes(68)),
        _box(b"mdia", _box(b"mdhd", bytes(12), struct.pack(">II", 1000, 60_000), bytes(4)),
             _box(b"hdlr", bytes(8), handler, bytes(12)),
             _box(b"minf", _box(
                 b"stbl", _table(b"stts", 3, 1, 20_000, 1, 25_500, 1, 14_500), _table(b"stsz", 0, 3, *sizes),
                 _table(b"stsc", 2, 1, 2, 1, 2, 1, 1), _table(b"stco", 2, first, first + sizes[0] + sizes[1])))))
    film = _box(b"trak", _box(b"tkhd", bytes(12), struct.pack(">I", 1), bytes(68)),
                _box(b"tref", _table(b"chap")[:8] + struct.pack(">I", 2)))
    film = film.replace(_box(b"tref", _table(b"chap")[:8] + struct.pack(">I", 2)),
                        _box(b"tref", _box(b"chap", struct.pack(">I", 2))))
    return media + _box(b"moov", film, track)


def _element(number: int, *parts: bytes) -> bytes:
    body = b"".join(parts)
    name = number.to_bytes((number.bit_length() + 7) // 8, "big")
    return name + (len(body) | 1 << 56).to_bytes(8, "big") + body


def _number(element: int, value: int) -> bytes:
    return _element(element, value.to_bytes(8, "big"))


def _matroska(*, at_end: bool) -> bytes:
    atoms = [_element(0xB6, _number(0x91, start * 1_000_000), _element(0x80, _element(0x85, title.encode())))
             for start, title in TITLES]
    hidden = _element(0xB6, _number(0x91, 5), _number(0x98, 1))
    other_cut = _element(0x45B9, _element(0xB6, _number(0x91, 7)))
    chapters = _element(0x1043A770, _element(0x45B9, *atoms, hidden), other_cut)
    cluster = _element(0x1F43B675, bytes(5000))

    def seek_head(position: int) -> bytes:
        return _element(0x114D9B74, _element(0x4DBB, _element(0x53AB, bytes.fromhex("1043A770")),
                                             _number(0x53AC, position)))

    head = seek_head(len(seek_head(0)) + len(cluster))
    body = head + cluster + chapters if at_end else chapters + cluster
    return _element(0x1A45DFA3, bytes(4)) + _element(0x18538067, body)


def _write_wav(path: Path, seconds: float = 4.0, channels: int = 2) -> str:
    """Silence in the first half, a tone in the second."""
    rate = 22_050
    frames = bytearray()
    for index in range(int(rate * seconds)):
        loud = index >= rate * seconds / 2
        value = int(20_000 * math.sin(index * 0.13)) if loud else 0
        frames += struct.pack("<h", value) * channels
    with wave.open(str(path), "wb") as file:
        file.setnchannels(channels)
        file.setsampwidth(2)
        file.setframerate(rate)
        file.writeframes(bytes(frames))
    return str(path)


class _SilentPlayer(QMediaPlayer):
    """Never opens a sound device, which machines that run tests may not have."""

    def setAudioOutput(self, output: object) -> None:
        pass

    def audioOutput(self) -> object:
        return self


@pytest.fixture
def panel(qtbot, monkeypatch: pytest.MonkeyPatch) -> MediaPanel:
    monkeypatch.setattr(media_panel, "QMediaPlayer", _SilentPlayer)
    monkeypatch.setattr(MediaPanel, "WAVEFORM_DELAY_MS", 0)
    audio_waveform._cache.clear()
    result = MediaPanel()
    qtbot.addWidget(result)
    result.resize(800, 500)
    result.show()
    yield result
    result.cleanup()


# -- chapters ---------------------------------------------------------------

@pytest.mark.parametrize(("name", "data"), [
    ("nero.mp4", _box(b"ftyp", b"isom") + _box(b"moov", _nero())),
    ("track.mov", _mp4_with_track()),
    ("front.mkv", _matroska(at_end=False)),
    ("end.webm", _matroska(at_end=True)),
])
def test_chapters_are_read(tmp_path: Path, name: str, data: bytes) -> None:
    (tmp_path / name).write_bytes(data)
    assert read_chapters(str(tmp_path / name)) == [Chapter(start, title) for start, title in TITLES]


@pytest.mark.parametrize(("name", "data"), [
    ("pictures.mp4", _mp4_with_track(b"vide")), ("empty.mp4", b""), ("noise.mkv", bytes(range(256)) * 9),
    ("cut.mp4", (_box(b"ftyp", b"isom") + _box(b"moov", _nero()))[:60]), ("cut.mkv", _matroska(at_end=True)[:90]),
    ("plain.mp3", b"ID3")])
def test_files_without_usable_chapters(tmp_path: Path, name: str, data: bytes) -> None:
    (tmp_path / name).write_bytes(data)
    assert isinstance(read_chapters(str(tmp_path / name)), list)
    assert not [chapter for chapter in read_chapters(str(tmp_path / name)) if chapter.start_ms > 45_500]
    assert read_chapters(str(tmp_path / "missing.mp4")) == []


def test_chapter_at_a_position() -> None:
    chapters = [Chapter(1000), Chapter(5000)]
    assert [chapter_index_at(chapters, at) for at in (0, 1000, 4999, 9000)] == [-1, 0, 0, 1]


def test_chapter_menu_jumps_and_follows_the_playback(panel: MediaPanel, monkeypatch: pytest.MonkeyPatch) -> None:
    osd = panel.osd_controls
    assert osd.btn_chapters.isHidden()
    panel._show_chapters([Chapter(start, title) for start, title in TITLES])
    osd.update_time(0, 60_000)
    actions = osd.chapters_menu.actions()
    assert not osd.btn_chapters.isHidden() and actions[1].text() == "00:20   Über die Brücke"
    sought: list[int] = []
    monkeypatch.setattr(panel, "seek", sought.append)
    actions[1].trigger()
    assert sought == [20_000] and [action.isChecked() for action in actions] == [False, True, False]
    panel._on_position_changed(50_000)
    assert [action.isChecked() for action in actions] == [False, False, True]
    assert osd.progress_slider.text_at(21_000) == "00:21  Über die Brücke"
    osd.retranslate_ui()
    assert osd.chapters_menu.actions()[2].isChecked()
    panel._forget_sidecars()
    assert osd.btn_chapters.isHidden() and osd.progress_slider.chapters == []


# -- loudness curve ----------------------------------------------------------

def _read_on_worker(path: str, ctx: JobContext) -> Waveform | BaseException:
    found: list[Waveform | BaseException] = []

    def work() -> None:
        try:
            found.append(read_waveform(path, ctx))
        except JobCancelled as error:
            found.append(error)

    thread = threading.Thread(target=work)
    thread.start()
    thread.join(20)
    return found[0]


@pytest.mark.parametrize("channels", [1, 2])
def test_loudness_curve(tmp_path: Path, qapp, channels: int) -> None:
    audio_waveform._cache.clear()
    path = _write_wav(tmp_path / "tone.wav", channels=channels)
    curve = _read_on_worker(path, JobContext(lambda value: None))
    assert isinstance(curve, Waveform) and len(curve.peaks) in (79, 80)
    quiet, loud = curve.peaks[:len(curve.peaks) // 2 - 2], curve.peaks[len(curve.peaks) // 2 + 2:]
    assert max(quiet) < 0.01 and min(loud) > 0.9
    assert audio_waveform.cached_waveform(path) is curve


def test_reading_the_curve_can_be_cancelled(tmp_path: Path, qapp) -> None:
    audio_waveform._cache.clear()
    path = _write_wav(tmp_path / "tone.wav")
    ctx = JobContext(lambda value: None)
    ctx.cancel()
    assert isinstance(_read_on_worker(path, ctx), JobCancelled)
    assert audio_waveform.cached_waveform(path) is None


def test_file_that_cannot_be_decoded_has_no_curve(tmp_path: Path, qapp) -> None:
    (tmp_path / "broken.mp3").write_bytes(b"not music" * 50)
    curve = _read_on_worker(str(tmp_path / "broken.mp3"), JobContext(lambda value: None))
    assert isinstance(curve, Waveform) and curve.peaks == ()


def test_click_on_the_curve(qtbot) -> None:
    bar = WaveformBar()
    qtbot.addWidget(bar)
    assert bar.isHidden()
    bar.resize(300, 64)
    bar.set_waveform(Waveform((0.5, 1.0, 0.2), 0.5))
    bar.set_position(0.3)
    assert not bar.grab().isNull()
    with qtbot.waitSignal(bar.seek_requested) as seek:
        qtbot.mouseClick(bar, Qt.MouseButton.LeftButton, pos=QPointF(150, 10).toPoint())
    assert seek.args[0] == pytest.approx(0.5, abs=0.01)


# -- lyrics ------------------------------------------------------------------

def test_audio_file_with_lyrics_and_curve(tmp_path: Path, panel: MediaPanel, qtbot, monkeypatch) -> None:
    path = _write_wav(tmp_path / "Song.wav")
    (tmp_path / "song.lrc").write_text("[00:01.00]One\n[00:02.50]Two\n", encoding="utf-8")
    view = panel.audio_widget
    panel.load(path)
    qtbot.waitUntil(lambda: not view.lyrics.isHidden() and bool(view.waveform.waveform.peaks), timeout=10_000)
    panel._on_position_changed(2600)
    assert view.lyrics.active_index == 1
    sought: list[int] = []
    monkeypatch.setattr(panel, "seek", sought.append)
    view.lyrics.list_widget.itemClicked.emit(view.lyrics.list_widget.item(0))
    view.waveform.seek_requested.emit(0.5)
    assert sought[0] == 1000
    assert view._columns.direction() == QBoxLayout.Direction.LeftToRight
    panel.resize(400, 500)
    qtbot.waitUntil(lambda: view._columns.direction() == QBoxLayout.Direction.TopToBottom)
    assert view.cover_label.width() == view.SMALL_COVER_SIZE

    panel.load(_write_wav(tmp_path / "other.wav", 0.5))
    assert view.lyrics.isHidden() and view.waveform.isHidden()
    assert view.cover_label.width() == view.COVER_SIZE


def test_closed_panels_are_freed_without_the_garbage_collector(tmp_path: Path, qapp, monkeypatch) -> None:
    monkeypatch.setattr(media_panel, "QMediaPlayer", _SilentPlayer)
    gc.collect()
    gc.disable()
    try:
        panel = MediaPanel()
        panel.load(_write_wav(tmp_path / "tone.wav", 0.5))
        panel.cleanup()
        reference = weakref.ref(panel)
        panel.deleteLater()
        del panel
        QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
        assert reference() is None
    finally:
        gc.enable()


def test_cleanup_stops_all_background_work(tmp_path: Path, panel: MediaPanel) -> None:
    panel.load(_write_wav(tmp_path / "tone.wav"))
    panel._read_waveform()
    panel.cleanup()
    assert not panel._waveform_job.is_running and not panel._sidecar_job.is_running
    assert not panel._waveform_timer.isActive() and not panel.thumbnails.has_player


# -- pictures above the progress bar -------------------------------------------

def test_pictures_are_asked_for_one_at_a_time(qapp, monkeypatch: pytest.MonkeyPatch) -> None:
    thumbnails = seek_preview.SeekThumbnails()
    thumbnails.open("film.mp4")
    loaded: list[int] = []

    def load(place: int) -> None:
        thumbnails._loading = place
        loaded.append(place)

    monkeypatch.setattr(thumbnails, "_load", load)
    duration = 600_000  # a picture every four seconds
    assert thumbnails.request(41_000, duration) is None
    assert thumbnails.request(50_000, duration) is None
    assert thumbnails.request(99_999, duration) is None
    assert loaded == [40_000]
    picture = QImage(1920, 1080, QImage.Format.Format_RGB32)
    thumbnails._store(picture)
    assert loaded == [40_000, 96_000]  # Only the latest place was still wanted.
    thumbnails._store(QImage())  # No frame came in time.
    assert thumbnails.request(42_000, duration).width() == seek_preview.PICTURE_WIDTH
    assert thumbnails.request(97_000, duration).isNull() and len(loaded) == 2
    thumbnails.close()
    assert thumbnails.request(42_000, duration) is None and len(loaded) == 2


def test_preview_follows_the_mouse(panel: MediaPanel, monkeypatch: pytest.MonkeyPatch) -> None:
    picture = QImage(200, 112, QImage.Format.Format_RGB32)
    monkeypatch.setattr(panel.thumbnails, "request", lambda place, duration: picture)
    panel.is_video_mode = True
    panel._show_chapters([Chapter(0, "Opening")])
    slider, preview = panel.osd_controls.progress_slider, panel.seek_preview
    panel.osd_controls.update_time(0, 60_000)
    slider.hover_position.emit(30_000)
    assert preview.isVisible() and preview.text.text() == "00:30  Opening" and not slider.shows_tooltip
    assert abs(preview.geometry().center().x() - slider.mapTo(panel, slider.rect().center()).x()) < 5
    slider.hover_position.emit(0)
    assert preview.x() >= 0
    slider.hover_ended.emit()
    assert preview.isHidden()
    panel.is_video_mode = False
    slider.hover_position.emit(30_000)
    assert preview.isHidden() and slider.shows_tooltip


# -- facts about the playback ----------------------------------------------------

def test_where_a_video_is_decoded() -> None:
    formats = QVideoFrameFormat.PixelFormat
    assert hardware_decoding(formats.Format_NV12) is True
    assert hardware_decoding(formats.Format_YUV420P) is False
    assert hardware_decoding(formats.Format_Jpeg) is None and hardware_decoding(None) is None


def test_info_view_lists_decoder_and_chapters(tmp_path: Path, qapp) -> None:
    path = str(tmp_path / "film.mkv")
    sections = dict(collect_media_info(path, hardware=True, chapters=[Chapter(20_000, "Bridge")]))
    assert any(value == "Yes" for _label, value in sections["Video"])
    assert sections["Chapters"] == [("00:20", "Bridge")]


def test_facts_need_room(qtbot) -> None:
    osd = VideoOsdControls()
    qtbot.addWidget(osd)
    osd.resize(1200, 80)
    osd.set_facts("H264 (HW)  •  AAC", "Video Codec: H264")
    assert not osd.lbl_facts.isHidden() and osd.lbl_facts.toolTip() == "Video Codec: H264"
    osd.set_facts("")
    assert osd.lbl_facts.isHidden()


def test_switching_videos_keeps_the_button_row_in_its_width(panel: MediaPanel, qtbot) -> None:
    osd = panel.osd_controls
    panel.resize(620, 400)
    hidden = osd._overflow.hidden_items
    qtbot.waitUntil(lambda: bool(hidden()))
    qtbot.wait(150)
    before = [item.widget for item in hidden()]
    osd.set_video_mode(True)
    qtbot.wait(150)
    assert [item.widget for item in hidden()] == before
    assert all(widget.isHidden() for widget in before)
    osd.set_video_mode(False)
    qtbot.wait(50)
    assert osd.btn_rotate.isHidden() and osd.btn_rotate not in [item.widget for item in hidden()]
