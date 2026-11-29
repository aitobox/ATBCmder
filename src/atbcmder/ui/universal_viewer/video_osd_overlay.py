"""Video OSD (On-Screen Display) controls, HUD feedback badge, and JumpSlider with timestamp tooltip."""
from __future__ import annotations

from typing import Optional
import sys

from PySide6.QtCore import Qt, QTimer, QPoint, Signal, QRectF
from PySide6.QtGui import QPainter, QFont, QColor, QBrush, QPen
from PySide6.QtWidgets import (
    QWidget, QHBoxLayout, QVBoxLayout, QLabel, QPushButton, QSlider,
    QMenu, QToolTip, QFrame
)

from atbcmder.core.i18n import tr
from atbcmder.core.theme_manager import ThemeManager
from atbcmder.ui.theme_binding import bind_style
from atbcmder.core.theme_metrics import font_px, insets, space


def format_time_ms(ms: int) -> str:
    """Format millisecond duration into HH:MM:SS or MM:SS."""
    s = max(0, ms // 1000)
    m, s = divmod(s, 60)
    h, m = divmod(m, 60)
    if h > 0:
        return f"{h:02d}:{m:02d}:{s:02d}"
    return f"{m:02d}:{s:02d}"


class JumpSlider(QSlider):
    """Horizontal slider allowing direct click-to-seek and hover timestamp tooltip."""
    
    hover_position = Signal(int)  # ms

    def __init__(self, orientation=Qt.Orientation.Horizontal, parent=None) -> None:
        super().__init__(orientation, parent)
        self.setMouseTracking(True)
        self.setCursor(Qt.CursorShape.PointingHandCursor)

    def mousePressEvent(self, ev) -> None:
        if ev.button() == Qt.MouseButton.LeftButton:
            if self.maximum() > self.minimum() and self.width() > 0:
                pos_x = ev.position().x()
                ratio = max(0.0, min(1.0, pos_x / self.width()))
                val = int(self.minimum() + ratio * (self.maximum() - self.minimum()))
                self.setValue(val)
                self.sliderMoved.emit(val)
        super().mousePressEvent(ev)

    def mouseMoveEvent(self, ev) -> None:
        if self.maximum() > self.minimum() and self.width() > 0:
            pos_x = ev.position().x()
            ratio = max(0.0, min(1.0, pos_x / self.width()))
            ms_val = int(self.minimum() + ratio * (self.maximum() - self.minimum()))
            self.hover_position.emit(ms_val)
            time_str = format_time_ms(ms_val)
            global_pos = self.mapToGlobal(QPoint(int(pos_x), -25))
            QToolTip.showText(global_pos, time_str, self)
        super().mouseMoveEvent(ev)

    def leaveEvent(self, ev) -> None:
        QToolTip.hideText()
        super().leaveEvent(ev)


class VideoHudFeedback(QWidget):
    """Animated semi-transparent on-screen feedback HUD for volume, speed, seek, and snapshot."""

    def __init__(self, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        self.setAttribute(Qt.WidgetAttribute.WA_NoSystemBackground, True)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)

        self._icon: str = ""
        self._text: str = ""
        self._progress: Optional[int] = None  # 0 to 100 for volume or similar
        self._visible_flag = False

        self._hide_timer = QTimer(self)
        self._hide_timer.setSingleShot(True)
        self._hide_timer.timeout.connect(self._on_timeout)

    def show_feedback(self, icon: str, text: str, progress: Optional[int] = None, duration_ms: int = 1500) -> None:
        """Show HUD overlay with icon, descriptive text, and optional 0-100 progress bar."""
        self._icon = icon
        self._text = text
        self._progress = progress
        self._visible_flag = True
        self.show()
        self.update()
        self._hide_timer.start(duration_ms)

    def _on_timeout(self) -> None:
        self._visible_flag = False
        self.update()
        self.hide()

    def paintEvent(self, event) -> None:
        if not self._visible_flag:
            return

        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setRenderHint(QPainter.RenderHint.TextAntialiasing)

        # Center pill badge
        w = max(200, min(320, int(self.width() * 0.4)))
        h = 80 if self._progress is not None else 64
        x = (self.width() - w) / 2.0
        y = (self.height() - h) / 2.0
        rect = QRectF(x, y, w, h)

        # Background
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QBrush(QColor(15, 23, 42, 210)))
        painter.drawRoundedRect(rect, 14.0, 14.0)

        # Border outline
        painter.setPen(QPen(QColor(255, 255, 255, 40), 1.5))
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawRoundedRect(rect, 14.0, 14.0)

        # Icon and text
        full_text = f"{self._icon}  {self._text}".strip()
        font = QFont("Helvetica Neue, Arial, sans-serif", 14, QFont.Weight.Bold)
        painter.setFont(font)
        painter.setPen(QColor(255, 255, 255, 240))

        if self._progress is not None:
            text_rect = QRectF(x, y + 10, w, 28)
            painter.drawText(text_rect, Qt.AlignmentFlag.AlignCenter, full_text)

            # Progress bar
            bar_w = w - 40
            bar_h = 6
            bar_x = x + 20
            bar_y = y + 48
            bar_bg_rect = QRectF(bar_x, bar_y, bar_w, bar_h)
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(QBrush(QColor(255, 255, 255, 60)))
            painter.drawRoundedRect(bar_bg_rect, 3.0, 3.0)

            # Filled progress
            val = max(0, min(100, self._progress))
            fill_w = bar_w * (val / 100.0)
            fill_rect = QRectF(bar_x, bar_y, fill_w, bar_h)
            accent = QColor(ThemeManager.instance().tokens().selection)
            accent.setAlpha(230)
            painter.setBrush(QBrush(accent))
            painter.drawRoundedRect(fill_rect, 3.0, 3.0)
        else:
            painter.drawText(rect, Qt.AlignmentFlag.AlignCenter, full_text)

        painter.end()


