"""
Automated Demo Recording and Showcase Script for ATBCmder.

Drives the interactive onboarding tutorial alongside real file operations
(copy, thumbnails, F3 viewer, F4 editor, dual panels) inside a 1080p sandboxed
environment for screen recording and promotional video editing.
"""

from __future__ import annotations

import argparse
import os
import shutil
import sys
from pathlib import Path
from typing import Callable, Optional

from PySide6.QtCore import QEvent, QObject, QPoint, QRect, QRectF, QSize, Qt, QTimer
from PySide6.QtGui import QBrush, QColor, QFont, QPainter, QPen
from PySide6.QtWidgets import QWidget

DEMO_ARTIFACT_NAMES = {
    "demo_project",
    "ATBCmderScreenshot.zip",
}


class DemoHUDOverlay(QWidget):
    """
    Non-blocking transparent HUD overlay displaying:
    1. Pre-recording countdown in the center of the window.
    2. Subtle top-right recording / paused badge.
    """

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        self.setAttribute(Qt.WidgetAttribute.WA_NoSystemBackground, True)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)

        self._countdown_remaining: int = 0
        self._on_countdown_finished: Optional[Callable[[], None]] = None
        self._countdown_timer: QTimer = QTimer(self)
        self._countdown_timer.timeout.connect(self._on_countdown_tick)

        self._is_paused: bool = False
        self._status_text: str = ""

        if parent:
            self.setGeometry(parent.rect())
            parent.installEventFilter(self)

        self.hide()

    def eventFilter(self, watched: QObject, event: QEvent) -> bool:
        if watched is self.parent() and event.type() == QEvent.Type.Resize:
            if isinstance(self.parent(), QWidget):
                self.setGeometry(self.parent().rect())
        return super().eventFilter(watched, event)

    def start_countdown(
        self,
        seconds: int = 5,
        on_finished: Optional[Callable[[], None]] = None,
        tick_ms: int = 1000,
    ) -> None:
        """Start the countdown timer, rendering on-screen digits before callback."""
        if seconds <= 0:
            if on_finished:
                on_finished()
            return

        self._countdown_remaining = seconds
        self._on_countdown_finished = on_finished
        self.show()
        self.update()
        self._countdown_timer.start(tick_ms)

    def _on_countdown_tick(self) -> None:
        self._countdown_remaining -= 1
        if self._countdown_remaining <= 0:
            self._countdown_timer.stop()
            if not self._is_paused:
                self.hide()
            self.update()
            if self._on_countdown_finished:
                cb = self._on_countdown_finished
                self._on_countdown_finished = None
                cb()
        else:
            self.update()

    def set_paused(self, paused: bool) -> None:
        """Toggle paused state and display pause pill badge."""
        self._is_paused = paused
        if paused:
            self.show()
        elif self._countdown_remaining <= 0:
            self.hide()
        self.update()

    def set_status_text(self, text: str) -> None:
        self._status_text = text
        self.update()

    def paintEvent(self, event: QEvent) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)

        # 1. Paint center countdown card if active
        if self._countdown_remaining > 0:
            center_x = self.width() // 2
            center_y = self.height() // 2
            card_w = 400
            card_h = 240
            card_rect = QRect(center_x - card_w // 2, center_y - card_h // 2, card_w, card_h)

            # Dark translucent card background
            painter.setPen(QPen(QColor(255, 255, 255, 50), 2))
            painter.setBrush(QBrush(QColor(15, 23, 42, 220)))  # slate-900 with alpha
            painter.drawRoundedRect(card_rect, 16, 16)

            # Subtitle
            painter.setPen(QPen(QColor(148, 163, 184, 240)))  # slate-400
            font_sub = QFont()
            font_sub.setPointSize(16)
            font_sub.setBold(True)
            painter.setFont(font_sub)
            painter.drawText(
                QRect(card_rect.left(), card_rect.top() + 30, card_w, 36),
                Qt.AlignmentFlag.AlignCenter,
                "准备录制 · 即将开拍",
            )

            # Big countdown digit
            painter.setPen(QPen(QColor(56, 189, 248, 255)))  # sky-400
            font_digit = QFont()
            font_digit.setPointSize(68)
            font_digit.setBold(True)
            painter.setFont(font_digit)
            painter.drawText(
                QRect(card_rect.left(), card_rect.top() + 75, card_w, 110),
                Qt.AlignmentFlag.AlignCenter,
                str(self._countdown_remaining),
            )

            # Bottom hint
            painter.setPen(QPen(QColor(100, 116, 139, 200)))
            font_hint = QFont()
            font_hint.setPointSize(12)
            painter.setFont(font_hint)
            painter.drawText(
                QRect(card_rect.left(), card_rect.bottom() - 35, card_w, 25),
                Qt.AlignmentFlag.AlignCenter,
                "请在录屏软件中开启录制",
            )

        # 2. Paint paused badge if paused
        if self._is_paused:
            badge_w = 260
            badge_h = 42
            badge_rect = QRect(self.width() - badge_w - 24, 20, badge_w, badge_h)

            painter.setPen(QPen(QColor(239, 68, 68, 180), 1.5))  # red-500 border
            painter.setBrush(QBrush(QColor(30, 41, 59, 230)))
            painter.drawRoundedRect(badge_rect, 21, 21)

            painter.setPen(QPen(QColor(248, 113, 113)))
            font_badge = QFont()
            font_badge.setPointSize(13)
            font_badge.setBold(True)
            painter.setFont(font_badge)
            painter.drawText(
                badge_rect,
                Qt.AlignmentFlag.AlignCenter,
                "⏸ 录制已暂停 (按空格继续)",
            )


from dataclasses import dataclass
import time


@dataclass
class DemoAction:
    """Atomic step in the demo recording timeline."""
    name: str
    dwell_ms: int
    action_fn: Callable[[], None]


class DemoDirector(QObject):
    """
    Choreography coordinator that executes actions sequentially with
    configurable speed multiplier and interactive pause/resume/abort controls.
    """

    def __init__(
        self,
        main_window: Optional[QWidget] = None,
        speed: float = 1.0,
        hud: Optional[DemoHUDOverlay] = None,
        parent: Optional[QObject] = None,
    ) -> None:
        super().__init__(parent or main_window)
        self.main_window = main_window
        self.speed = max(0.01, speed)
        self.hud = hud

        self._queue: list[DemoAction] = []
        self._current_idx: int = -1
        self._is_running: bool = False
        self._is_paused: bool = False
        self._is_finished: bool = False

        self._step_timer: QTimer = QTimer(self)
        self._step_timer.setSingleShot(True)
        self._step_timer.timeout.connect(self._run_next_action)

        self._pending_dwell_ms: int = 0
        self._step_start_time: float = 0.0

        if main_window:
            main_window.installEventFilter(self)

    @property
    def is_paused(self) -> bool:
        return self._is_paused

    @property
    def is_finished(self) -> bool:
        return self._is_finished

    def add_action(self, name: str, dwell_ms: int, fn: Callable[[], None]) -> None:
        """Register a timed action in the queue."""
        self._queue.append(DemoAction(name=name, dwell_ms=dwell_ms, action_fn=fn))

    def start(self) -> None:
        """Begin queue execution from the first action."""
        if not self._queue:
            self._is_finished = True
            return
        self._is_running = True
        self._is_paused = False
        self._is_finished = False
        self._current_idx = -1
        self._run_next_action()

    def toggle_pause(self) -> None:
        """Toggle pause/resume state."""
        if not self._is_running or self._is_finished:
            return
        self._is_paused = not self._is_paused
        if self.hud:
            self.hud.set_paused(self._is_paused)

        now = time.time()
        if self._is_paused:
            elapsed_ms = int((now - self._step_start_time) * 1000)
            self._pending_dwell_ms = max(0, self._pending_dwell_ms - elapsed_ms)
            self._step_timer.stop()
        else:
            self._step_start_time = now
            scaled_ms = max(10, int(self._pending_dwell_ms))
            self._step_timer.start(scaled_ms)

    def abort(self) -> None:
        """Abort the demo and close the main window."""
        self._is_running = False
        self._step_timer.stop()
        if self.main_window:
            self.main_window.close()

    def eventFilter(self, watched: QObject, event: QEvent) -> bool:
        if event.type() == QEvent.Type.KeyPress:
            from PySide6.QtGui import QKeyEvent
            if isinstance(event, QKeyEvent):
                if event.key() == Qt.Key.Key_Space:
                    self.toggle_pause()
                    return True
                elif event.key() == Qt.Key.Key_Escape:
                    self.abort()
                    return True
        return super().eventFilter(watched, event)

    def _run_next_action(self) -> None:
        if self._is_paused:
            return
        self._current_idx += 1
        if self._current_idx >= len(self._queue):
            self._is_running = False
            self._is_finished = True
            return

        action = self._queue[self._current_idx]
        try:
            action.action_fn()
        except Exception as e:
            print(f"[Demo] Error executing action '{action.name}': {e}")

        scaled_ms = max(10, int(action.dwell_ms / self.speed))
        self._pending_dwell_ms = scaled_ms
        self._step_start_time = time.time()
        self._step_timer.start(scaled_ms)




def clean_demo_artifacts(target_dir: str) -> list[str]:
    """
    Safely removes only demo-generated files/directories from target_dir.

    Never deletes preexisting user files. Returns the list of paths removed.
    """
    removed: list[str] = []
    if not os.path.exists(target_dir):
        return removed

    for entry in os.listdir(target_dir):
        if entry in DEMO_ARTIFACT_NAMES or entry.startswith("demo_"):
            full_path = os.path.join(target_dir, entry)
            try:
                if os.path.isdir(full_path) and not os.path.islink(full_path):
                    shutil.rmtree(full_path)
                else:
                    os.remove(full_path)
                removed.append(full_path)
            except Exception as e:
                print(f"[Demo] Warning: could not remove artifact {full_path}: {e}")

    return removed


def create_demo_config(
    config_dir: str,
    left_path: str,
    right_path: str,
    width: int = 1920,
    height: int = 1080,
) -> str:
    """
    Generate an isolated, pristine atbcmder.xml configuration in config_dir.

    Pre-sets panel directories, window geometry, and tutorial status flags.
    """
    os.makedirs(config_dir, exist_ok=True)
    config_file = os.path.join(config_dir, "atbcmder.xml")

    xml_content = f"""<?xml version="1.0" encoding="utf-8"?>
<doublecmd>
  <panels>
    <left_path Value="{left_path}"/>
    <right_path Value="{right_path}"/>
  </panels>
  <window>
    <width Value="{width}"/>
    <height Value="{height}"/>
    <maximized Value="False"/>
  </window>
  <tutorial>
    <completed Value="False"/>
    <welcome_shown Value="True"/>
  </tutorial>
  <middle_toolbar>
    <show_toolbar Value="True"/>
  </middle_toolbar>
  <ui>
    <theme Value="stylish"/>
    <font_size Value="14"/>
  </ui>
</doublecmd>
"""
    with open(config_file, "w", encoding="utf-8") as f:
        f.write(xml_content)

    return config_file
