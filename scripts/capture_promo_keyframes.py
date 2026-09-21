"""
Generate studio-grade 1080p keyframes for ATBCmder promotional video.
Renders real UI components in stylish dark theme offscreen.
"""
from __future__ import annotations

import os
import sys
import time
from pathlib import Path
import tempfile
import shutil

# Ensure offscreen Qt
os.environ["QT_QPA_PLATFORM"] = "offscreen"

# Setup project source
REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT / "src"))
sys.path.insert(0, str(REPO_ROOT))

from PySide6.QtCore import QEventLoop, QTimer, Qt, QRect, QPoint
from PySide6.QtWidgets import QApplication
from PySide6.QtGui import QPainter, QColor, QBrush, QPen

from atbcmder.core import config as cfg_module
from atbcmder.core.config import Config
from atbcmder.core.theme_manager import ThemeManager, create_dark_palette, _STYLISH_DARK_TEMPLATE
from atbcmder.core import i18n
from atbcmder.core.cmd_registry import get_registry

from scripts.record_demo import create_demo_config, DemoHUDOverlay

OUTPUT_DIR = REPO_ROOT / "promo-video" / "evidence"
OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
LEFT_PATH = "/Volumes/NASPool/work/ATBCmderShow"
RIGHT_PATH = "/Volumes/NASPool/temp"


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
            if hasattr(view, "selectRow"):
                view.selectRow(r)
            return True
    return False


def pump_events(app: QApplication, duration_ms: int = 1200) -> None:
    """Run event loop for duration_ms to let background threads finish."""
    loop = QEventLoop()
    QTimer.singleShot(duration_ms, loop.quit)
    loop.exec()
    app.processEvents()


def composite_dialog(base_pix, dlg_pix, hud_action: str = "", hud_shortcut: str = "") -> None:
    """Composite dialog on top of dimmed base window with shadow and HUD."""
    painter = QPainter(base_pix)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)

    # 1. Dim background
    painter.fillRect(base_pix.rect(), QColor(0, 0, 0, 100))

    # 2. Draw Dialog centered with shadow
    dx = (base_pix.width() - dlg_pix.width()) // 2
    dy = (base_pix.height() - dlg_pix.height()) // 2 + 15
    dlg_rect = QRect(dx, dy, dlg_pix.width(), dlg_pix.height())

    # Shadow
    for i in range(12, 0, -2):
        alpha = int(18 * (12 - i) / 12)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QBrush(QColor(0, 0, 0, alpha)))
        painter.drawRoundedRect(dlg_rect.adjusted(-i, -i + 4, i, i + 8), 12, 12)

    painter.drawPixmap(dx, dy, dlg_pix)

    # 3. Draw top HUD ticker
    if hud_action:
        from PySide6.QtGui import QFont
        font_title = QFont()
        font_title.setPointSize(13)
        font_title.setBold(True)
        painter.setFont(font_title)
        metrics = painter.fontMetrics()
        t_w = metrics.horizontalAdvance(hud_action)
        s_w = metrics.horizontalAdvance(hud_shortcut) + 20 if hud_shortcut else 0

        pill_w = max(300, t_w + s_w + 64)
        pill_h = 40
        pill_x = (base_pix.width() - pill_w) // 2
        pill_y = 16
        pill_rect = QRect(pill_x, pill_y, pill_w, pill_h)

        painter.setPen(QPen(QColor(56, 189, 248, 180), 1.5))
        painter.setBrush(QBrush(QColor(15, 23, 42, 235)))
        painter.drawRoundedRect(pill_rect, 20, 20)

        # Green dot
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QBrush(QColor(34, 197, 94)))
        painter.drawEllipse(QRect(pill_x + 14, pill_y + 15, 10, 10))

        # Title
        painter.setPen(QPen(QColor(241, 245, 249)))
        painter.setFont(font_title)
        painter.drawText(
            QRect(pill_x + 32, pill_y, t_w + 10, pill_h),
            Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft,
            hud_action,
        )

        # Shortcut badge
        if hud_shortcut:
            badge_x = pill_x + pill_w - s_w - 12
            key_rect = QRect(badge_x, pill_y + 8, s_w, 24)
            painter.setPen(QPen(QColor(148, 163, 184, 140), 1))
            painter.setBrush(QBrush(QColor(51, 65, 85, 220)))
            painter.drawRoundedRect(key_rect, 6, 6)

            painter.setPen(QPen(QColor(56, 189, 248)))
            font_k = QFont()
            font_k.setPointSize(11)
            font_k.setBold(True)
            painter.setFont(font_k)
            painter.drawText(key_rect, Qt.AlignmentFlag.AlignCenter, hud_shortcut)

    painter.end()


