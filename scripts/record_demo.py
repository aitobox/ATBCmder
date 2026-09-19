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

    def __init__(self, parent: QWidget | None = None, lang: str = "en") -> None:
        super().__init__(parent)
        self._lang: str = lang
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

        is_zh = self._lang == "zh_CN"

        # 1. Paint center countdown card if active
        if self._countdown_remaining > 0:
            center_x = self.width() // 2
            center_y = self.height() // 2
            card_w = 440 if not is_zh else 400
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
            sub_text = "准备录制 · 即将开拍" if is_zh else "Ready to Record · Starting Soon"
            painter.drawText(
                QRect(card_rect.left(), card_rect.top() + 30, card_w, 36),
                Qt.AlignmentFlag.AlignCenter,
                sub_text,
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
            hint_text = "请在录屏软件中开启录制" if is_zh else "Start screen recording in your capture app"
            painter.drawText(
                QRect(card_rect.left(), card_rect.bottom() - 35, card_w, 25),
                Qt.AlignmentFlag.AlignCenter,
                hint_text,
            )

        # 2. Paint paused badge if paused
        if self._is_paused:
            badge_text = (
                self._status_text
                if self._status_text
                else ("⏸ 录制已暂停 (按空格继续)" if is_zh else "⏸ Paused (Press Space to Resume)")
            )
            badge_w = 300 if not is_zh else 260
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
                badge_text,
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


def select_entry_by_name(panel, name: str) -> bool:
    """Highlight and select entry matching name in panel table/view."""
    model = panel.current_model()
    view = panel.current_view()
    if not model or not view:
        return False
    for r in range(model.rowCount()):
        entry = model.entry_at(r)
        if entry and entry.name == name:
            idx = model.index(r, 0)
            view.setCurrentIndex(idx)
            view.selectRow(r)
            return True
    return False


def show_tutorial_step(window, step_id: str) -> None:
    """Show the specific onboarding tutorial step in overlay."""
    engine = getattr(window, "tutorial_engine", None)
    if not engine:
        return
    for i, step in enumerate(engine._steps):
        if step.id == step_id:
            engine.current_index = i
            engine.is_running = True
            engine._show_step(i)
            break


def close_dialogs(window) -> None:
    """Close any open viewer or editor dialogs."""
    open_viewers = getattr(window, "_open_viewers", [])
    while open_viewers:
        v = open_viewers.pop()
        try:
            v.close()
        except Exception:
            pass
    open_editors = getattr(window, "_open_editors", [])
    while open_editors:
        e = open_editors.pop()
        try:
            e.close()
        except Exception:
            pass


def build_curriculum(
    director: DemoDirector,
    window,
    left_path: str,
    right_path: str,
    act_filter: Optional[int] = None,
) -> None:
    """
    Construct the sequential queue of storyboard actions across 7 acts.
    """
    from atbcmder.core.cmd_registry import get_registry
    from PySide6.QtWidgets import QApplication

    reg = get_registry()

    def run_act_1():
        director.add_action(
            "Act 1.1: Dual Panel Overview",
            2200,
            lambda: show_tutorial_step(window, "dual_panel_intro"),
        )
        director.add_action(
            "Act 1.2: Switch Panel Step",
            1200,
            lambda: show_tutorial_step(window, "dual_panel_switch"),
        )
        director.add_action(
            "Act 1.3: Switch to Right Panel",
            1800,
            lambda: reg.execute("cm_SwitchPanel"),
        )
        director.add_action(
            "Act 1.4: Switch back to Left Panel",
            1000,
            lambda: reg.execute("cm_SwitchPanel"),
        )

    def run_act_2():
        director.add_action(
            "Act 2.1: File Ops MkDir Step",
            1500,
            lambda: show_tutorial_step(window, "file_ops_mkdir"),
        )
        def _do_mkdir():
            os.makedirs(os.path.join(right_path, "demo_project"), exist_ok=True)
            window.right_panel.current_model().refresh()
            select_entry_by_name(window.right_panel, "demo_project")
        director.add_action(
            "Act 2.2: Perform Live MkDir in Right Panel",
            1800,
            _do_mkdir,
        )
        director.add_action(
            "Act 2.3: File Ops Copy Step",
            1500,
            lambda: (
                window.left_panel.set_active(True),
                show_tutorial_step(window, "file_ops_copy"),
            ),
        )
        def _do_copy():
            select_entry_by_name(window.left_panel, "ATBCmderScreenshot.zip")
            def _auto_accept():
                for top in QApplication.topLevelWidgets():
                    from atbcmder.ui.copy_dialog import CopyDialog
                    if isinstance(top, CopyDialog):
                        top.accept()
                        break
            QTimer.singleShot(600, _auto_accept)
            window.cmd_Copy()
            QTimer.singleShot(1200, lambda: window.right_panel.current_model().refresh())
        director.add_action(
            "Act 2.4: Execute Live Copy to Right Panel",
            2600,
            _do_copy,
        )
        director.add_action(
            "Act 2.5: Move & Delete Steps",
            1600,
            lambda: show_tutorial_step(window, "file_ops_move"),
        )
        director.add_action(
            "Act 2.6: Delete Step",
            1600,
            lambda: show_tutorial_step(window, "file_ops_delete"),
        )

    def run_act_3():
        director.add_action(
            "Act 3.1: Tab New Step",
            1500,
            lambda: show_tutorial_step(window, "tab_new"),
        )
        director.add_action(
            "Act 3.2: Open New Tab",
            1200,
            lambda: reg.execute("cm_NewTab"),
        )
        director.add_action(
            "Act 3.3: Navigate to Images in Tab",
            1500,
            lambda: window.left_panel.current_model().navigate_to(os.path.join(left_path, "images")),
        )
        director.add_action(
            "Act 3.4: Tab Switch Step",
            1200,
            lambda: show_tutorial_step(window, "tab_switch"),
        )
        director.add_action(
            "Act 3.5: Cycle Tab Next",
            1400,
            lambda: reg.execute("cm_NextTab"),
        )
        director.add_action(
            "Act 3.6: Cycle Tab Back",
            1400,
            lambda: reg.execute("cm_NextTab"),
        )
        director.add_action(
            "Act 3.7: Tab Close Step",
            1200,
            lambda: show_tutorial_step(window, "tab_close"),
        )
        director.add_action(
            "Act 3.8: Close Tab",
            1500,
            lambda: reg.execute("cm_CloseTab"),
        )
        director.add_action(
            "Act 3.9: Directory Bookmarks & Favtabs",
            1400,
            lambda: show_tutorial_step(window, "nav_hotlist"),
        )

    def run_act_4():
        director.add_action(
            "Act 4.1: Drive Selector Step",
            1400,
            lambda: show_tutorial_step(window, "nav_drive"),
        )
        director.add_action(
            "Act 4.2: Enter Document Subdirectory",
            1200,
            lambda: window.left_panel.current_model().navigate_to(os.path.join(left_path, "document")),
        )
        director.add_action(
            "Act 4.3: Navigate to Parent Step",
            1200,
            lambda: show_tutorial_step(window, "nav_parent"),
        )
        director.add_action(
            "Act 4.4: Go to Parent Directory",
            1500,
            lambda: reg.execute("cm_ChangeDirToParent"),
        )
        director.add_action(
            "Act 4.5: History Back Step",
            1200,
            lambda: show_tutorial_step(window, "nav_history_prev"),
        )
        director.add_action(
            "Act 4.6: History Back to Document",
            1500,
            lambda: reg.execute("cm_ViewHistoryPrev"),
        )
        director.add_action(
            "Act 4.7: Return to Left Root",
            1000,
            lambda: reg.execute("cm_ChangeDirToParent"),
        )

    def run_act_5():
        director.add_action(
            "Act 5.1: Enter Images Directory",
            1200,
            lambda: window.left_panel.current_model().navigate_to(os.path.join(left_path, "images")),
        )
        director.add_action(
            "Act 5.2: Thumbnail View Step",
            1200,
            lambda: show_tutorial_step(window, "view_thumbnails"),
        )
        director.add_action(
            "Act 5.3: Switch to Thumbnails View",
            3200,
            lambda: reg.execute("cm_ThumbnailsView"),
        )
        director.add_action(
            "Act 5.4: Flat View Step",
            1200,
            lambda: show_tutorial_step(window, "view_flat"),
        )
        director.add_action(
            "Act 5.5: Switch to Flat View",
            2200,
            lambda: reg.execute("cm_FlatView"),
        )
        director.add_action(
            "Act 5.6: Detailed Columns View Step",
            1200,
            lambda: show_tutorial_step(window, "view_columns"),
        )
        director.add_action(
            "Act 5.7: Switch to Columns View",
            1800,
            lambda: reg.execute("cm_ColumnsView"),
        )
        director.add_action(
            "Act 5.8: Horizontal / Vertical Layout Step",
            1200,
            lambda: show_tutorial_step(window, "view_layout"),
        )
        director.add_action(
            "Act 5.9: Split Horizontally",
            2000,
            lambda: reg.execute("cm_HorizontalPanels"),
        )
        director.add_action(
            "Act 5.10: Restore Vertical Split",
            1200,
            lambda: reg.execute("cm_HorizontalPanels"),
        )

    def run_act_6():
        def _show_f3():
            select_entry_by_name(window.left_panel, "Surface Pro X.jpg")
            show_tutorial_step(window, "inspect_viewer")
        director.add_action(
            "Act 6.1: F3 Universal Viewer Step",
            1200,
            _show_f3,
        )
        director.add_action(
            "Act 6.2: Open F3 Universal Viewer",
            2600,
            lambda: window.cmd_View(),
        )
        director.add_action(
            "Act 6.3: Close F3 Viewer",
            800,
            lambda: close_dialogs(window),
        )
        def _prep_f4():
            window.left_panel.current_model().navigate_to(os.path.join(left_path, "document"))
            select_entry_by_name(window.left_panel, "route.sh")
            show_tutorial_step(window, "inspect_editor")
        director.add_action(
            "Act 6.4: F4 Internal Editor Step",
            1200,
            _prep_f4,
        )
        director.add_action(
            "Act 6.5: Open F4 Internal Editor",
            2400,
            lambda: window.cmd_Edit(),
        )
        director.add_action(
            "Act 6.6: Close F4 Editor & Return to Root",
            1000,
            lambda: (
                close_dialogs(window),
                window.left_panel.current_model().navigate_to(left_path),
            ),
        )

    def run_act_7():
        director.add_action(
            "Act 7.1: Live System Status Monitor",
            2000,
            lambda: show_tutorial_step(window, "system_status"),
        )
        director.add_action(
            "Act 7.2: Disk Usage Analyzer & Tools",
            1500,
            lambda: show_tutorial_step(window, "disk_analyzer"),
        )
        director.add_action(
            "Act 7.3: Advanced Features Portal",
            1800,
            lambda: show_tutorial_step(window, "advanced_portal"),
        )
        director.add_action(
            "Act 7.4: Grand Finale Congratulations",
            3500,
            lambda: show_tutorial_step(window, "tutorial_finish"),
        )
        def _finish_demo():
            window.tutorial_engine.stop()
            if director.hud:
                is_zh = getattr(director.hud, "_lang", "en") == "zh_CN"
                msg = "🎬 录制圆满完成！按 Esc 退出。" if is_zh else "🎬 Demo Completed! Press Esc to exit."
                director.hud.set_status_text(msg)
                director.hud.set_paused(True)
        director.add_action(
            "Act 7.5: Conclude Demo",
            3000,
            _finish_demo,
        )

    acts = [
        (1, run_act_1),
        (2, run_act_2),
        (3, run_act_3),
        (4, run_act_4),
        (5, run_act_5),
        (6, run_act_6),
        (7, run_act_7),
    ]

    for act_num, act_func in acts:
        if act_filter is None or act_filter == act_num:
            act_func()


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
    language: str = "en",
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
    <language Value="{language}"/>
  </ui>
</doublecmd>
"""
    with open(config_file, "w", encoding="utf-8") as f:
        f.write(xml_content)

    return config_file


def main() -> None:
    """Main entry point for automated screencast demo."""
    parser = argparse.ArgumentParser(description="ATBCmder Automated Demo Screencast Runner")
    parser.add_argument("--countdown", type=int, default=5, help="Countdown seconds before starting (default: 5)")
    parser.add_argument("--speed", type=float, default=1.0, help="Timeline speed multiplier (e.g. 0.5 faster, 1.5 slower)")
    parser.add_argument("--act", type=int, default=None, choices=[1, 2, 3, 4, 5, 6, 7], help="Record only a specific act (1-7)")
    parser.add_argument("--no-countdown", action="store_true", help="Skip countdown and start immediately")
    parser.add_argument("--keep-temp", action="store_true", help="Do not clean up copied files in temp on exit")
    parser.add_argument("--lang", type=str, default="en", choices=["en", "zh_CN"], help="UI language (default: en)")
    parser.add_argument("--left", type=str, default="/Volumes/NASPool/work/ATBCmderShow", help="Source directory path")
    parser.add_argument("--right", type=str, default="/Volumes/NASPool/temp", help="Destination directory path")
    args = parser.parse_args()

    import tempfile
    import atexit
    from PySide6.QtWidgets import QApplication

    # 1. Prepare sandbox config directory with English default
    config_dir = tempfile.mkdtemp(prefix="atbcmder_demo_")
    create_demo_config(
        config_dir=config_dir,
        left_path=args.left,
        right_path=args.right,
        width=1920,
        height=1080,
        language=args.lang,
    )

    # 2. Pre-clean temp destination
    clean_demo_artifacts(args.right)

    def _cleanup():
        if not args.keep_temp:
            clean_demo_artifacts(args.right)
        try:
            shutil.rmtree(config_dir)
        except Exception:
            pass

    atexit.register(_cleanup)

    # 3. Environment overrides to load the sandboxed config
    os.environ["ATBCMDER_CONFIG_PATH"] = config_dir
    os.environ["ATMCMDER_CONFIG_PATH"] = config_dir

    from atbcmder.core import config as cfg_module
    cfg_module._CONFIG_DIR = Path(config_dir)
    cfg_module._CONFIG_FILE = Path(config_dir) / "atbcmder.xml"
    cfg_module.Config._instance = None

    from atbcmder.core.config import Config
    cfg = Config()

    app = QApplication.instance() or QApplication(sys.argv)

    from atbcmder.core.theme_manager import ThemeManager
    ThemeManager.instance().apply("stylish")

    from atbcmder.core import i18n
    i18n.setup(language=args.lang)

    from atbcmder.ui.main_window import MainWindow
    window = MainWindow()
    window.resize(1920, 1080)

    # Center on primary screen
    screen = app.primaryScreen()
    if screen:
        geo = screen.availableGeometry()
        x = (geo.width() - 1920) // 2
        y = (geo.height() - 1080) // 2
        window.move(max(0, x), max(0, y))

    window.show()

    hud = DemoHUDOverlay(window, lang=args.lang)
    director = DemoDirector(window, speed=args.speed, hud=hud)
    build_curriculum(director, window, args.left, args.right, act_filter=args.act)

    countdown_sec = 0 if args.no_countdown else args.countdown
    if countdown_sec <= 0:
        QTimer.singleShot(600, director.start)
    else:
        QTimer.singleShot(400, lambda: hud.start_countdown(countdown_sec, on_finished=director.start))

    ret = app.exec()
    _cleanup()
    sys.exit(ret)


if __name__ == "__main__":
    main()

