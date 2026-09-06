#!/usr/bin/env python3
"""Capture the real ATBCmder UI states referenced by ``docs/help``."""
from __future__ import annotations

import os
import shutil
import sys
import tempfile
import time
import zipfile
from pathlib import Path


PROJECT_ROOT = Path(__file__).resolve().parents[1]
OUTPUT_DIR = PROJECT_ROOT / "docs" / "help" / "images"

_CONFIG_DIR = Path(tempfile.mkdtemp(prefix="atbcmder-help-config-"))
os.environ["ATBCMDER_CONFIG_PATH"] = str(_CONFIG_DIR)
os.environ["ATMCMDER_CONFIG_PATH"] = str(_CONFIG_DIR)

from PySide6.QtCore import QPoint, QRect, QSize, Qt
from PySide6.QtGui import QColor, QFont, QImage, QPageSize, QPainter, QPdfWriter
from PySide6.QtWidgets import QApplication, QToolTip, QWidget

from atbcmder.core import i18n
from atbcmder.core.config import Config
from atbcmder.core.fs_model import COL_IDX
from atbcmder.ui.audio_player_dialog import AudioPlayerDialog
from atbcmder.ui.main_window import MainWindow
from atbcmder.ui.network_connection_dialog import NetworkConnectionDialog
from atbcmder.ui.options.options_dialog import OptionsDialog
from atbcmder.ui.universal_viewer import UniversalViewerDialog


APP: QApplication


def _settle(milliseconds: int = 350) -> None:
    deadline = time.monotonic() + milliseconds / 1000
    while time.monotonic() < deadline:
        APP.processEvents()
        time.sleep(0.01)
    APP.processEvents()


def _wait_for_model(window: MainWindow, timeout: float = 5.0) -> None:
    model = window.left_panel.current_model()
    deadline = time.monotonic() + timeout
    while model is not None and model.is_loading and time.monotonic() < deadline:
        APP.processEvents()
        time.sleep(0.02)
    _settle(250)


def _capture(
    widget: QWidget,
    filename: str,
    *,
    overlays: tuple[QWidget, ...] = (),
    max_size: QSize = QSize(1600, 1100),
) -> None:
    widget.raise_()
    widget.activateWindow()
    _settle()

    base = widget.grab().toImage()
    base.setDevicePixelRatio(1)
    logical_bounds = QRect(QPoint(0, 0), base.size())
    origin = widget.mapToGlobal(QPoint(0, 0))
    visible_overlays = tuple(overlay for overlay in overlays if overlay.isVisible())

    overlay_positions: list[tuple[QWidget, QPoint]] = []
    for overlay in visible_overlays:
        position = overlay.mapToGlobal(QPoint(0, 0)) - origin
        overlay_positions.append((overlay, position))
        logical_bounds = logical_bounds.united(QRect(position, overlay.size()))

    canvas = QImage(
        max(1, logical_bounds.width()),
        max(1, logical_bounds.height()),
        QImage.Format.Format_ARGB32_Premultiplied,
    )
    canvas.fill(QColor("white"))
    painter = QPainter(canvas)
    base_pos = -logical_bounds.topLeft()
    painter.drawImage(base_pos, base)
    for overlay, position in overlay_positions:
        target = position - logical_bounds.topLeft()
        overlay_image = overlay.grab().toImage()
        overlay_image.setDevicePixelRatio(1)
        painter.drawImage(target, overlay_image)
    painter.end()

    if canvas.width() > max_size.width() or canvas.height() > max_size.height():
        canvas = canvas.scaled(
            max_size,
            Qt.AspectRatioMode.KeepAspectRatio,
            Qt.TransformationMode.SmoothTransformation,
        )

    path = OUTPUT_DIR / filename
    if not canvas.save(str(path), "PNG"):
        raise RuntimeError(f"Failed to save screenshot: {path}")
    print(f"captured {filename}: {canvas.width()}x{canvas.height()}")


def _close(widget: QWidget) -> None:
    widget.close()
    widget.deleteLater()
    _settle(100)