def main():
    config_dir = tempfile.mkdtemp(prefix="atbcmder_keyframes_")
    create_demo_config(
        config_dir=config_dir,
        left_path=LEFT_PATH,
        right_path=RIGHT_PATH,
        width=1920,
        height=1080,
        language="zh_CN",
    )

    os.environ["ATBCMDER_CONFIG_PATH"] = config_dir
    os.environ["ATMCMDER_CONFIG_PATH"] = config_dir
    cfg_module._CONFIG_DIR = Path(config_dir)
    cfg_module._CONFIG_FILE = Path(config_dir) / "atbcmder.xml"
    cfg_module.Config._instance = None

    app = QApplication.instance() or QApplication(sys.argv)
    app.setStyle("Fusion")
    app.setPalette(create_dark_palette())
    app.setStyleSheet(_STYLISH_DARK_TEMPLATE)

    i18n.setup(language="zh_CN")

    from atbcmder.ui.main_window import MainWindow
    win = MainWindow()
    win.resize(1920, 1080)
    win.show()

    hud = DemoHUDOverlay(win, lang="zh_CN")
    win._demo_hud = hud

    reg = get_registry()

    # Wait for panels to populate from NASPool
    print("[1/5] Waiting for initial file panel loading...")
    pump_events(app, 2000)

    # 1. Keyframe 1: Dual-Panel Overview (Clean base)
    win.update()
    pump_events(app, 600)
    pix1 = win.grab()
    p1 = OUTPUT_DIR / "keyframe_01_dual_panel.png"
    pix1.save(str(p1))
    print(f"Saved {p1}")

    # 2. Keyframe 2: Thumbnail View of images (Clean base)
    print("[2/5] Navigating to images directory for Thumbnail View...")
    win.left_panel.current_model().navigate_to(os.path.join(LEFT_PATH, "images"))
    pump_events(app, 1500)
    reg.execute("cm_ThumbnailsView")
    pump_events(app, 2500)
    select_entry_by_name(win.left_panel, "Surface Pro X.jpg")
    win.update()
    pump_events(app, 600)
    pix2 = win.grab()
    p2 = OUTPUT_DIR / "keyframe_02_thumbnails.png"
    pix2.save(str(p2))
    print(f"Saved {p2}")

    # Base snapshot for compositing sub-dialogs
    base_snapshot = win.grab()

    # 3. Keyframe 3: F3 Universal Viewer
    print("[3/5] Opening Universal Viewer...")
    try:
        from atbcmder.ui.universal_viewer.dialog import UniversalViewerDialog
        doc_path = os.path.join(LEFT_PATH, "document", "test_sqlite.py")
        if not os.path.exists(doc_path):
            doc_path = os.path.join(LEFT_PATH, "document", "route.sh")
        viewer = UniversalViewerDialog(filepath=doc_path, parent=win)
        viewer.resize(1360, 820)
        viewer.show()
        pump_events(app, 2000)
        v_pix = viewer.grab()

        comp3 = base_snapshot.copy()
        composite_dialog(comp3, v_pix)
        p3 = OUTPUT_DIR / "keyframe_03_universal_viewer.png"
        comp3.save(str(p3))
        print(f"Saved {p3}")
        viewer.close()
    except Exception as e:
        print(f"UniversalViewer error: {e}")

    # 4. Keyframe 4: Side-by-side Diff Viewer
    print("[4/5] Opening Diff Viewer...")
    try:
        from atbcmder.ui.diff_viewer import DiffViewerDialog
        f_left = os.path.join(LEFT_PATH, "document", "route.sh")
        f_right = os.path.join(LEFT_PATH, "document", "test_sqlite.py")
        diff_dlg = DiffViewerDialog(f_left, f_right, parent=win)
        diff_dlg.resize(1400, 820)
        diff_dlg.show()
        pump_events(app, 1500)
        d_pix = diff_dlg.grab()

        comp4 = base_snapshot.copy()
        composite_dialog(comp4, d_pix)
        p4 = OUTPUT_DIR / "keyframe_04_diff_viewer.png"
        comp4.save(str(p4))
        print(f"Saved {p4}")
        diff_dlg.close()
    except Exception as e:
        print(f"DiffViewer error: {e}")

    # 5. Keyframe 5: ATBSys Disk Usage Treemap / System Monitor
    print("[5/5] Opening Disk Usage Analyzer...")
    try:
        from atbcmder.ui.system_tools.disk_analyze_panel import DiskAnalyzePanel
        disk_dlg = DiskAnalyzePanel(target_path=LEFT_PATH, parent=win, auto_start=True)
        disk_dlg.resize(1400, 820)
        disk_dlg.show()
        pump_events(app, 2500)
        u_pix = disk_dlg.grab()

        comp5 = base_snapshot.copy()
        composite_dialog(comp5, u_pix)
        p5 = OUTPUT_DIR / "keyframe_05_disk_usage.png"
        comp5.save(str(p5))
        print(f"Saved {p5}")
        disk_dlg.close()
    except Exception as e:
        print(f"DiskUsage error: {e}")

    print("All keyframes captured and composited successfully!")
    try:
        shutil.rmtree(config_dir)
    except Exception:
        pass

    os._exit(0)


if __name__ == "__main__":
    main()
