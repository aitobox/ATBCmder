from typing import Any
import pytest
from PySide6.QtMultimedia import QMediaPlayer

from atbcmder.ui.audio_player_dialog import AudioPlayerDialog
from atbcmder.core.i18n import tr


@pytest.fixture(autouse=True)
def _mock_audio_playback(monkeypatch):
    """Prevent QMediaPlayer from probing files or playing audio hardware in unit tests."""
    monkeypatch.setattr(QMediaPlayer, "play", lambda self: None)
    monkeypatch.setattr(QMediaPlayer, "setSource", lambda self, *args, **kwargs: None)


@pytest.fixture
def make_player(qtbot):
    dialogs = []

    def _factory(filepaths, index=0):
        dlg = AudioPlayerDialog(filepaths, index)
        qtbot.addWidget(dlg)
        dialogs.append(dlg)
        return dlg

    yield _factory
    import shiboken6
    for dlg in dialogs:
        if shiboken6.isValid(dlg):  # qtbot may already have closed shown dialogs
            dlg.cleanup()
            dlg.close()


def test_audio_player_dialog_initialization(make_player: Any) -> None:
    dlg = make_player(["/dummy/path.mp3"], 0)
    assert dlg.windowTitle() in ("Audio Player", tr("Audio Player"))
    # Basic components should exist
    assert hasattr(dlg, "playlist_widget")
    assert hasattr(dlg, "play_btn")
    assert hasattr(dlg, "background_btn")


def test_audio_player_append_tracks_queues_without_interrupting(qtbot: Any, make_player: Any, monkeypatch) -> None:
    dlg = make_player(["/dummy/1.mp3"], 0)
    monkeypatch.setattr(dlg.player, "playbackState", lambda: QMediaPlayer.PlaybackState.PlayingState)
    changed: list[str] = []
    dlg.track_changed.connect(changed.append)

    dlg.append_tracks(["/dummy/2.mp3", "/dummy/3.mp3"])

    assert changed == []  # the current track keeps playing
    assert dlg.filepaths == ["/dummy/1.mp3", "/dummy/2.mp3", "/dummy/3.mp3"]
    assert dlg.current_index == 0
    assert dlg.playlist_widget.currentRow() == 0
    assert [dlg.playlist_widget.item(i).text() for i in range(3)] == ["1.mp3", "2.mp3", "3.mp3"]


def test_audio_player_append_tracks_starts_when_idle(qtbot: Any, make_player: Any, monkeypatch) -> None:
    dlg = make_player(["/dummy/1.mp3", "/dummy/2.mp3"], 0)
    monkeypatch.setattr(dlg.player, "playbackState", lambda: QMediaPlayer.PlaybackState.StoppedState)

    with qtbot.waitSignal(dlg.track_changed, timeout=1000) as blocker:
        dlg.append_tracks(["/dummy/2.mp3", "/dummy/3.mp3", "/dummy/2.mp3"])

    assert blocker.args == ["/dummy/2.mp3"]
    assert dlg.filepaths == ["/dummy/1.mp3", "/dummy/2.mp3", "/dummy/3.mp3"]
    assert dlg.current_index == 1
    assert dlg.track_name_label.text() == "2.mp3"


def test_audio_player_append_empty(make_player: Any) -> None:
    dlg = make_player(["/dummy/1.mp3"], 0)

    dlg.append_tracks([])
    assert dlg.filepaths == ["/dummy/1.mp3"]
    assert dlg.playlist_widget.count() == 1
    assert dlg.current_index == 0


def test_audio_player_prepend_and_play_inserts_at_front_and_switches(
    qtbot: Any, make_player: Any, monkeypatch
) -> None:
    dlg = make_player(["/dummy/1.mp3", "/dummy/2.mp3"], 0)
    monkeypatch.setattr(dlg.player, "playbackState", lambda: QMediaPlayer.PlaybackState.PlayingState)
    scrolled: list[bool] = []
    monkeypatch.setattr(dlg.playlist_widget, "scrollToTop", lambda: scrolled.append(True))

    with qtbot.waitSignal(dlg.track_changed, timeout=1000) as blocker:
        dlg.prepend_and_play(["/dummy/3.mp3"])

    assert blocker.args == ["/dummy/3.mp3"]
    assert dlg.filepaths == ["/dummy/3.mp3", "/dummy/1.mp3", "/dummy/2.mp3"]
    assert dlg.current_index == 0
    assert dlg.playlist_widget.currentRow() == 0
    assert [dlg.playlist_widget.item(i).text() for i in range(3)] == ["3.mp3", "1.mp3", "2.mp3"]
    assert scrolled == [True]