def _create_demo_files(root: Path) -> tuple[Path, Path, list[Path]]:
    documents = root / "ATBCmder Demo"
    (documents / "Projects" / "Python Port").mkdir(parents=True)
    (documents / "Projects" / "Website").mkdir(parents=True)
    (documents / "Reference" / "Manuals").mkdir(parents=True)
    (documents / "Media" / "Artwork").mkdir(parents=True)

    files = {
        "README.txt": "ATBCmder documentation workspace\n",
        "Projects/Python Port/roadmap.md": "# Roadmap\n",
        "Projects/Python Port/release-notes.txt": "Release notes\n",
        "Projects/Website/help-index.html": "<h1>ATBCmder Help</h1>\n",
        "Reference/Manuals/keyboard-shortcuts.txt": "F3 View\nF5 Copy\n",
        "Reference/Manuals/network-setup.txt": "SFTP and WebDAV setup\n",
        "Media/Artwork/app-icon-notes.txt": "Artwork notes\n",
    }
    for relative, content in files.items():
        (documents / relative).write_text(content, encoding="utf-8")

    archive = documents / "ATBCmder-Sample.zip"
    with zipfile.ZipFile(archive, "w", zipfile.ZIP_DEFLATED) as output:
        output.writestr("Welcome.txt", "Welcome to ATBCmder Archive VFS.\n")
        output.writestr("docs/Quick Start.txt", "Open archives like folders.\n")
        output.writestr("docs/Keyboard Shortcuts.txt", "F3 View, F5 Copy, F8 Delete\n")
        output.writestr("images/preview-notes.txt", "Preview assets\n")
        output.writestr("release/CHANGELOG.md", "# Changes\n")

    pdf_path = documents / "ATBCmder-User-Guide.pdf"
    writer = QPdfWriter(str(pdf_path))
    writer.setPageSize(QPageSize(QPageSize.PageSizeId.A4))
    writer.setResolution(110)
    painter = QPainter(writer)
    title_font = QFont("Helvetica", 24, QFont.Weight.Bold)
    body_font = QFont("Helvetica", 12)
    painter.setPen(QColor("#1f2937"))
    painter.setFont(title_font)
    painter.drawText(220, 310, "ATBCmder User Guide")
    painter.setFont(body_font)
    painter.setPen(QColor("#374151"))
    lines = (
        "Fast dual-panel file management",
        "Browse local, archive, and network file systems",
        "Use F3 to preview files and F5 to copy",
        "Use Semantic Command to find files in plain language",
    )
    for index, line in enumerate(lines):
        painter.drawText(250, 520 + index * 85, f"{index + 1}.  {line}")
    painter.setPen(QColor("#2563eb"))
    painter.drawRect(205, 440, 1550, 520)
    writer.newPage()
    painter.setPen(QColor("#1f2937"))
    painter.setFont(title_font)
    painter.drawText(220, 310, "Keyboard Essentials")
    painter.setFont(body_font)
    for index, line in enumerate(("F3   View", "F4   Edit", "F5   Copy", "F6   Move", "F7   New Folder", "F8   Delete")):
        painter.drawText(300, 520 + index * 95, line)
    painter.end()

    audio_paths = [
        documents / "Morning Focus.mp3",
        documents / "Deep Work Session.flac",
        documents / "Evening Review.m4a",
    ]
    for path in audio_paths:
        path.touch()

    return documents, archive, audio_paths


def _configure(demo_path: Path) -> Config:
    cfg = Config()
    cfg.update(
        {
            "window": {"width": 1280, "height": 800, "maximized": False},
            "panels": {"left_path": str(demo_path), "right_path": str(demo_path / "Projects")},
            "ui": {"theme": "classic", "toolbar_visible": True, "cmdline_visible": True},
            "language": {"po_file": "en"},
            "semantic_filter": {
                "enabled": True,
                "templates_enabled": True,
                "gemini_api_key": "documentation-demo",
            },
            "middle_toolbar": {
                "use_classic_splitter": True,
                "button_size": 28,
                "icon_size": 20,
                "flat_buttons": False,
                "show_captions": False,
            },
        }
    )
    cfg.save()
    return cfg


def _capture_network() -> None:
    dialog = NetworkConnectionDialog()
    dialog.label_edit.setText("Documentation Server")
    dialog.scheme_combo.setCurrentText("sftp")
    dialog.host_edit.setText("files.example.com")
    dialog.port_edit.setText("22")
    dialog.user_edit.setText("demo-user")
    dialog.path_edit.setText("/shared/projects")
    dialog.remember_cb.setChecked(False)
    dialog.resize(620, 430)
    dialog.show()
    _capture(dialog, "network_vfs.png")
    _close(dialog)


def _capture_audio(audio_paths: list[Path]) -> None:
    dialog = AudioPlayerDialog([str(path) for path in audio_paths])
    dialog.resize(920, 560)
    dialog.show()
    dialog.progress_slider.setMaximum(274_000)
    dialog.progress_slider.setValue(78_000)
    dialog.time_current_label.setText("01:18")
    dialog.time_total_label.setText("04:34")
    dialog.play_btn.setText("▶")
    _capture(dialog, "audio_player.png")
    _close(dialog)


def _capture_pdf(pdf_path: Path) -> None:
    viewer = UniversalViewerDialog(str(pdf_path))
    viewer.resize(1120, 760)
    viewer.show()
    _settle(1400)
    _capture(viewer, "pdf_viewer.png")
    _close(viewer)


