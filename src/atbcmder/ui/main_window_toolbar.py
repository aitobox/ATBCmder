"""
Toolbars, the function-key bar, the footer and the license badge.

Split out of ``main_window.py`` (issue #130).
"""
from __future__ import annotations

import shlex
import sys

from PySide6.QtCore import QEvent, QObject, QProcess, QSize, Qt
from PySide6.QtGui import QAction, QMouseEvent
from PySide6.QtWidgets import QWidget, QPushButton, QMessageBox, QToolButton, QSizePolicy

from ..core.theme_manager import ThemeManager
from ..core.toolbar_appearance import ToolbarMetrics
from ..core.i18n import tr, safe_tr
from ..core.toolbar_manager import ToolbarItem
from ..core.macros import expand_macros
from ..core.operation_log import LogCategory, LogStatus, write_log
from .rich_tooltip import attach_rich_tooltip
from .tooltip_registry import TooltipData, get_tooltip_data
from .main_window_support import _safe_delete_later
from atbcmder.core.theme_metrics import font_px, space


class _MacToolbarTitlebarDoubleClickFilter(QObject):
    """Forward left double-clicks on blank unified toolbar space to macOS titlebar zoom."""

    def __init__(self, window: QWidget, toolbar: QWidget) -> None:
        super().__init__(window)
        self._window = window
        self._toolbar = toolbar

    def eventFilter(self, watched: QObject, event: QEvent) -> bool:
        if (
            event.type() == QEvent.Type.MouseButtonDblClick
            and isinstance(event, QMouseEvent)
            and event.button() == Qt.MouseButton.LeftButton
        ):
            trigger = False
            if watched is self._toolbar:
                child = self._toolbar.childAt(event.position().toPoint())
                trigger = child is None or child.property("toolbar_spacer_widget") is True
            elif watched.property("toolbar_spacer_widget") is True:
                trigger = True
            if trigger:
                from ..platform.macos import perform_macos_titlebar_double_click

                perform_macos_titlebar_double_click(self._window)
                return True
        return super().eventFilter(watched, event)