def test_audio_player_prepend_and_play_moves_existing_track_without_duplicate(
    qtbot: Any, make_player: Any, monkeypatch
) -> None:
    dlg = make_player(["/dummy/1.mp3", "/dummy/2.mp3", "/dummy/3.mp3"], 0)
    monkeypatch.setattr(dlg.player, "playbackState", lambda: QMediaPlayer.PlaybackState.PlayingState)

    with qtbot.waitSignal(dlg.track_changed, timeout=1000) as blocker:
        dlg.prepend_and_play(["/dummy/3.mp3"])
    assert blocker.args == ["/dummy/3.mp3"]
    assert dlg.filepaths == ["/dummy/3.mp3", "/dummy/1.mp3", "/dummy/2.mp3"]
    assert dlg.current_index == 0

    # Re-triggering track already at index 0 keeps order and restarts playback.
    with qtbot.waitSignal(dlg.track_changed, timeout=1000) as blocker2:
        dlg.prepend_and_play(["/dummy/3.mp3"])
    assert blocker2.args == ["/dummy/3.mp3"]
    assert dlg.filepaths == ["/dummy/3.mp3", "/dummy/1.mp3", "/dummy/2.mp3"]
    assert dlg.current_index == 0


def test_audio_player_prepend_and_play_multi_select_and_uncached_metadata(
    qtbot: Any, make_player: Any, monkeypatch, tmp_path
) -> None:
    b1 = str(tmp_path / "b1.mp3")
    b2 = str(tmp_path / "b2.mp3")
    (tmp_path / "b1.mp3").write_bytes(b"ID3")
    (tmp_path / "b2.mp3").write_bytes(b"ID3")

    dlg = make_player(["/dummy/a.mp3", "/dummy/c.mp3"], 0)
    # Cache b1 so play_track(0) hits cache, leaving b2 uncached.
    dlg._metadata_cache[b1] = ("B1 Title", None, None, None)
    scheduled: list[str | None] = []
    monkeypatch.setattr(
        dlg,
        "_schedule_metadata_extraction",
        lambda priority_path=None: scheduled.append(priority_path),
    )

    with qtbot.waitSignal(dlg.track_changed, timeout=1000) as blocker:
        dlg.prepend_and_play([b1, b2, "/dummy/c.mp3", b1])

    assert blocker.args == [b1]
    assert dlg.filepaths == [b1, b2, "/dummy/c.mp3", "/dummy/a.mp3"]
    assert dlg.current_index == 0
    assert len(scheduled) == 1


def test_audio_player_prepend_and_play_empty_does_not_interrupt(
    make_player: Any
) -> None:
    dlg = make_player(["/dummy/1.mp3"], 0)
    changed: list[str] = []
    dlg.track_changed.connect(changed.append)

    dlg.prepend_and_play([])
    dlg.prepend_and_play([""])

    assert changed == []
    assert dlg.filepaths == ["/dummy/1.mp3"]
    assert dlg.current_index == 0



# ---------------------------------------------------------------------------
# Epic #370 / #374 regressions
# ---------------------------------------------------------------------------

def test_double_click_plays_the_track_once(qtbot: Any, make_player: Any) -> None:
    dlg = make_player(["/dummy/1.mp3", "/dummy/2.mp3"], 0)
    started: list[str] = []
    dlg.track_changed.connect(started.append)
    item = dlg.playlist_widget.item(1)
    rect = dlg.playlist_widget.visualItemRect(item)
    from PySide6.QtTest import QTest
    from PySide6.QtCore import Qt
    dlg.show()
    QTest.mouseDClick(dlg.playlist_widget.viewport(), Qt.MouseButton.LeftButton,
                      Qt.KeyboardModifier.NoModifier, rect.center())
    # Qt6 offscreen leaves LeftButton held after QTest.mouseDClick on a list viewport.
    QTest.mouseRelease(dlg.playlist_widget.viewport(), Qt.MouseButton.LeftButton,
                       Qt.KeyboardModifier.NoModifier, rect.center())
    assert started.count("/dummy/2.mp3") <= 1


