"""Video OSD (On-Screen Display) controls, HUD feedback badge, and JumpSlider with timestamp tooltip."""
from __future__ import annotations

import sys
from typing import Optional

from PySide6.QtCore import Qt, QTimer, QPoint, Signal, QRectF
from PySide6.QtGui import QPainter, QFont, QColor, QBrush, QPen
from PySide6.QtWidgets import (
    QWidget, QHBoxLayout, QVBoxLayout, QLabel, QPushButton, QSlider,
    QMenu, QToolTip, QFrame
)

from atbcmder.core.i18n import safe_tr, tr
from atbcmder.core.media_chapters import Chapter, chapter_index_at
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


def format_speed(rate: float) -> str:
    """'1x', '1.25x', '0.5x' — trailing zeros trimmed, one 'x'."""
    return f"{rate:.2f}".rstrip("0").rstrip(".") + "x"


#: Stroke colour of OSD icons; the OSD is always dark glass.
OSD_ICON_COLOR = "#F8FAFC"
OSD_BACKGROUND = "rgba(18, 24, 38, 0.92)"

#: The line with codecs and tracks needs this much room.
FACTS_MIN_WIDTH = 720


def osd_icon(name: str, size: int = 18):
    from PySide6.QtGui import QIcon
    from ..utils import lucide_icon
    return lucide_icon(name, size, OSD_ICON_COLOR) or QIcon()


