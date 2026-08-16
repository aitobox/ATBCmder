import os
import tempfile
import pytest
from PySide6.QtCore import Qt, QUrl
from PySide6.QtGui import QKeyEvent, QKeySequence
from PySide6.QtWidgets import QApplication
from PySide6.QtMultimedia import QMediaPlayer

from atbcmder.core.i18n import tr
from atbcmder.ui.universal_viewer.media_panel import MediaPanel
from atbcmder.ui.universal_viewer.video_osd_overlay import VideoOsdControls, VideoHudFeedback, JumpSlider, format_time_ms
from atbcmder.ui.universal_viewer.subtitle_overlay import SubtitleOverlayWidget
from atbcmder.ui.universal_viewer.playlist_popup import PlaylistPopup
from atbcmder.core.media_helpers import SubtitleTrack, SubtitleItem


@pytest.fixture(scope="session")
def qapp():
    app = QApplication.instance()
    if app is None:
        app = QApplication([])
    return app


def test_format_time_ms():
    assert format_time_ms(0) == "00:00"
    assert format_time_ms(65000) == "01:05"
    assert format_time_ms(3665000) == "01:01:05"


def test_subtitle_overlay_widget(qapp):
    overlay = SubtitleOverlayWidget()
    overlay.resize(800, 600)
    overlay.set_text("Test Subtitle Line 1\nLine 2")
    assert overlay._text == "Test Subtitle Line 1\nLine 2"
    overlay.clear_text()
    assert overlay._text == ""


def test_video_hud_feedback(qapp):
    hud = VideoHudFeedback()
    hud.resize(800, 600)
    hud.show_feedback("🔊", "Volume 75%", progress=75, duration_ms=100)
    assert hud._visible_flag is True
    assert hud._icon == "🔊"
    assert hud._text == "Volume 75%"
    assert hud._progress == 75
    hud._on_timeout()
    assert hud._visible_flag is False


def test_video_osd_controls(qapp):
    osd = VideoOsdControls()
    osd.set_speed_display(1.5)
    assert osd.btn_speed.text() == "1.5x"

    osd.set_play_state(True)
    assert tr("Pause") in osd.btn_play_pause.text() or "⏸" in osd.btn_play_pause.text()
    osd.set_play_state(False)
    assert tr("Play") in osd.btn_play_pause.text() or "▶" in osd.btn_play_pause.text()

    osd.set_volume_display(50, muted=False)
    assert osd.btn_volume.text() == "🔊"
    osd.set_volume_display(50, muted=True)
    assert osd.btn_volume.text() == "🔇"

    osd.update_time(5000, 60000)
    assert osd.lbl_current_time.text() == "00:05"
    assert osd.lbl_total_time.text() == "01:00"


def test_playlist_popup(qapp):
    with tempfile.TemporaryDirectory() as tmpdir:
        v1 = os.path.join(tmpdir, "vid1.mp4")
        v2 = os.path.join(tmpdir, "vid2.mkv")
        popup = PlaylistPopup([v1, v2], v1)
        assert popup.list_widget.count() == 2
        
        selected_file = []
        popup.video_selected.connect(lambda p: selected_file.append(p))
        
        popup._on_item_double_clicked(popup.list_widget.item(1))
        assert len(selected_file) == 1
        assert selected_file[0] == v2


def test_media_panel_loading_and_hotkeys(qapp):
    with tempfile.TemporaryDirectory() as tmpdir:
        v1 = os.path.join(tmpdir, "ep01.mp4")
        v2 = os.path.join(tmpdir, "ep02.mp4")
        s1 = os.path.join(tmpdir, "ep01.srt")

        with open(v1, "w") as fp: fp.write("video1")
        with open(v2, "w") as fp: fp.write("video2")
        with open(s1, "w") as fp:
            fp.write("1\n00:00:01,000 --> 00:00:05,000\nHello World\n")

        panel = MediaPanel()
        panel.resize(800, 600)
        panel.load(v1)

        assert panel.is_video_mode is True
        assert len(panel.sibling_videos) == 2
        assert len(panel.subtitle_paths) == 1
        assert panel.current_subtitle_track is not None

        # Test hotkeys
        # Space (toggle play)
        ev_space = QKeyEvent(QKeyEvent.Type.KeyPress, Qt.Key.Key_Space, Qt.KeyboardModifier.NoModifier)
        assert panel.handle_key_event(ev_space) is True

        # Left / Right (seek)
        ev_left = QKeyEvent(QKeyEvent.Type.KeyPress, Qt.Key.Key_Left, Qt.KeyboardModifier.NoModifier)
        assert panel.handle_key_event(ev_left) is True
        ev_right = QKeyEvent(QKeyEvent.Type.KeyPress, Qt.Key.Key_Right, Qt.KeyboardModifier.NoModifier)
        assert panel.handle_key_event(ev_right) is True

        # Up / Down (volume)
        ev_up = QKeyEvent(QKeyEvent.Type.KeyPress, Qt.Key.Key_Up, Qt.KeyboardModifier.NoModifier)
        assert panel.handle_key_event(ev_up) is True
        ev_down = QKeyEvent(QKeyEvent.Type.KeyPress, Qt.Key.Key_Down, Qt.KeyboardModifier.NoModifier)
        assert panel.handle_key_event(ev_down) is True

        # Mute (M)
        ev_m = QKeyEvent(QKeyEvent.Type.KeyPress, Qt.Key.Key_M, Qt.KeyboardModifier.NoModifier)
        assert panel.handle_key_event(ev_m) is True

        # Speed rate [ / ]
        ev_bracket_r = QKeyEvent(QKeyEvent.Type.KeyPress, Qt.Key.Key_BracketRight, Qt.KeyboardModifier.NoModifier)
        assert panel.handle_key_event(ev_bracket_r) is True
        assert panel.player.playbackRate() > 1.0

        ev_zero = QKeyEvent(QKeyEvent.Type.KeyPress, Qt.Key.Key_0, Qt.KeyboardModifier.NoModifier)
        assert panel.handle_key_event(ev_zero) is True
        assert panel.player.playbackRate() == 1.0

        # Loop mode (L)
        assert panel.loop_mode == "none"
        ev_l = QKeyEvent(QKeyEvent.Type.KeyPress, Qt.Key.Key_L, Qt.KeyboardModifier.NoModifier)
        panel.handle_key_event(ev_l)
        assert panel.loop_mode == "single"
        panel.handle_key_event(ev_l)
        assert panel.loop_mode == "playlist"
        panel.handle_key_event(ev_l)
        assert panel.loop_mode == "none"

        # Rotate (R)
        ev_r = QKeyEvent(QKeyEvent.Type.KeyPress, Qt.Key.Key_R, Qt.KeyboardModifier.NoModifier)
        panel.handle_key_event(ev_r)
        assert panel.rotation_degrees == 90

        # Next / Prev video (N / P)
        panel.next_video()
        assert os.path.basename(panel.filepath) == "ep02.mp4"
        panel.prev_video()
        assert os.path.basename(panel.filepath) == "ep01.mp4"

        # Subtitle position update
        panel._on_position_changed(2000)
        assert panel.video_container.subtitle_overlay._text == "Hello World"

        # Cleanup
        panel.cleanup()
