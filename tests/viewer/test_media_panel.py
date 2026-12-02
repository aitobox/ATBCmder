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
    assert osd.btn_play_pause.accessibleName() == tr("Pause")
    osd.set_play_state(False)
    assert osd.btn_play_pause.accessibleName() == tr("Play")

    osd.set_volume_display(50, muted=False)
    assert osd.btn_volume.property("osd_icon") == "volume-2"
    osd.set_volume_display(50, muted=True)
    assert osd.btn_volume.property("osd_icon") == "volume-x"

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

        # Speed rate - / = (and Shift+[ / Shift+])
        ev_equal = QKeyEvent(QKeyEvent.Type.KeyPress, Qt.Key.Key_Equal, Qt.KeyboardModifier.NoModifier)
        assert panel.handle_key_event(ev_equal) is True
        assert panel.player.playbackRate() > 1.0

        ev_zero = QKeyEvent(QKeyEvent.Type.KeyPress, Qt.Key.Key_0, Qt.KeyboardModifier.NoModifier)
        assert panel.handle_key_event(ev_zero) is True
        assert panel.player.playbackRate() == 1.0

        # A-B Loop markers [ / ] / \
        ev_a = QKeyEvent(QKeyEvent.Type.KeyPress, Qt.Key.Key_BracketLeft, Qt.KeyboardModifier.NoModifier)
        assert panel.handle_key_event(ev_a) is True
        assert panel.ab_loop_a_ms is not None
        ev_clear = QKeyEvent(QKeyEvent.Type.KeyPress, Qt.Key.Key_Backslash, Qt.KeyboardModifier.NoModifier)
        assert panel.handle_key_event(ev_clear) is True
        assert panel.ab_loop_a_ms is None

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


# ---------------------------------------------------------------------------
# Epic #370 / #374 regressions
# ---------------------------------------------------------------------------

def test_speed_labels_have_a_single_x(qtbot):
    from atbcmder.ui.universal_viewer.video_osd_overlay import format_speed
    assert format_speed(1.0) == "1x"
    assert format_speed(1.25) == "1.25x"
    assert format_speed(0.5) == "0.5x"
    osd = VideoOsdControls()
    qtbot.addWidget(osd)
    labels = [a.text() for a in osd.btn_speed.menu().actions()]
    assert "1x" in labels and not any(text.endswith("xx") for text in labels)


def test_jump_slider_click_seeks_to_the_clicked_spot(qtbot):
    from PySide6.QtCore import QPoint
    from PySide6.QtTest import QTest
    from atbcmder.ui.universal_viewer.video_osd_overlay import JumpSlider
    slider = JumpSlider()
    qtbot.addWidget(slider)
    slider.resize(200, 20)
    slider.setRange(0, 1000)
    slider.show()
    moved: list[int] = []
    slider.sliderMoved.connect(moved.append)
    QTest.mouseClick(slider, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, QPoint(150, 10))
    assert moved and abs(moved[-1] - 750) <= 10
    assert abs(slider.value() - 750) <= 10
    assert not slider.isSliderDown()


def test_osd_is_a_floating_overlay_with_icon_buttons(tmp_path, qtbot):
    panel = MediaPanel()
    qtbot.addWidget(panel)
    panel.resize(640, 400)
    assert panel.main_layout.indexOf(panel.osd_controls) == -1
    for btn in (panel.osd_controls.btn_prev, panel.osd_controls.btn_play_pause,
                panel.osd_controls.btn_snapshot, panel.osd_controls.btn_fullscreen):
        assert btn.text() == ""
        assert not btn.icon().isNull()
        assert btn.accessibleName()
    panel.cleanup()


def test_cleanup_releases_source_and_reuse_reattaches_outputs(tmp_path, qtbot):
    from PySide6.QtCore import QUrl
    v = tmp_path / "a.mp4"
    v.write_bytes(b"0")
    from PySide6.QtWidgets import QVBoxLayout, QWidget
    host = QWidget()
    qtbot.addWidget(host)
    panel = MediaPanel(host)
    QVBoxLayout(host).addWidget(panel)
    host.show()
    panel.load(str(v))
    assert panel._installed_window is host
    panel.cleanup()
    assert panel.player.source() == QUrl()
    assert panel.player.audioOutput() is None
    assert panel._installed_window is None

    panel.load(str(v))
    assert panel.player.audioOutput() is panel.audio_output
    assert panel.player.videoOutput() is not None
    panel.cleanup()


def test_player_error_shows_banner_with_system_fallback(tmp_path, qtbot, monkeypatch):
    from PySide6.QtGui import QDesktopServices
    from PySide6.QtMultimedia import QMediaPlayer
    v = tmp_path / "broken.mp4"
    v.write_bytes(b"0")
    panel = MediaPanel()
    qtbot.addWidget(panel)
    panel.load(str(v))
    panel._on_player_error(QMediaPlayer.Error.FormatError, "Unsupported codec")
    assert not panel.error_banner.isHidden()
    assert "Unsupported codec" in panel.error_label.text()
    opened = []
    monkeypatch.setattr(QDesktopServices, "openUrl", lambda u: opened.append(u) or True)
    panel.btn_open_system.click()
    assert opened and opened[0].toLocalFile() == str(v)
    panel.load(str(v))
    assert panel.error_banner.isHidden()
    panel.cleanup()


def test_audio_mode_has_sibling_playlist_and_hud(tmp_path, qtbot):
    a = tmp_path / "a.mp3"
    b = tmp_path / "b.mp3"
    for f in (a, b):
        f.write_bytes(b"0")
    (tmp_path / "c.mp4").write_bytes(b"0")
    panel = MediaPanel()
    qtbot.addWidget(panel)
    panel.load(str(a))
    assert panel.sibling_videos == [str(a), str(b)]
    assert panel.osd_controls.btn_next.isEnabled()
    shown: list[str] = []
    panel.audio_widget.hud_feedback.show_feedback = lambda icon, text, progress=None: shown.append(text)
    panel.show_hud("🔊", "50%")
    assert shown == ["50%"]
    panel.cleanup()


def test_snapshot_falls_back_to_writable_folder(tmp_path, monkeypatch):
    from atbcmder.ui.universal_viewer import media_panel as mp
    read_only = tmp_path / "ro"
    read_only.mkdir()
    read_only.chmod(0o500)
    try:
        target = mp._writable_snapshot_dir(str(read_only))
        assert target != str(read_only)
        assert os.access(target, os.W_OK)
        assert mp._writable_snapshot_dir(str(tmp_path)) == str(tmp_path)
    finally:
        read_only.chmod(0o700)