class JumpSlider(QSlider):
    """Horizontal slider allowing direct click-to-seek and hover timestamp tooltip."""
    
    hover_position = Signal(int)  # ms
    hover_ended = Signal()

    def __init__(self, orientation=Qt.Orientation.Horizontal, parent=None) -> None:
        super().__init__(orientation, parent)
        #: Their starts are marked in the groove.
        self.chapters: list[Chapter] = []
        #: False if somebody else shows the time under the mouse.
        self.shows_tooltip = True
        self.setMouseTracking(True)
        self.setCursor(Qt.CursorShape.PointingHandCursor)

    def _value_at(self, x: float) -> int:
        span = self.maximum() - self.minimum()
        ratio = max(0.0, min(1.0, x / self.width())) if self.width() > 0 else 0.0
        return int(self.minimum() + ratio * span)

    def mousePressEvent(self, ev) -> None:
        """Jump straight to the clicked position and start dragging from there.

        The base class would treat a click off the handle as a page step and
        move the value away from where the user clicked, so it is not called.
        """
        if ev.button() == Qt.MouseButton.LeftButton and self.maximum() > self.minimum():
            self.setSliderDown(True)
            self.setSliderPosition(self._value_at(ev.position().x()))  # emits sliderMoved
            ev.accept()
            return
        super().mousePressEvent(ev)

    def mouseReleaseEvent(self, ev) -> None:
        if ev.button() == Qt.MouseButton.LeftButton and self.isSliderDown():
            self.setSliderDown(False)  # emits sliderReleased
            ev.accept()
            return
        super().mouseReleaseEvent(ev)

    def mouseMoveEvent(self, ev) -> None:
        if self.maximum() > self.minimum() and self.width() > 0:
            pos_x = ev.position().x()
            ms_val = self._value_at(pos_x)
            if self.isSliderDown():
                self.setSliderPosition(ms_val)
            self.hover_position.emit(ms_val)
            if self.shows_tooltip:
                global_pos = self.mapToGlobal(QPoint(int(pos_x), -25))
                QToolTip.showText(global_pos, self.text_at(ms_val), self)
            if self.isSliderDown():
                ev.accept()
                return
        super().mouseMoveEvent(ev)

    def leaveEvent(self, ev) -> None:
        QToolTip.hideText()
        self.hover_ended.emit()
        super().leaveEvent(ev)

    def set_chapters(self, chapters: list[Chapter]) -> None:
        self.chapters = chapters
        self.update()

    def text_at(self, position_ms: int) -> str:
        """Time, and the chapter if there is one."""
        index = chapter_index_at(self.chapters, position_ms)
        title = self.chapters[index].title if index >= 0 else ""
        return format_time_ms(position_ms) + (f"  {title}" if title else "")

    def paintEvent(self, ev) -> None:
        super().paintEvent(ev)
        span = self.maximum() - self.minimum()
        if not self.chapters or span <= 0:
            return
        painter = QPainter(self)
        color = QColor(OSD_ICON_COLOR)
        middle = self.height() // 2
        for chapter in self.chapters:
            if self.minimum() < chapter.start_ms < self.maximum():
                x = (chapter.start_ms - self.minimum()) * self.width() // span
                painter.fillRect(x, middle - 5, 2, 10, color)
        painter.end()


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
    subtitle_track_selected = Signal(int)  # external index, -1 for off, -2 for load external
    embedded_subtitle_track_selected = Signal(int)  # embedded QMediaPlayer subtitle track index
    chapter_selected = Signal(int)  # index
    audio_track_selected = Signal(int)  # embedded QMediaPlayer audio track index
    subtitle_delay_delta_requested = Signal(int)  # ms delta (e.g. -100, +100)
    subtitle_delay_reset_requested = Signal()
    ab_loop_set_a_requested = Signal()
    ab_loop_set_b_requested = Signal()
    ab_loop_clear_requested = Signal()
    info_clicked = Signal()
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
        self._ab_a_ms: Optional[int] = None
        self._ab_b_ms: Optional[int] = None
        self._ab_active: bool = False
        self._audio_tracks: list[str] = []
        self._active_audio_track: int = -1
        self._ext_sub_tracks: list[str] = []
        self._active_ext_sub_track: int = -1
        self._emb_sub_tracks: list[str] = []
        self._active_emb_sub_track: int = -1
        self._sub_delay_ms: int = 0
        self._facts: str = ""
        self._chapters: list[Chapter] = []
        self.setObjectName("VideoOsdControls")
        # The HUD is always dark (it sits over video, like QuickTime); its accent and its
        # popup menu follow the theme.
        bind_style(self, f"""
            QFrame#VideoOsdControls {{{{
                background-color: {OSD_BACKGROUND};
                border: 1px solid rgba(255, 255, 255, 0.12);
                border-radius: 12px;
                padding: 6px 12px;
            }}}}
            QLabel {{{{
                color: #E2E8F0;
                font-size: {font_px('footnote')}px;
            }}}}
            QToolButton#ToolbarOverflowButton {{{{
                background: transparent;
                border: none;
                color: {OSD_ICON_COLOR};
            }}}}
            QPushButton {{{{
                background-color: rgba(255, 255, 255, 0.08);
                color: {OSD_ICON_COLOR};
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
        self.lbl_facts = QLabel(self)
        self.lbl_facts.setTextFormat(Qt.TextFormat.PlainText)
        self.lbl_facts.hide()
        time_row.addWidget(self.lbl_facts)
        layout.addLayout(time_row)

        # Main controls row (in its own widget so it can overflow into a chevron menu)
        self.ctrl_widget = QWidget(self)
        ctrl_row = QHBoxLayout(self.ctrl_widget)
        ctrl_row.setContentsMargins(0, 0, 0, 0)
        ctrl_row.setSpacing(space("sm"))

        def icon_button(icon: str, slot) -> QPushButton:
            button = QPushButton(self.ctrl_widget)
            button.setIcon(osd_icon(icon))
            button.setProperty("osd_icon", icon)
            button.setFocusPolicy(Qt.FocusPolicy.NoFocus)
            if slot is not None:
                button.clicked.connect(slot)
            return button

        # Left playback navigation
        self.btn_prev = icon_button("skip-back", self.prev_video_clicked.emit)
        self.btn_rewind = icon_button("rewind", lambda: self.skip_relative_requested.emit(-10000))
        self.btn_play_pause = icon_button("play", self.play_pause_clicked.emit)
        self.btn_forward = icon_button("fast-forward", lambda: self.skip_relative_requested.emit(10000))
        self.btn_next = icon_button("skip-forward", self.next_video_clicked.emit)
        for button in (self.btn_prev, self.btn_rewind, self.btn_play_pause, self.btn_forward, self.btn_next):
            ctrl_row.addWidget(button)

        # Volume controls
        self.btn_volume = icon_button("volume-2", self.mute_toggled.emit)
        self.volume_slider = QSlider(Qt.Orientation.Horizontal, self.ctrl_widget)
        self.volume_slider.setRange(0, 100)
        self.volume_slider.setValue(100)
        self.volume_slider.setFixedWidth(70)
        self.volume_slider.valueChanged.connect(self.volume_changed.emit)
        ctrl_row.addWidget(self.btn_volume)
        ctrl_row.addWidget(self.volume_slider)
        ctrl_row.addStretch()

        # Advanced tools (Speed, A-B Loop, Audio Tracks, Subtitles, Loop, Rotate, Aspect, Snapshot, Info, Playlist, Fullscreen)
        self.btn_speed = QPushButton("1x", self.ctrl_widget)
        self.btn_speed.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self._setup_speed_menu()
        ctrl_row.addWidget(self.btn_speed)

        self.btn_ab_loop = QPushButton("A-B", self.ctrl_widget)
        self.btn_ab_loop.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.ab_loop_menu = QMenu(self)
        self.btn_ab_loop.setMenu(self.ab_loop_menu)
        self._rebuild_ab_loop_menu()
        ctrl_row.addWidget(self.btn_ab_loop)

        self.btn_chapters = icon_button("view-list-details", None)
        self.chapters_menu = QMenu(self)
        self.btn_chapters.setMenu(self.chapters_menu)
        self.btn_chapters.hide()
        ctrl_row.addWidget(self.btn_chapters)

        self.btn_audio_tracks = icon_button("panel-audio", None)
        self.audio_tracks_menu = QMenu(self)
        self.btn_audio_tracks.setMenu(self.audio_tracks_menu)
        self.update_audio_tracks_menu([], -1)
        ctrl_row.addWidget(self.btn_audio_tracks)

        self.btn_subtitles = icon_button("captions", None)
        self.subtitles_menu = QMenu(self)
        self.btn_subtitles.setMenu(self.subtitles_menu)
        ctrl_row.addWidget(self.btn_subtitles)

        self.btn_loop = icon_button("arrow-right", self.loop_mode_toggled.emit)
        self.btn_rotate = icon_button("viewer-rotate-cw", self.rotate_clicked.emit)
        self.btn_aspect = icon_button("ratio", self.aspect_ratio_clicked.emit)
        self.btn_snapshot = icon_button("camera", self.snapshot_clicked.emit)
        self.btn_info = icon_button("document-properties", self.info_clicked.emit)
        self.btn_playlist = icon_button("list-video", self.playlist_clicked.emit)
        self.btn_fullscreen = icon_button("maximize", self.fullscreen_toggled.emit)
        for button in (self.btn_loop, self.btn_rotate, self.btn_aspect, self.btn_snapshot,
                       self.btn_info, self.btn_playlist, self.btn_fullscreen):
            ctrl_row.addWidget(button)

        layout.addWidget(self.ctrl_widget)

        from ..overflow_toolbar import OverflowController
        self._overflow = OverflowController(
            self.ctrl_widget, pinned=[self.btn_play_pause, self.btn_volume, self.volume_slider])
        self.retranslate_ui()

    def _set_icon(self, button: QPushButton, icon: str) -> None:
        button.setIcon(osd_icon(icon))
        button.setProperty("osd_icon", icon)

    def _setup_speed_menu(self) -> None:
        menu = QMenu(self)
        speeds = [0.5, 0.75, 1.0, 1.25, 1.5, 2.0]
        for spd in speeds:
            act = menu.addAction(format_speed(spd))
            act.triggered.connect(lambda checked=False, s=spd: self._on_speed_selected(s))
        self.btn_speed.setMenu(menu)

    def _on_speed_selected(self, spd: float) -> None:
        self.set_speed_display(spd)
        self.speed_changed.emit(spd)

    def set_speed_display(self, spd: float) -> None:
        self.btn_speed.setText(format_speed(spd))

    def set_play_state(self, playing: bool) -> None:
        self._is_playing = bool(playing)
        self._set_icon(self.btn_play_pause, "pause" if self._is_playing else "play")
        label = tr("Pause") if self._is_playing else tr("Play")
        self.btn_play_pause.setAccessibleName(label)
        self.btn_play_pause.setToolTip(safe_tr("%s (Space)", label))

    def set_loop_mode(self, mode: str) -> None:
        """Update loop button glyph, tooltip, and tracked state."""
        self._loop_mode = mode
        if mode == "single":
            self._set_icon(self.btn_loop, "repeat-1")
            tip = tr("Loop: Single Track (L)")
        elif mode == "playlist":
            self._set_icon(self.btn_loop, "repeat")
            tip = tr("Loop: Entire Playlist (L)")
        elif mode == "none":
            self._set_icon(self.btn_loop, "arrow-right")
            tip = tr("Loop: Off (L)")
        else:
            tip = tr("Loop Mode: Off (L)")
        self.btn_loop.setToolTip(tip)
        self.btn_loop.setAccessibleName(tip)

    def set_volume_display(self, vol: int, muted: bool = False) -> None:
        if not self.volume_slider.isSliderDown():
            self.volume_slider.setValue(vol)
        if muted or vol == 0:
            self._set_icon(self.btn_volume, "volume-x")
        elif vol < 40:
            self._set_icon(self.btn_volume, "volume-1")
        else:
            self._set_icon(self.btn_volume, "volume-2")

    def update_time(self, position_ms: int, duration_ms: int) -> None:
        dur = max(0, int(duration_ms))
        pos = max(0, int(position_ms))
        if dur != self.progress_slider.maximum():
            self.progress_slider.setRange(0, dur)
            self.lbl_total_time.setText(format_time_ms(dur))
        if not self.progress_slider.isSliderDown():
            self.progress_slider.setValue(pos)
        self.lbl_current_time.setText(format_time_ms(pos))

    def _rebuild_ab_loop_menu(self) -> None:
        self.ab_loop_menu.clear()
        act_a = self.ab_loop_menu.addAction(tr("Set Loop Point A ([)"))
        act_a.triggered.connect(self.ab_loop_set_a_requested.emit)
        act_b = self.ab_loop_menu.addAction(tr("Set Loop Point B (])"))
        act_b.triggered.connect(self.ab_loop_set_b_requested.emit)
        self.ab_loop_menu.addSeparator()
        act_clear = self.ab_loop_menu.addAction(tr("Clear A-B Loop (\\)"))
        act_clear.setEnabled(self._ab_a_ms is not None or self._ab_b_ms is not None)
        act_clear.triggered.connect(self.ab_loop_clear_requested.emit)

    def set_ab_loop_display(
        self,
        a_ms: Optional[int],
        b_ms: Optional[int],
        active: bool,
    ) -> None:
        """Update the A-B loop button badge and menu enabled states."""
        self._ab_a_ms = a_ms
        self._ab_b_ms = b_ms
        self._ab_active = bool(active)
        if active and a_ms is not None and b_ms is not None:
            self.btn_ab_loop.setText(f"A-B {format_time_ms(a_ms)}-{format_time_ms(b_ms)}")
            self.btn_ab_loop.setStyleSheet(
                "background-color: rgba(10, 132, 255, 0.45); border-color: rgba(10, 132, 255, 0.85);"
            )
        elif a_ms is not None:
            self.btn_ab_loop.setText(f"A:{format_time_ms(a_ms)}")
            self.btn_ab_loop.setStyleSheet(
                "background-color: rgba(255, 159, 10, 0.35); border-color: rgba(255, 159, 10, 0.75);"
            )
        else:
            self.btn_ab_loop.setText("A-B")
            self.btn_ab_loop.setStyleSheet("")
        self._rebuild_ab_loop_menu()

    def set_chapters(self, chapters: list[Chapter]) -> None:
        """Fill the chapter menu and mark the chapters on the timeline."""
        self._chapters = list(chapters)
        self.chapters_menu.clear()
        for index, chapter in enumerate(chapters):
            title = (chapter.title or f"{tr('Chapters')} {index + 1}").replace("&", "&&")
            action = self.chapters_menu.addAction(f"{format_time_ms(chapter.start_ms)}   {title}")
            action.setCheckable(True)
            action.triggered.connect(lambda checked=False, i=index: self.chapter_selected.emit(i))
        self._overflow.set_widget_visible(self.btn_chapters, bool(chapters))
        self.progress_slider.set_chapters(self._chapters)

    def set_video_mode(self, is_video: bool) -> None:
        """Audio has no use for the buttons that concern the picture."""
        for button in (self.btn_rotate, self.btn_aspect, self.btn_snapshot, self.btn_subtitles, self.btn_fullscreen):
            self._overflow.set_widget_visible(button, is_video)

    def set_active_chapter(self, active: int) -> None:
        for index, action in enumerate(self.chapters_menu.actions()):
            action.setChecked(index == active)

    def set_facts(self, text: str, explanation: str = "") -> None:
        """Codec, bit rate and tracks, shown beside the times if there is room."""
        self._facts = text
        self.lbl_facts.setText(text)
        self.lbl_facts.setToolTip(explanation)
        self._show_facts()

    def _show_facts(self) -> None:
        self.lbl_facts.setVisible(bool(self._facts) and self.width() >= FACTS_MIN_WIDTH)

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        self._show_facts()

    def update_audio_tracks_menu(self, tracks: list[str], active_index: int) -> None:
        """Populate embedded audio track menu."""
        self._audio_tracks = list(tracks)
        self._active_audio_track = active_index
        self.audio_tracks_menu.clear()
        if not tracks:
            empty_act = self.audio_tracks_menu.addAction(tr("Default Audio Track"))
            empty_act.setEnabled(False)
            return
        for idx, track_name in enumerate(tracks):
            act = self.audio_tracks_menu.addAction(track_name)
            act.setCheckable(True)
            act.setChecked(active_index == idx)
            act.triggered.connect(lambda checked=False, i=idx: self.audio_track_selected.emit(i))

    def update_subtitles_menu(
        self,
        tracks: list[str],
        active_index: int,
        *,
        embedded_tracks: Optional[list[str]] = None,
        active_embedded_index: int = -1,
        delay_ms: int = 0,
    ) -> None:
        """Populate subtitle menu with Off, embedded tracks, external tracks, and timing delay controls."""
        self._ext_sub_tracks = list(tracks)
        self._active_ext_sub_track = active_index
        if embedded_tracks is not None:
            self._emb_sub_tracks = list(embedded_tracks)
            self._active_emb_sub_track = active_embedded_index
        self._sub_delay_ms = int(delay_ms)

        self.subtitles_menu.clear()

        # Disable subtitle option
        off_act = self.subtitles_menu.addAction(tr("Off"))
        off_act.setCheckable(True)
        off_act.setChecked(active_index == -1 and self._active_emb_sub_track == -1)
        off_act.triggered.connect(lambda: self.subtitle_track_selected.emit(-1))

        if self._emb_sub_tracks:
            self.subtitles_menu.addSeparator()
            hdr = self.subtitles_menu.addAction(tr("Embedded Subtitles"))
            hdr.setEnabled(False)
            for idx, track_name in enumerate(self._emb_sub_tracks):
                act = self.subtitles_menu.addAction(track_name)
                act.setCheckable(True)
                act.setChecked(self._active_emb_sub_track == idx)
                act.triggered.connect(
                    lambda checked=False, i=idx: self.embedded_subtitle_track_selected.emit(i)
                )

        if tracks:
            self.subtitles_menu.addSeparator()
            for idx, track_name in enumerate(tracks):
                act = self.subtitles_menu.addAction(track_name)
                act.setCheckable(True)
                act.setChecked(active_index == idx)
                act.triggered.connect(lambda checked=False, i=idx: self.subtitle_track_selected.emit(i))

        self.subtitles_menu.addSeparator()
        delay_sign = f"{self._sub_delay_ms:+d}" if self._sub_delay_ms != 0 else "0"
        delay_info = self.subtitles_menu.addAction(safe_tr("Subtitle Delay: %s ms", delay_sign))
        delay_info.setEnabled(False)
        earlier_act = self.subtitles_menu.addAction(tr("Subtitle Earlier -100 ms (G)"))
        earlier_act.triggered.connect(lambda: self.subtitle_delay_delta_requested.emit(-100))
        later_act = self.subtitles_menu.addAction(tr("Subtitle Later +100 ms (H)"))
        later_act.triggered.connect(lambda: self.subtitle_delay_delta_requested.emit(100))
        reset_delay_act = self.subtitles_menu.addAction(tr("Reset Subtitle Delay"))
        reset_delay_act.setEnabled(self._sub_delay_ms != 0)
        reset_delay_act.triggered.connect(self.subtitle_delay_reset_requested.emit)

        self.subtitles_menu.addSeparator()
        load_act = self.subtitles_menu.addAction(tr("Load External Subtitle..."))
        load_act.triggered.connect(lambda: self.subtitle_track_selected.emit(-2))

    def retranslate_ui(self) -> None:
        """Update translated tooltips, accessible names and labels."""
        fs_tip = tr("Fullscreen (F / ⌥↩)") if sys.platform == "darwin" else tr("Fullscreen (F / Alt+Enter)")
        for button, tip in (
            (self.btn_prev, tr("Previous Video (Page Up)")),
            (self.btn_rewind, tr("Rewind 10s (Left Arrow)")),
            (self.btn_forward, tr("Forward 10s (Right Arrow)")),
            (self.btn_next, tr("Next Video (Page Down)")),
            (self.btn_volume, tr("Mute / Unmute (M)")),
            (self.btn_speed, tr("Playback Speed (- / =)")),
            (self.btn_ab_loop, tr("A-B Loop ([ / ] / \\)")),
            (self.btn_chapters, tr("Chapters")),
            (self.btn_audio_tracks, tr("Audio Tracks")),
            (self.btn_subtitles, tr("Subtitles (C / V, Delay G / H)")),
            (self.btn_rotate, tr("Rotate 90° (R)")),
            (self.btn_aspect, tr("Aspect Ratio (A)")),
            (self.btn_snapshot, tr("Capture Snapshot (S)")),
            (self.btn_info, tr("Media Information (I)")),
            (self.btn_playlist, tr("Directory Playlist")),
            (self.btn_fullscreen, fs_tip),
        ):
            button.setToolTip(tip)
            button.setAccessibleName(tip)
        self._rebuild_ab_loop_menu()
        active = next((i for i, action in enumerate(self.chapters_menu.actions()) if action.isChecked()), -1)
        self.set_chapters(self._chapters)
        self.set_active_chapter(active)
        self.update_audio_tracks_menu(self._audio_tracks, self._active_audio_track)
        self.update_subtitles_menu(
            self._ext_sub_tracks,
            self._active_ext_sub_track,
            embedded_tracks=self._emb_sub_tracks,
            active_embedded_index=self._active_emb_sub_track,
            delay_ms=self._sub_delay_ms,
        )
        self._overflow.retranslate_ui()
        self.set_play_state(self._is_playing)
        self.set_loop_mode(self._loop_mode)