class VideoOsdControls(QFrame):
    """Sleek OSD Control bar widget with modern styling, dark glass aesthetics, and complete playback controls."""

    # Action signals
    play_pause_clicked = Signal()
    stop_clicked = Signal()
    seek_requested = Signal(int)  # ms
    skip_relative_requested = Signal(int)  # ms (+10000 or -10000)
    prev_video_clicked = Signal()
    next_video_clicked = Signal()
    speed_changed = Signal(float)
    volume_changed = Signal(int)  # 0 to 100
    mute_toggled = Signal()
    subtitle_track_selected = Signal(int)  # index or -1 for off, -2 for load external
    loop_mode_toggled = Signal()
    rotate_clicked = Signal()
    aspect_ratio_clicked = Signal()
    snapshot_clicked = Signal()
    playlist_clicked = Signal()
    fullscreen_toggled = Signal()

    def __init__(self, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self._is_playing: bool = False
        self._loop_mode: str = "initial"
        self.setObjectName("VideoOsdControls")
        # The HUD is always dark (it sits over video, like QuickTime); its accent and its
        # popup menu follow the theme.
        bind_style(self, f"""
            QFrame#VideoOsdControls {{{{
                background-color: rgba(18, 24, 38, 0.92);
                border: 1px solid rgba(255, 255, 255, 0.12);
                border-radius: 12px;
                padding: 6px 12px;
            }}}}
            QLabel {{{{
                color: #E2E8F0;
                font-size: {font_px('footnote')}px;
            }}}}
            QPushButton {{{{
                background-color: rgba(255, 255, 255, 0.08);
                color: #F8FAFC;
                border: 1px solid rgba(255, 255, 255, 0.15);
                border-radius: 6px;
                padding: 4px 8px;
                font-size: {font_px('footnote')}px;
                font-weight: 500;
            }}}}
            QPushButton:hover {{{{
                background-color: rgba(255, 255, 255, 0.22);
                border-color: rgba(255, 255, 255, 0.35);
            }}}}
            QPushButton:pressed {{{{
                background-color: rgba(255, 255, 255, 0.05);
            }}}}
            QSlider::groove:horizontal {{{{
                height: 5px;
                background: rgba(255, 255, 255, 0.25);
                border-radius: 2px;
            }}}}
            QSlider::sub-page:horizontal {{{{
                background: {{selection}};
                border-radius: 2px;
            }}}}
            QSlider::handle:horizontal {{{{
                background: #FFFFFF;
                border: 1px solid #94A3B8;
                width: 12px;
                margin: -4px 0;
                border-radius: 6px;
            }}}}
            QSlider::handle:horizontal:hover {{{{
                background: {{selection}};
                width: 14px;
                margin: -5px 0;
                border-radius: 7px;
            }}}}
            QMenu {{{{
                background-color: {{surface}};
                color: {{text}};
                border: 1px solid {{separator}};
                border-radius: 8px;
                padding: 4px;
            }}}}
            QMenu::item {{{{
                background-color: transparent;
                color: {{text}};
                padding: 6px 24px 6px 20px;
                border-radius: 4px;
                font-size: {font_px('body')}px;
            }}}}
            QMenu::item:selected {{{{
                background-color: {{selection}};
                color: {{selection_text}};
            }}}}
            QMenu::item:disabled {{{{
                color: {{disabled_text}};
            }}}}
            QMenu::separator {{{{
                height: 1px;
                background-color: {{separator}};
                margin: 4px 8px;
            }}}}
        """)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(*insets("md", "xs"))
        layout.setSpacing(space("xs"))

        # Timeline row
        time_row = QHBoxLayout()
        time_row.setSpacing(space("md"))
        self.lbl_current_time = QLabel("00:00", self)
        self.lbl_total_time = QLabel("00:00", self)
        self.progress_slider = JumpSlider(Qt.Orientation.Horizontal, self)
        self.progress_slider.setRange(0, 0)
        self.progress_slider.sliderMoved.connect(self.seek_requested.emit)

        time_row.addWidget(self.lbl_current_time)
        time_row.addWidget(self.progress_slider, stretch=1)
        time_row.addWidget(self.lbl_total_time)
        layout.addLayout(time_row)

        # Main controls row
        ctrl_row = QHBoxLayout()
        ctrl_row.setSpacing(space("sm"))

        # Left playback navigation
        self.btn_prev = QPushButton("⏮", self)
        self.btn_prev.setToolTip(tr("Previous Video (P)"))
        self.btn_prev.clicked.connect(self.prev_video_clicked.emit)

        self.btn_rewind = QPushButton(tr("⏪ 10s"), self)
        self.btn_rewind.setToolTip(tr("Rewind 10s (Left Arrow)"))
        self.btn_rewind.clicked.connect(lambda: self.skip_relative_requested.emit(-10000))

        self.btn_play_pause = QPushButton("▶ " + tr("Play"), self)
        self.btn_play_pause.setToolTip(tr("Play / Pause (Space)"))
        self.btn_play_pause.clicked.connect(self.play_pause_clicked.emit)

        self.btn_forward = QPushButton(tr("10s ⏩"), self)
        self.btn_forward.setToolTip(tr("Forward 10s (Right Arrow)"))
        self.btn_forward.clicked.connect(lambda: self.skip_relative_requested.emit(10000))

        self.btn_next = QPushButton("⏭", self)
        self.btn_next.setToolTip(tr("Next Video (N)"))
        self.btn_next.clicked.connect(self.next_video_clicked.emit)

        ctrl_row.addWidget(self.btn_prev)
        ctrl_row.addWidget(self.btn_rewind)
        ctrl_row.addWidget(self.btn_play_pause)
        ctrl_row.addWidget(self.btn_forward)
        ctrl_row.addWidget(self.btn_next)

        # Volume controls
        self.btn_volume = QPushButton("🔊", self)
        self.btn_volume.setToolTip(tr("Mute / Unmute (M)"))
        self.btn_volume.setFixedWidth(32)
        self.btn_volume.clicked.connect(self.mute_toggled.emit)

        self.volume_slider = QSlider(Qt.Orientation.Horizontal, self)
        self.volume_slider.setRange(0, 100)
        self.volume_slider.setValue(100)
        self.volume_slider.setFixedWidth(70)
        self.volume_slider.valueChanged.connect(self.volume_changed.emit)

        ctrl_row.addWidget(self.btn_volume)
        ctrl_row.addWidget(self.volume_slider)

        ctrl_row.addStretch()

        # Advanced tools (Speed, Subtitles, Loop, Rotate, Aspect, Snapshot, Playlist, Fullscreen)
        self.btn_speed = QPushButton("1.0x", self)
        self.btn_speed.setToolTip(tr("Playback Speed ([ / ])"))
        self._setup_speed_menu()
        ctrl_row.addWidget(self.btn_speed)

        self.btn_subtitles = QPushButton("💬 " + tr("Subtitles"), self)
        self.btn_subtitles.setToolTip(tr("Subtitles (C / V)"))
        self.subtitles_menu = QMenu(self)
        self.btn_subtitles.setMenu(self.subtitles_menu)
        ctrl_row.addWidget(self.btn_subtitles)

        self.btn_loop = QPushButton("🔁", self)
        self.btn_loop.setToolTip(tr("Loop Mode: Off (L)"))
        self.btn_loop.clicked.connect(self.loop_mode_toggled.emit)
        ctrl_row.addWidget(self.btn_loop)

        self.btn_rotate = QPushButton("🔄", self)
        self.btn_rotate.setToolTip(tr("Rotate 90° (R)"))
        self.btn_rotate.clicked.connect(self.rotate_clicked.emit)
        ctrl_row.addWidget(self.btn_rotate)

        self.btn_aspect = QPushButton("📐", self)
        self.btn_aspect.setToolTip(tr("Aspect Ratio (A)"))
        self.btn_aspect.clicked.connect(self.aspect_ratio_clicked.emit)
        ctrl_row.addWidget(self.btn_aspect)

        self.btn_snapshot = QPushButton("📸", self)
        self.btn_snapshot.setToolTip(tr("Capture Snapshot (S)"))
        self.btn_snapshot.clicked.connect(self.snapshot_clicked.emit)
        ctrl_row.addWidget(self.btn_snapshot)

        self.btn_playlist = QPushButton("📑", self)
        self.btn_playlist.setToolTip(tr("Directory Playlist"))
        self.btn_playlist.clicked.connect(self.playlist_clicked.emit)
        ctrl_row.addWidget(self.btn_playlist)

        self.btn_fullscreen = QPushButton("⛶", self)
        fs_tip = tr("Fullscreen (F / ⌥↩)") if sys.platform == "darwin" else tr("Fullscreen (F / Alt+Enter)")
        self.btn_fullscreen.setToolTip(fs_tip)
        self.btn_fullscreen.clicked.connect(self.fullscreen_toggled.emit)
        ctrl_row.addWidget(self.btn_fullscreen)

        layout.addLayout(ctrl_row)

    def _setup_speed_menu(self) -> None:
        menu = QMenu(self)
        speeds = [0.5, 0.75, 1.0, 1.25, 1.5, 2.0]
        for spd in speeds:
            act = menu.addAction(f"{spd:.2f}x".rstrip('0').rstrip('.') + "x")
            act.triggered.connect(lambda checked=False, s=spd: self._on_speed_selected(s))
        self.btn_speed.setMenu(menu)

    def _on_speed_selected(self, spd: float) -> None:
        self.set_speed_display(spd)
        self.speed_changed.emit(spd)

    def set_speed_display(self, spd: float) -> None:
        text = f"{spd:.2f}".rstrip('0').rstrip('.') + "x"
        self.btn_speed.setText(text)

    def set_play_state(self, playing: bool) -> None:
        self._is_playing = bool(playing)
        if self._is_playing:
            self.btn_play_pause.setText("⏸ " + tr("Pause"))
        else:
            self.btn_play_pause.setText("▶ " + tr("Play"))

    def set_loop_mode(self, mode: str) -> None:
        """Update loop button glyph, tooltip, and tracked state."""
        self._loop_mode = mode
        if mode == "single":
            self.btn_loop.setText("🔂")
            self.btn_loop.setToolTip(tr("Loop: Single Track (L)"))
        elif mode == "playlist":
            self.btn_loop.setText("🔁")
            self.btn_loop.setToolTip(tr("Loop: Entire Playlist (L)"))
        elif mode == "none":
            self.btn_loop.setText("➡️")
            self.btn_loop.setToolTip(tr("Loop: Off (L)"))
        else:
            self.btn_loop.setToolTip(tr("Loop Mode: Off (L)"))

    def set_volume_display(self, vol: int, muted: bool = False) -> None:
        if not self.volume_slider.isSliderDown():
            self.volume_slider.setValue(vol)
        if muted or vol == 0:
            self.btn_volume.setText("🔇")
        elif vol < 40:
            self.btn_volume.setText("🔉")
        else:
            self.btn_volume.setText("🔊")

    def update_time(self, position_ms: int, duration_ms: int) -> None:
        dur = max(0, int(duration_ms))
        pos = max(0, int(position_ms))
        if dur != self.progress_slider.maximum():
            self.progress_slider.setRange(0, dur)
            self.lbl_total_time.setText(format_time_ms(dur))
        if not self.progress_slider.isSliderDown():
            self.progress_slider.setValue(pos)
        self.lbl_current_time.setText(format_time_ms(pos))

    def update_subtitles_menu(self, tracks: list[str], active_index: int) -> None:
        """Populate subtitle menu options."""
        self.subtitles_menu.clear()

        # Disable subtitle option
        off_act = self.subtitles_menu.addAction(tr("Off"))
        off_act.setCheckable(True)
        off_act.setChecked(active_index == -1)
        off_act.triggered.connect(lambda: self.subtitle_track_selected.emit(-1))

        self.subtitles_menu.addSeparator()

        for idx, track_name in enumerate(tracks):
            act = self.subtitles_menu.addAction(track_name)
            act.setCheckable(True)
            act.setChecked(active_index == idx)
            act.triggered.connect(lambda checked=False, i=idx: self.subtitle_track_selected.emit(i))

        self.subtitles_menu.addSeparator()
        load_act = self.subtitles_menu.addAction(tr("Load External Subtitle..."))
        load_act.triggered.connect(lambda: self.subtitle_track_selected.emit(-2))

    def retranslate_ui(self) -> None:
        """Update translated tooltips and labels."""
        self.btn_prev.setToolTip(tr("Previous Video (P)"))
        self.btn_rewind.setText(tr("⏪ 10s"))
        self.btn_rewind.setToolTip(tr("Rewind 10s (Left Arrow)"))
        self.btn_forward.setText(tr("10s ⏩"))
        self.btn_forward.setToolTip(tr("Forward 10s (Right Arrow)"))
        self.btn_next.setToolTip(tr("Next Video (N)"))
        self.btn_volume.setToolTip(tr("Mute / Unmute (M)"))
        self.btn_speed.setToolTip(tr("Playback Speed ([ / ])"))
        self.btn_subtitles.setText("💬 " + tr("Subtitles"))
        self.btn_subtitles.setToolTip(tr("Subtitles (C / V)"))
        self.btn_rotate.setToolTip(tr("Rotate 90° (R)"))
        self.btn_aspect.setToolTip(tr("Aspect Ratio (A)"))
        self.btn_snapshot.setToolTip(tr("Capture Snapshot (S)"))
        self.btn_playlist.setToolTip(tr("Directory Playlist"))
        fs_tip = tr("Fullscreen (F / ⌥↩)") if sys.platform == "darwin" else tr("Fullscreen (F / Alt+Enter)")
        self.btn_fullscreen.setToolTip(fs_tip)
        self.btn_play_pause.setToolTip(tr("Play / Pause (Space)"))
        self.set_play_state(self._is_playing)
        self.set_loop_mode(self._loop_mode)