class ToolbarMixin:
    """Toolbars, the function-key bar, the footer and the license badge. Mixed into ``MainWindow``."""

    def _toolbar_metrics(self) -> "ToolbarMetrics":
        from ..core.toolbar_appearance import resolve_toolbar_metrics
        from ..core.theme_manager import ThemeManager
        return resolve_toolbar_metrics(
            {"toolbar": self._cfg.get("toolbar"), "ui": self._cfg.get("ui")},
            ThemeManager.instance().get_theme(),
            captions=self._cfg.get("toolbar", "show_captions", default=False),
        )

    def populate_toolbar(self) -> None:
        """Populate or rebuild toolbar actions, support translation and spacers."""
        # Clean up old actions and associated widgets to prevent memory leaks.
        # Also clear _cmd_actions to avoid holding stale references to deleted
        # C++ QAction objects which would cause RuntimeError on next access.
        overflow = getattr(self, "_toolbar_overflow", None)
        chevron_action = overflow.chevron_action if overflow is not None else None
        # Actions sitting in the overflow menu are not on the toolbar but still ours.
        hidden = [item.action for item in overflow.hidden_items()] if overflow is not None else []
        for action in self.main_toolbar.actions() + [a for a in hidden if a is not None]:
            if action.property("toolbar_aux") or action is chevron_action:
                continue
            if action.menu():
                _safe_delete_later(action.menu())
            widget = self.main_toolbar.widgetForAction(action)
            if widget:
                if hasattr(self, "status_bar_widget") and widget is self.status_bar_widget:
                    continue
                _safe_delete_later(widget)
            _safe_delete_later(action)
        self.main_toolbar.clear()
        if hasattr(self, '_cmd_actions'):
            # Only remove actions that were created for the toolbar to preserve menu shortcuts
            for cmd in list(self._cmd_actions.keys()):
                self._cmd_actions[cmd] = [
                    a for a in self._cmd_actions[cmd]
                    if not a.property("is_toolbar_action")
                ]
                if not self._cmd_actions[cmd]:
                    del self._cmd_actions[cmd]
        tb_def = self.toolbar_mgr.get_toolbar("main")
        if tb_def:
            for item in tb_def.items:
                if item.item_type == "separator":
                    self.main_toolbar.addSeparator()
                elif item.item_type == "spacer":
                    spacer = QWidget()
                    spacer.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
                    spacer.setProperty("toolbar_spacer_widget", True)
                    dbl_filter = getattr(self, "_toolbar_dblclick_filter", None)
                    if dbl_filter is not None:
                        spacer.installEventFilter(dbl_filter)
                    # Decorative spacer: no label, and assistive tech should skip it.
                    self.main_toolbar.addWidget(spacer).setProperty("toolbar_spacer", True)
                else:
                    action = self._create_toolbar_action(item, self)
                    if action:
                        action.setProperty("toolbar_item_command", item.command_id or "")
                        action.setProperty("toolbar_item_tooltip", item.tooltip or "")
                        self.main_toolbar.addAction(action)
                        action.setToolTip("")
                        self._decorate_toolbar_widget(action)

        for auxiliary in getattr(self, "_toolbar_aux_actions", []):
            self.main_toolbar.addAction(auxiliary)

        if overflow is not None:
            overflow.refresh()  # fit synchronously instead of on the next event loop pass
        self._position_toolbar_right_widgets()

        if hasattr(self, '_update_view_actions_state'):
            self._update_view_actions_state()

    def _decorate_toolbar_widget(self, action: QAction) -> None:
        """Attach the rich tooltip, accessible text and popup mode to an action's button.

        Called again whenever the overflow controller re-inserts an action, because
        ``QToolBar`` then creates a brand new button for it.
        """
        tb_widget = self.main_toolbar.widgetForAction(action)
        if tb_widget is None:
            return
        tb_widget.setToolTip("")
        cid = action.property("toolbar_item_command") or action.property("command_id")
        tooltip = action.property("toolbar_item_tooltip") or ""
        data = get_tooltip_data(cid) if cid else None
        if not data and tooltip:
            data = TooltipData(
                title=tr(tooltip),  # i18n: dynamic
                description="",
                shortcut="",
                doc_url="https://cmder.aitobox.com/docs",
            )
        if data:
            attach_rich_tooltip(tb_widget, data)
        else:
            tb_widget.setAccessibleName(action.text())
            tb_widget.setAccessibleDescription(action.statusTip())
        if action.menu() and isinstance(tb_widget, QToolButton):
            tb_widget.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)

    def _decorate_toolbar_widgets(self) -> None:
        """Re-decorate every toolbar button (see :meth:`_decorate_toolbar_widget`)."""
        for action in self.main_toolbar.actions():
            if action.property("toolbar_item_command") is not None:
                self._decorate_toolbar_widget(action)

    def apply_toolbar_appearance(self, *, reload_definition: bool = True) -> None:
        """Rebuild the main toolbar and apply appearance settings from config.

        Runtime callers (Preferences, theme/language switch, reset) reload the
        toolbar definition from disk; startup passes ``reload_definition=False``
        because the freshly created ToolbarManager has just loaded it.
        """
        self._status_widget_visible = self._cfg.get("ui", "status_widget_visible", default=True)
        if hasattr(self, "_act_show_status_widget") and self._act_show_status_widget:
            self._act_show_status_widget.setChecked(self._status_widget_visible)
        if reload_definition:
            self.toolbar_mgr.load()
        self.populate_toolbar()

        metrics = self._toolbar_metrics()
        self.main_toolbar.setIconSize(QSize(metrics.icon_size, metrics.icon_size))
        theme = ThemeManager.instance().get_theme()
        show_captions = self._cfg.get("toolbar", "show_captions", default=False)
        self.main_toolbar.setMinimumHeight(metrics.height)
        self.main_toolbar.setMaximumHeight(16777215)

        if show_captions:
            self.main_toolbar.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextUnderIcon)
        else:
            self.main_toolbar.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonIconOnly)

        flat_buttons = self._cfg.get("toolbar", "flat_buttons", default=True)
        if not flat_buttons:
            self.main_toolbar.setStyleSheet(
                "QToolButton { border: 1px solid palette(mid); border-radius: 2px; "
                "background: palette(button); margin: 2px; }"
            )
        else:
            self.main_toolbar.setStyleSheet("")

        if theme == "stylish":
            toolbar_qss = "QToolBar { padding: 0px; }"
            if not metrics.custom:
                # Preserve hit areas without widening buttons with text captions.
                button_padding = "5px 4px" if show_captions else "5px 6px"
                toolbar_qss += f" QToolButton {{ padding: {button_padding}; }}"
            self.main_toolbar.setStyleSheet(self.main_toolbar.styleSheet() + toolbar_qss)
            if self.main_toolbar.layout():
                self.main_toolbar.layout().setContentsMargins(0, 0, 0, 0)
            self.main_toolbar.setContentsMargins(0, 0, space("md"), 0)
        else:
            # Fusion's default toolbar layout provides 4 px right margin; add 4 px to total 8 px.
            self.main_toolbar.setContentsMargins(0, 0, space("xs"), 0)

        self._position_toolbar_right_widgets()
        self._sync_status_watch()

    def populate_middle_toolbar(self) -> None:
        if hasattr(self, 'middle_toolbar_bar'):
            tb_def = self.toolbar_mgr.get_toolbar("middle")
            if tb_def:
                self.middle_toolbar_bar.populate(tb_def, self.execute_command, self)

    def apply_middle_toolbar_appearance(self, *, reload_definition: bool = True) -> None:
        if hasattr(self, 'middle_toolbar_bar'):
            if reload_definition:
                self.toolbar_mgr.load()
            self.populate_middle_toolbar()
            self.middle_toolbar_bar.apply_appearance(self._cfg)

    def _on_middle_toolbar_panel_ratio_changed(self, ratio: float) -> None:
        self._cfg.set("window", "panel_ratio", ratio)

    def _execute_external(self, item: ToolbarItem) -> None:
        model = self.active_panel.current_model() if self.active_panel else None
        active_path = model.current_path if model else ""
        sel = model.selected_entries() if model else []
        sel_name = sel[0].name if sel else ""

        inactive_panel = self._opposite_panel()
        inactive_model = inactive_panel.current_model() if inactive_panel else None
        inactive_path = inactive_model.current_path if inactive_model else ""

        args = expand_macros(item.command_args or "", active_path, inactive_path, sel_name)
        command = item.command_id or ""
        write_log(
            f"Launch external: Filename={command} / Param={args} / WorkDir={active_path}",
            categories=[LogCategory.COMMAND_LINE_EXECUTION],
            status=LogStatus.INFORMATION,
            respect_status_filter=False,
        )
        try:
            template = item.command_args or ""
            parts = QProcess.splitCommand(template) if sys.platform == "win32" else shlex.split(template)
            arguments = [expand_macros(part, active_path, inactive_path, sel_name) for part in parts]
        except ValueError as exc:
            QMessageBox.warning(self, tr("Error"), str(exc))
            return
        detached_result = QProcess.startDetached(command, arguments)
        if isinstance(detached_result, tuple):
            success = bool(detached_result[0])
        else:
            success = bool(detached_result)
        result = "Success!" if success else "Failed!"
        write_log(
            f"Result external: Result={result} / Filename={command} / Param={args} / WorkDir={active_path}",
            categories=[LogCategory.COMMAND_LINE_EXECUTION],
            status=LogStatus.INFORMATION,
            respect_status_filter=False,
        )

    def _init_fkeys(self) -> None:
        fkeys = [
            (tr("F3 View"), "F3 View", tr("View file (F3 / Fn+F3 on macOS)"), self.cmd_View),
            (tr("F4 Edit"), "F4 Edit", tr("Edit file (F4 / Fn+F4 on macOS)"), self.cmd_Edit),
            (tr("F5 Copy"), "F5 Copy", tr("Copy files (F5 / Fn+F5 on macOS)"), self.cmd_Copy),
            (tr("F6 Move"), "F6 Move", tr("Move/Rename files (F6 / Fn+F6 on macOS)"), self.cmd_Move),
            (tr("F7 New Folder"), "F7 New Folder", tr("Create directory (F7 / Fn+F7 on macOS)"), self.cmd_MakeDir),
            (tr("F8 Delete"), "F8 Delete", tr("Delete files (F8 / Fn+F8 on macOS)"), self.cmd_Delete),
            (tr("F9 Refresh"), "F9 Refresh", tr("Refresh file list (F9 / Fn+F9 on macOS)"), self.cmd_Refresh),
            (tr("F10 Exit"), "F10 Exit", tr("Exit application (F10 / Fn+F10 on macOS)"), self.close)
        ]

        self._fkey_buttons = []
        for initial_label, msgid, _tip_desc, slot in fkeys:
            btn = QPushButton(initial_label, getattr(self, "fkeys_widget", self))
            btn.setObjectName("FKeyButton")
            btn.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
            btn.setMinimumWidth(0)
            btn.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
            btn.clicked.connect(slot)
            self.fkeys_layout.addWidget(btn)
            fkey_key = msgid if msgid.startswith("fkey_") else f"fkey_{msgid.split()[0]}"
            attach_rich_tooltip(btn, fkey_key)
            self._fkey_buttons.append((msgid, btn))

    def _apply_footer_metrics(self) -> None:
        """Apply fonts and minimum heights to footer controls (init, theme, font, language)."""
        if not hasattr(self, "cmd_edit") or not hasattr(self, "_fkey_buttons"):
            return
        from .typography import font_for
        base = self._cfg.get("ui", "font_size", default=14)
        ctrl_font = font_for("control", base)
        cap_font = font_for("caption", base)
        self.cmd_edit.setFont(ctrl_font)
        self.cmd_edit.setMinimumHeight(max(28, self.cmd_edit.fontMetrics().height() + 10))
        self.cmd_prompt.setFont(cap_font)
        cap_metrics = self.cmd_prompt.fontMetrics()
        cap_min_h = max(28, cap_metrics.height() + 10)
        max_fkey_w = 0
        for msgid, button in self._fkey_buttons:
            button.setFont(cap_font)
            button.setMinimumHeight(cap_min_h)
            w = cap_metrics.horizontalAdvance(tr(msgid)) + 20  # i18n: dynamic
            if w > max_fkey_w:
                max_fkey_w = w
        self._fkey_max_label_width = max_fkey_w
        self._fkey_compact_state = None
        self._update_footer_layout(force_cmd_prompt=True)

    def _update_footer_layout(self, *, force_cmd_prompt: bool = False) -> None:
        """Lightweight width-only footer update called on window resize."""
        if not hasattr(self, "cmd_edit") or not hasattr(self, "_fkey_buttons"):
            return
        count = len(self._fkey_buttons)
        if count > 0:
            available = max(1, (self.width() - 32 - self.fkeys_layout.spacing() * (count - 1)) // count)
            max_w = getattr(self, "_fkey_max_label_width", None)
            if max_w is None:
                max_w = max(
                    button.fontMetrics().horizontalAdvance(tr(msgid)) + 20  # i18n: dynamic
                    for msgid, button in self._fkey_buttons
                )
                self._fkey_max_label_width = max_w
            compact = max_w > available
            if getattr(self, "_fkey_compact_state", None) != compact:
                self._fkey_compact_state = compact
                for msgid, button in self._fkey_buttons:
                    new_text = msgid.split()[0] if compact else tr(msgid)  # i18n: dynamic
                    if button.text() != new_text:
                        button.setText(new_text)
        cmd_widget = getattr(self, "cmd_line_widget", None)
        if force_cmd_prompt:
            if cmd_widget is None or not cmd_widget.isHidden():
                self._update_cmd_prompt()
        elif cmd_widget is not None and cmd_widget.isVisible():
            self._update_cmd_prompt()

    def _sync_cmd_actions_checked(self, cmd_name: str, checked: bool) -> None:
        """Keep menu/toolbar checkable actions synchronized with *checked*."""
        if not hasattr(self, "_cmd_actions"):
            return
        for action in self._cmd_actions.get(cmd_name, []):
            try:
                if action.isCheckable() and action.isChecked() != checked:
                    was_blocked = action.blockSignals(True)
                    action.setChecked(checked)
                    action.blockSignals(was_blocked)
            except (RuntimeError, ReferenceError):
                pass

    def _toggle_show_hidden(self, checked: bool | None = None) -> None:
        if not isinstance(checked, bool):
            checked = not self._cfg.get("view", "show_hidden", default=False)
        self.left_panel.current_model().set_show_hidden(checked)
        self.right_panel.current_model().set_show_hidden(checked)
        self._cfg.set("view", "show_hidden", checked)
        self._cfg.save()
        for cmd_name in ("cm_ShowHiddenFiles", "cm_ShowSysFiles"):
            self._sync_cmd_actions_checked(cmd_name, checked)

    def cmd_VisButtonbar(self, checked: bool | None = None) -> None:
        if not isinstance(checked, bool):
            checked = self.main_toolbar.isHidden()
        self.main_toolbar.setVisible(checked)
        if not checked:
            widget = getattr(self, "status_bar_widget", None)
            if widget is not None:
                widget.hide_popup()
        self._sync_cmd_actions_checked("cm_VisButtonbar", checked)
        self._cfg.set("ui", "toolbar_visible", checked)
        self._cfg.save()
        self._sync_status_watch()

    def set_cmdline_visible(self, visible: bool) -> None:
        self.cmd_VisSemanticCommand(visible)

    def set_function_keys_visible(self, visible: bool) -> None:
        self.cmd_VisKeyButtons(visible)

    def cmd_VisSemanticCommand(self, checked: bool | None = None) -> None:
        if not isinstance(checked, bool):
            checked = self.cmd_line_widget.isHidden()
        self.cmd_line_widget.setVisible(checked)
        if checked:
            self._update_cmd_prompt()
        else:
            self._semantic_completion.close_popup()
        self._sync_cmd_actions_checked("cm_VisSemanticCommand", checked)
        self._sync_cmd_actions_checked("cm_VisCmdLine", checked)
        self._sync_cmd_actions_checked("cm_ShowCommandLine", checked)
        self._cfg.set("ui", "cmdline_visible", checked)
        self._cfg.save()

    def cmd_VisCmdLine(self, checked: bool | None = None) -> None:
        """Toggle visibility of the embedded command line."""
        self.cmd_VisSemanticCommand(checked)

    def cmd_VisStatusBar(self, checked: bool | None = None) -> None:
        """Toggle visibility of the main window status bar."""
        sb = self.statusBar() if hasattr(self, "statusBar") and callable(self.statusBar) else None
        if sb is None:
            return
        if not isinstance(checked, bool):
            checked = sb.isHidden()
        sb.setVisible(checked)
        for cmd_name in ("cm_VisStatusBar", "cm_ShowStatusBar"):
            self._sync_cmd_actions_checked(cmd_name, checked)
        self._cfg.set("ui", "statusbar_visible", checked)
        self._cfg.save()

    def cmd_VisTabHeader(self, checked: bool | None = None) -> None:
        """Toggle always-visible tab bar across both file panels."""
        if not isinstance(checked, bool):
            checked = not self._cfg.get("tabs", "always_visible", default=True)
        self._cfg.set("tabs", "always_visible", checked)
        self._cfg.save()
        for panel in (getattr(self, "left_panel", None), getattr(self, "right_panel", None)):
            if panel is not None and hasattr(panel, "_update_tab_bar_visibility"):
                panel._update_tab_bar_visibility()
        for cmd_name in ("cm_VisTabHeader", "cm_ShowTabs", "cm_ShowTabBar"):
            self._sync_cmd_actions_checked(cmd_name, checked)

    def cmd_VisKeyButtons(self, checked: bool | None = None) -> None:
        if not isinstance(checked, bool):
            checked = self.fkeys_widget.isHidden()
        self.fkeys_widget.setVisible(checked)
        self._sync_cmd_actions_checked("cm_VisKeyButtons", checked)
        self._cfg.set("ui", "function_keys_visible", checked)
        self._cfg.save()

    def _position_toolbar_right_widgets(self) -> None:
        """Refresh compactness; the overflow controller owns placement and the dropdown."""
        auxiliary = getattr(self, "_toolbar_aux_actions", [])
        if auxiliary:
            auxiliary[1].setVisible(getattr(self, "_status_widget_visible", True))
            auxiliary[2].setVisible(bool(self._license_badge.property("license_available")))
        controller = getattr(self, "_toolbar_layout_controller", None)
        if controller:
            controller.update()

    def _position_license_badge(self) -> None:
        """Compatibility wrapper for _position_toolbar_right_widgets."""
        self._position_toolbar_right_widgets()

    def _update_license_badge(self, state: object) -> None:
        from ..core.license_service import LicenseState
        if not hasattr(self, "_license_badge") or self._license_badge is None:
            return

        from atbcmder.platform.capabilities import feature_available
        if not feature_available("storekit_licensing"):
            # Free Linux edition: no Pro badge, trial counter or paywall entry.
            self._license_badge.setProperty("license_available", False)
            self._license_badge.setVisible(False)
            return

        self._license_badge.setProperty("license_available", state in (LicenseState.LICENSED, LicenseState.TRIAL_ACTIVE, LicenseState.TRIAL_EXPIRED))
        if state == LicenseState.LICENSED:
            self._license_badge.setText(f" 🟢 {tr('Pro')} ")
            self._license_badge.setToolTip(tr("ATBCmder Pro (Lifetime License) — Click to view"))
            self._license_badge.setStyleSheet(
                f"QToolButton {{ padding: 3px 10px; border-radius: 6px; font-weight: bold; font-size: {font_px('footnote')}px; background: #d1fae5; color: #065f46; border: 1px solid #a7f3d0; margin: 0; }}"
                "QToolButton:hover { background: #a7f3d0; }"
            )
            self._license_badge.setVisible(True)
        elif state == LicenseState.TRIAL_ACTIVE:
            days = self._license_svc.days_remaining()
            self._license_badge.setText(f" 🟡 {safe_tr('Trial: %d days', days)} ")
            self._license_badge.setToolTip(tr("Trial Period — Click to buy or manage license"))
            self._license_badge.setStyleSheet(
                f"QToolButton {{ padding: 3px 10px; border-radius: 6px; font-weight: bold; font-size: {font_px('footnote')}px; background: #fef3c7; color: #92400e; border: 1px solid #fcd34d; margin: 0; }}"
                "QToolButton:hover { background: #fde68a; }"
            )
            self._license_badge.setVisible(True)
        elif state == LicenseState.TRIAL_EXPIRED:
            self._license_badge.setText(f" 🔴 {tr('Trial Expired - Buy Pro')} ")
            self._license_badge.setToolTip(tr("Trial Expired — Click to buy license"))
            self._license_badge.setStyleSheet(
                f"QToolButton {{ padding: 3px 10px; border-radius: 6px; font-weight: bold; font-size: {font_px('footnote')}px; background: #fee2e2; color: #991b1b; border: 1px solid #fca5a5; margin: 0; }}"
                "QToolButton:hover { background: #fecaca; }"
            )
            self._license_badge.setVisible(True)
        else:
            self._license_badge.setVisible(False)

        if ThemeManager.instance().get_theme() == "stylish":
            t = ThemeManager.instance().tokens()
            self._license_badge.setText(self._license_badge.text().strip())
            self._license_badge.setStyleSheet(
                f"QToolButton {{ color: {t.text}; background: {t.surface}; border: 1px solid {t.accent}; "
                f"border-radius: 6px; padding: 3px 10px; font-weight: 600; font-size: {font_px('footnote')}px; margin: 0; }} "
                f"QToolButton:focus {{ border-color: {t.focus}; }} QToolButton:hover {{ background: {t.hover}; }}"
            )
        self._license_badge.setAccessibleName(self._license_badge.toolTip() or tr("License"))
        self._position_license_badge()