def test_position_updates_do_not_fight_a_drag(make_player: Any, monkeypatch) -> None:
    dlg = make_player(["/dummy/1.mp3"], 0)
    dlg.progress_slider.setRange(0, 100_000)
    seeks: list[int] = []
    monkeypatch.setattr(dlg.player, "setPosition", lambda pos: seeks.append(pos))
    dlg.progress_slider.setSliderDown(True)
    dlg.progress_slider.setSliderPosition(60_000)
    dlg._on_position_changed(1_000)
    assert dlg.progress_slider.sliderPosition() == 60_000
    assert seeks == []  # dragging previews only
    dlg.progress_slider.setSliderDown(False)
    assert seeks == [60_000]


def test_metadata_cache_is_bounded() -> None:
    from atbcmder.ui.audio_player_dialog import _MetadataCache
    cache = _MetadataCache()
    cache.MAX_ART_BYTES = 1000
    for i in range(10):
        cache[f"/m/{i}.mp3"] = (f"t{i}", None, None, b"x" * 300)
    assert cache.art_bytes <= 1000
    assert "/m/9.mp3" in cache and "/m/0.mp3" not in cache
    cache.MAX_ENTRIES = 2
    cache["/m/new.mp3"] = ("n", None, None, None)
    assert len(cache) == 2


def test_player_error_is_shown(make_player: Any) -> None:
    from PySide6.QtMultimedia import QMediaPlayer as QMP
    dlg = make_player(["/dummy/1.mp3"], 0)
    dlg._on_player_error(QMP.Error.ResourceError, "boom")
    assert not dlg.error_label.isHidden()
    assert "boom" in dlg.error_label.text()


def test_escape_while_playing_moves_to_background(make_player: Any, monkeypatch) -> None:
    dlg = make_player(["/dummy/1.mp3"], 0)
    dlg.show()
    monkeypatch.setattr(dlg.player, "playbackState", lambda: QMediaPlayer.PlaybackState.PlayingState)
    requested: list[bool] = []
    dlg.background_requested.connect(lambda: requested.append(True))
    dlg.reject()
    assert requested == [True]
    assert not dlg._cleaning_up


def test_repeat_shuffle_volume_and_speed(make_player: Any, monkeypatch) -> None:
    dlg = make_player(["/dummy/1.mp3", "/dummy/2.mp3", "/dummy/3.mp3"], 2)
    assert dlg.repeat_mode == "all"
    dlg.cycle_repeat_mode()
    assert dlg.repeat_mode == "one"
    dlg.cycle_repeat_mode()
    assert dlg.repeat_mode == "off"
    # Repeat off stops at the end of the list.
    started: list[str] = []
    dlg.track_changed.connect(started.append)
    dlg._on_media_status_changed(QMediaPlayer.MediaStatus.EndOfMedia)
    assert started == []

    dlg.shuffle_btn.setChecked(True)
    dlg._on_media_status_changed(QMediaPlayer.MediaStatus.EndOfMedia)
    assert started and started[0] != "/dummy/3.mp3"

    dlg.set_volume(30)
    assert abs(dlg.audio_output.volume() - 0.3) < 0.01
    dlg.toggle_mute()
    assert dlg.audio_output.isMuted()
    assert dlg.mute_btn.property("lucide_icon") == "volume-x"

    dlg.set_playback_rate(1.5)
    assert dlg.speed_btn.text() == "1.5x"


def test_keyboard_shortcuts_and_long_durations(make_player: Any, monkeypatch) -> None:
    from PySide6.QtCore import Qt
    from PySide6.QtGui import QKeyEvent
    dlg = make_player(["/dummy/1.mp3"], 0)
    toggled: list[bool] = []
    monkeypatch.setattr(dlg, "_toggle_play", lambda: toggled.append(True))
    dlg.keyPressEvent(QKeyEvent(QKeyEvent.Type.KeyPress, Qt.Key.Key_Space, Qt.KeyboardModifier.NoModifier))
    assert toggled == [True]
    dlg.keyPressEvent(QKeyEvent(QKeyEvent.Type.KeyPress, Qt.Key.Key_M, Qt.KeyboardModifier.NoModifier))
    assert dlg.audio_output.isMuted()
    assert dlg._format_time(3_725_000) == "01:02:05"
