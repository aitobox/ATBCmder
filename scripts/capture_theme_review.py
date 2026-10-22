"""Capture reproducible native Qt theme review scenes with disposable settings."""
from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import platform
import tempfile
import time


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output-dir", type=Path, required=True)
    parser.add_argument("--width", type=int, default=1200)
    parser.add_argument("--height", type=int, default=800)
    parser.add_argument("--font-size", type=int, default=14)
    parser.add_argument("--language", default="zh_CN")
    parser.add_argument("--appearance", choices=("system", "light", "dark"), default="system")
    parser.add_argument("--license-state", choices=("LICENSED", "TRIAL_ACTIVE", "TRIAL_EXPIRED", "UNKNOWN"), default="LICENSED")
    parser.add_argument("--tooltip-previews", action="store_true")
    parser.add_argument("--bookmark-previews", action="store_true")
    parser.add_argument("--panel-ratio", type=float, default=0.5)
    parser.add_argument("--empty-bookmarks", action="store_true")
    args = parser.parse_args(argv)
    args.output_dir.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="atb-theme-review-") as temporary:
        root = Path(temporary)
        os.environ["ATBCMDER_CONFIG_PATH"] = str(root / "config")
        os.environ["ATMCMDER_CONFIG_PATH"] = str(root / "config")
        os.environ["ATB_LICENSE_MOCK"] = args.license_state
        from PySide6.QtCore import Qt, qVersion
        from PySide6.QtGui import QFontDatabase
        from PySide6.QtWidgets import QApplication
        from atbcmder.core.config import Config
        from atbcmder.core import i18n
        from atbcmder.core.theme_manager import ThemeManager
        from atbcmder.ui.main_window import MainWindow
        from atbcmder.ui.options.options_dialog import OptionsDialog
        app = QApplication.instance() or QApplication([])
        if args.appearance != "system":
            if platform.system() == "Darwin":
                import AppKit
                name = AppKit.NSAppearanceNameDarkAqua if args.appearance == "dark" else AppKit.NSAppearanceNameAqua
                appearance = AppKit.NSAppearance.appearanceNamed_(name)
                AppKit.NSApplication.sharedApplication().setAppearance_(appearance)
                AppKit.NSAppearance.setCurrentAppearance_(appearance)
            hints = app.styleHints()
            if hasattr(hints, "setColorScheme"):
                hints.setColorScheme(Qt.ColorScheme.Dark if args.appearance == "dark" else Qt.ColorScheme.Light)
        cfg = Config()
        cfg.set("ui", "font_size", args.font_size)
        cfg.set("ui", "theme", "stylish")
        cfg.set("tutorial", "completed", True)
        cfg.set("ui", "status_widget_visible", True)
        cfg.set("window", "splitter_ratio", args.panel_ratio)
        cfg.set("window", "panel_ratio", args.panel_ratio)
        if args.empty_bookmarks:
            from atbcmder.core.hotlist_config import HotlistConfig
            HotlistConfig().set("hotlist", "items", [])
        i18n.setup(language=args.language)
        font = QFontDatabase.systemFont(QFontDatabase.SystemFont.GeneralFont)
        font.setPointSize(args.font_size)
        app.setFont(font)
        manager = ThemeManager.instance()
        manager.apply("stylish")
        documents, archive = root / "项目资料 Documents", root / "归档 Archive"
        documents.mkdir()
        archive.mkdir()
        (documents / "设计稿 Design").mkdir()
        for name, size in (("项目说明.md", 2048), ("Quarterly Report.pdf", 125000), ("预算汇总 2026.xlsx", 28600),
                           ("Application.py", 4300), ("界面优化方案与设计说明.txt", 17500), ("Archive.zip", 85400)):
            (documents / name).write_bytes(b"x" * size)
            (archive / name).write_bytes(b"x" * (size // 2))
        from atbcmder.core.session_manager import SessionManager
        SessionManager.load = lambda *a, **kw: None
        MainWindow._show_release_notes = lambda *a, **kw: None
        MainWindow._check_for_updates_on_startup = lambda *a, **kw: None
        MainWindow._update_global_hotkey_status = lambda *a, **kw: None
        window = MainWindow()
        window._skip_app_quit = True
        window.resize(args.width, args.height)
        window.left_panel.current_model().navigate_to(str(documents))
        window.right_panel.current_model().navigate_to(str(archive))
        window.show()
        from atbcmder.platform.macos import activate_app
        activate_app()
        window.activateWindow()
        def settle(milliseconds: int = 400) -> None:
            deadline = time.monotonic() + milliseconds / 1000
            while time.monotonic() < deadline:
                app.processEvents()
                time.sleep(.01)
        settle(800)
        window._set_active_panel(window.left_panel)
        window.left_panel.current_view().setFocus()
        model = window.left_panel.current_model()
        model.set_active_row(2)
        model.toggle_selection(3)
        settle()
        for _ in range(3):
            activate_app()
            window.raise_()
            window.activateWindow()
            window.left_panel.current_view().setFocus()
            settle(200)
            if window.isActiveWindow() and window.left_panel.current_view().hasFocus():
                break
        else:
            raise RuntimeError("The review scene could not acquire window and file-view focus")
        prefix = f"{args.appearance}-{args.width}x{args.height}-{args.font_size}pt-{args.language}"
        if args.license_state != "LICENSED":
            prefix += f"-{args.license_state.lower()}"
        if args.panel_ratio != 0.5:
            prefix += f"-ratio-{args.panel_ratio:g}"
        if args.empty_bookmarks:
            prefix += "-empty-bookmarks"
        window.grab().save(str(args.output_dir / f"{prefix}-main.png"))
        window.left_panel.drive_combo.grab().save(str(args.output_dir / f"{prefix}-drive-selector.png"))
        if window._license_badge.isVisible():
            window._license_badge.grab().save(str(args.output_dir / f"{prefix}-license.png"))
        metrics = {
            "platform": platform.platform(), "qt": qVersion(), "requested_appearance": args.appearance,
            "actual_dark": manager.is_dark(), "font_size": args.font_size, "language": args.language,
            "window": [window.width(), window.height()], "toolbar_height": window.main_toolbar.height(),
            "toolbar_icon_size": window.main_toolbar.iconSize().width(),
            "status_compact": window.status_bar_widget._compact,
            "drive_selector": {"text": window.left_panel.drive_combo.currentText(),
                               "width": window.left_panel.drive_combo.width()},
            "license_state": args.license_state,
            "license_badge_text": window._license_badge.text(),
            "license_badge_visible": window._license_badge.isVisible(),
            "toolbar_commands": [
                {"command": action.property("command_id"),
                 "visible": window.main_toolbar.widgetForAction(action).isVisible(),
                 "size": [window.main_toolbar.widgetForAction(action).width(),
                          window.main_toolbar.widgetForAction(action).height()]}
                for action in window.main_toolbar.actions()
                if action.property("command_id") and window.main_toolbar.widgetForAction(action)
            ],
            "left_file_view_height": window.left_panel.current_view().height(),
            "row_height": window.left_panel.current_view().verticalHeader().defaultSectionSize(),
            "active_window": window.isActiveWindow(),
            "focused_file_view": window.left_panel.current_view().hasFocus(),
            "toolbar_widgets": [{"text": action.text(), "height": window.main_toolbar.widgetForAction(action).height(), "hint": window.main_toolbar.widgetForAction(action).sizeHint().height()} for action in window.main_toolbar.actions() if window.main_toolbar.widgetForAction(action)],
        }
        if hasattr(manager, "tokens"):
            from dataclasses import asdict
            metrics["tokens"] = asdict(manager.tokens())
        if args.tooltip_previews:
            from atbcmder.ui.rich_tooltip import RichToolTipManager
            tooltips = RichToolTipManager.instance()
            view_action = next(action for action in window.main_toolbar.actions()
                               if action.property("command_id") == "cm_View")
            targets = [("toolbar-view", window.main_toolbar.widgetForAction(view_action)),
                       ("footer-f3", window._fkey_buttons[0][1]),
                       ("footer-f10", window._fkey_buttons[-1][1])]
            metrics["tooltip_previews"] = {}
            for name, target in targets:
                data = target._rich_tooltip_data
                tooltips.show_for_widget(target, data)
                settle(600)
                tooltips.get_widget().grab().save(str(args.output_dir / f"{prefix}-{name}.png"))
                metrics["tooltip_previews"][name] = data._asdict()
                tooltips.hide_tooltip()
        if args.bookmark_previews:
            from PySide6.QtCore import QRect
            metrics["bookmark_previews"] = {}
            for side, panel in (("left", window.left_panel), ("right", window.right_panel)):
                window.activateWindow()
                window._set_active_panel(panel)
                popup = panel._show_bookmarks_menu()
                settle(500)
                panel_rect = QRect(panel.mapToGlobal(panel.rect().topLeft()), panel.size())
                popup_rect = popup.frameGeometry()
                popup.grab().save(str(args.output_dir / f"{prefix}-{side}-bookmarks.png"))
                metrics["bookmark_previews"][side] = {
                    "panel_rect": panel_rect.getRect(), "popup_rect": popup_rect.getRect(),
                    "search_focused": popup.search_edit.hasFocus(),
                    "active_popup": popup.isActiveWindow(),
                }
                if args.empty_bookmarks:
                    metrics["bookmark_previews"][side]["empty_labels"] = [
                        {"text": label.text(), "rect": label.geometry().getRect(),
                         "height_for_width": label.heightForWidth(label.width())}
                        for label in (popup.empty_state.title_label, popup.empty_state.desc_label)
                    ]
                popup.close()
                settle(100)
        dialog = OptionsDialog(window)
        dialog.resize(min(1100, args.width), min(760, args.height))
        dialog.show()
        settle()
        dialog.grab().save(str(args.output_dir / f"{prefix}-preferences.png"))
        (args.output_dir / f"{prefix}.json").write_text(json.dumps(metrics, ensure_ascii=False, indent=2))
        dialog.close()
        for panel in (window.left_panel, window.right_panel):
            for tab in panel.tabs:
                tab.model.shutdown()
        if hasattr(window, "_atbsys_bridge"):
            window._atbsys_bridge.stop_status_watch()
        window.close()
        manager._appearance_provider.stop() if hasattr(manager, "_appearance_provider") else None
        app.processEvents()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