def _capture_language() -> None:
    dialog = OptionsDialog()
    dialog._switch_to_page("Language")
    dialog.resize(1040, 620)
    dialog.show()
    _capture(dialog, "language_settings.png")
    _close(dialog)


def _new_main_window(cfg: Config, *, middle_toolbar: bool = False) -> MainWindow:
    cfg.set("middle_toolbar", "show_toolbar", middle_toolbar)
    cfg.set("middle_toolbar", "use_classic_splitter", not middle_toolbar)
    window = MainWindow()
    window.resize(1280, 800)
    window.show()
    _wait_for_model(window)
    return window


def _capture_middle_toolbar(cfg: Config) -> None:
    window = _new_main_window(cfg, middle_toolbar=True)
    _capture(window, "middle_toolbar.png")
    _close(window)


def _capture_main_states(cfg: Config, demo_path: Path, archive: Path) -> None:
    window = _new_main_window(cfg)
    model = window.left_panel.current_model()
    if model is None:
        raise RuntimeError("Left file panel did not create a model")

    model.navigate_to(f"vfs://{archive}/")
    _wait_for_model(window)
    _capture(window, "archive_vfs.png")

    model.navigate_to(str(demo_path))
    _wait_for_model(window)
    window.cmd_FlatView(True)
    _wait_for_model(window)
    if hasattr(window, "splitter"):
        window.splitter.setSizes([820, 460])
    view = window.left_panel.current_view()
    if view is not None:
        view.setColumnHidden(COL_IDX["modified"], True)
        view.setColumnHidden(COL_IDX["permissions"], True)
        view.setColumnHidden(COL_IDX["owner"], True)
        view.setColumnHidden(COL_IDX["path"], False)
        view.setColumnWidth(COL_IDX["name"], 270)
        view.setColumnWidth(COL_IDX["ext"], 70)
        view.setColumnWidth(COL_IDX["size"], 90)
        view.setColumnWidth(COL_IDX["path"], 300)
    _settle(200)
    _capture(window, "branch_view.png")

    window.cmd_FlatView(False)
    _wait_for_model(window)
    if hasattr(window, "splitter"):
        window.splitter.setSizes([640, 640])
    for panel in (window.left_panel, window.right_panel):
        normal_view = panel.current_view()
        if normal_view is not None:
            normal_view.setColumnHidden(COL_IDX["modified"], False)
            normal_view.setColumnHidden(COL_IDX["permissions"], True)
            normal_view.setColumnHidden(COL_IDX["owner"], True)
            normal_view.setColumnHidden(COL_IDX["path"], True)
            normal_view.setColumnWidth(COL_IDX["name"], 260)
            normal_view.setColumnWidth(COL_IDX["ext"], 70)
            normal_view.setColumnWidth(COL_IDX["size"], 90)
            normal_view.setColumnWidth(COL_IDX["modified"], 170)
    window.show_semantic_filter("select files larger than 1 MB")
    _settle(500)
    _capture(
        window,
        "semantic_command.png",
        overlays=(window._semantic_completion,),
    )
    window.exit_semantic_filter()
    for panel in (window.left_panel, window.right_panel):
        panel.status_notify_label.clear()
        panel.status_notify_label.hide()

    button = window.left_panel.btn_hotlist
    tooltip_position = button.mapToGlobal(button.rect().bottomLeft() + QPoint(0, 5))
    QToolTip.showText(tooltip_position, button.toolTip(), button, button.rect(), 10_000)
    _settle(450)
    tooltip_widgets = tuple(
        candidate
        for candidate in APP.topLevelWidgets()
        if candidate.isVisible() and candidate.windowType() == Qt.WindowType.ToolTip
    )
    _capture(window, "helpful_tooltips.png", overlays=tooltip_widgets)
    QToolTip.hideText()
    _close(window)


def main() -> int:
    global APP
    APP = QApplication.instance() or QApplication(sys.argv)
    APP.setApplicationName("ATBCmder")
    APP.setApplicationDisplayName("ATBCmder")
    APP.setOrganizationName("AItoBox")
    APP.setStyle("Fusion")
    i18n.setup(language="en")
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)

    demo_root = Path("/tmp/ATBCmder Help Screenshots")
    shutil.rmtree(demo_root, ignore_errors=True)
    demo_root.mkdir(parents=True)
    try:
        demo_path, archive, audio_paths = _create_demo_files(demo_root)
        cfg = _configure(demo_path)
        _capture_network()
        _capture_audio(audio_paths)
        _capture_pdf(demo_path / "ATBCmder-User-Guide.pdf")
        _capture_language()
        _capture_middle_toolbar(cfg)
        _capture_main_states(cfg, demo_path, archive)
    finally:
        shutil.rmtree(demo_root, ignore_errors=True)
        shutil.rmtree(_CONFIG_DIR, ignore_errors=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
