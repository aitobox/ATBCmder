"""
Tutorial engine and state machine for ATBCmder onboarding.

Orchestrates curriculum step transitions, manages the full-window spotlight
overlay and floating callout card, resolves dynamic target geometries from
MainWindow, handles interactive command auto-advancement, and updates config
persistence upon completion.
"""

from __future__ import annotations

import logging
import weakref
from typing import TYPE_CHECKING

from PySide6.QtCore import QEvent, QObject, QPoint, QRect, QTimer, Signal
from PySide6.QtWidgets import QMainWindow, QPushButton, QToolBar, QWidget
import shiboken6

from atbcmder.core.cmd_registry import get_registry
from atbcmder.core.config import Config
from atbcmder.ui.tutorial.tutorial_overlay import TutorialOverlay
from atbcmder.ui.tutorial.tutorial_steps import TutorialStep, get_tutorial_steps

if TYPE_CHECKING:
    pass

logger = logging.getLogger(__name__)


class TutorialEngine(QObject):
    """
    State machine and coordinator for the interactive onboarding tutorial.
    """

    step_changed = Signal(int, object)  # (current_index, TutorialStep)
    finished = Signal()
    stopped = Signal()
    command_matched = Signal(str)

    def __init__(
        self,
        main_window: QMainWindow | QWidget,
        parent: QObject | None = None,
    ) -> None:
        super().__init__(parent or main_window)
        self._main_window: QWidget = main_window
        self._steps: list[TutorialStep] = get_tutorial_steps()
        self.current_index: int = 0
        self.is_running: bool = False
        self.is_finished: bool = False
        # Guard: prevents double-advance during the 400ms success animation delay
        self._advance_pending: bool = False
        self.advance_delay_ms: int = 400
        self._drive_combo_hooked: tuple[object, object] | None = None
        self._pre_tutorial_tab_lock: tuple[object, object, str] | None = None

        # Create managed spotlight overlay
        self.overlay: TutorialOverlay = TutorialOverlay(self._main_window)
        self.overlay.hide()

        # Wire overlay card signals to engine navigation methods
        self.overlay.card.next_requested.connect(self.next_step)
        self.overlay.card.back_requested.connect(self.prev_step)
        self.overlay.card.skip_requested.connect(self.skip_step)
        self.overlay.card.exit_requested.connect(self.stop)

        # Connect to CommandRegistry so toolbar/menu clicks also advance steps
        self._cmd_registry_connected: bool = False
        try:
            get_registry().command_executed.connect(self.handle_command_executed)
            self._cmd_registry_connected = True
        except Exception as exc:
            logger.warning("Failed to connect CommandRegistry.command_executed: %s", exc)

        self._chapter_card_heights: dict[str, int] = {}
        self._unsubscribe_i18n = None
        self._install_i18n_listener()

        # Owned single-shot timer for deferred step advance after match animation
        self._advance_timer = QTimer(self)
        self._advance_timer.setSingleShot(True)
        self._advance_timer.timeout.connect(self._do_advance)

        # Install event filter to track main window resizes and close events
        self._event_filter_installed: bool = False
        self._install_event_filter()
        self_ref = weakref.ref(self)
        self.destroyed.connect(lambda *_args, ref=self_ref: (eng := ref()) and eng._remove_i18n_listener())

    def _install_i18n_listener(self) -> None:
        if self._unsubscribe_i18n is None:
            try:
                from atbcmder.core.i18n import on_language_changed

                self._unsubscribe_i18n = on_language_changed(self._on_language_changed)
            except Exception as exc:
                logger.debug("Failed to install tutorial i18n listener: %s", exc)
                self._unsubscribe_i18n = None

    def _remove_i18n_listener(self) -> None:
        unsub = getattr(self, "_unsubscribe_i18n", None)
        if unsub is not None:
            self._unsubscribe_i18n = None
            try:
                unsub()
            except Exception as exc:  # best-effort teardown; the listener may already be gone
                logger.debug("Failed to remove tutorial i18n listener: %s", exc)

    def _install_event_filter(self) -> None:
        if not self._event_filter_installed and self._main_window is not None and shiboken6.isValid(self._main_window):
            self._main_window.installEventFilter(self)
            self._event_filter_installed = True

    def _ensure_card_listeners(self) -> None:
        """Re-attach card i18n and theme listeners if detached during previous _cleanup()."""
        if not self.overlay or not getattr(self.overlay, "card", None):
            return
        card = self.overlay.card
        if getattr(card, "_unsubscribe_i18n", None) is None:
            try:
                from atbcmder.core.i18n import on_language_changed

                card._unsubscribe_i18n = on_language_changed(card.retranslate_ui)
            except Exception as exc:  # cosmetic: the card stays in the current language
                logger.debug("Failed to attach card i18n listener: %s", exc)
        if not getattr(card, "_theme_connected", False):
            try:
                from atbcmder.core.theme_manager import ThemeManager

                ThemeManager.instance().theme_changed.connect(card._apply_theme_style)
                card._theme_connected = True
            except Exception as exc:  # cosmetic: the card keeps its current theme
                logger.debug("Failed to attach card theme listener: %s", exc)
        try:
            card._apply_theme_style()
        except Exception as exc:  # cosmetic: the card keeps its default style
            logger.debug("Failed to apply tutorial card theme style: %s", exc)

    @property
    def current_step(self) -> TutorialStep | None:
        """Return the currently active TutorialStep, or None if out of bounds."""
        if 0 <= self.current_index < len(self._steps):
            return self._steps[self.current_index]
        return None

    @property
    def total_steps(self) -> int:
        """Return total number of curriculum steps."""
        return len(self._steps)

    def eventFilter(self, watched: QObject, event: QEvent) -> bool:
        """Keep overlay geometry and spotlight cutout synchronized with main window."""
        if watched is self._main_window:
            if event.type() == QEvent.Type.Resize:
                if self.is_running and self.overlay:
                    self.overlay.setGeometry(self._main_window.rect())
                    if self.current_step:
                        rect = self.resolve_target_rect(self.current_step)
                        card_anchor = self._resolve_card_anchor_rect(self.current_step)
                        chapter_h = self._get_chapter_card_height(self.current_step.chapter)
                        if chapter_h is not None:
                            self.overlay.card.setFixedHeight(chapter_h)
                        else:
                            self.overlay.card.setMinimumHeight(0)
                            self.overlay.card.setMaximumHeight(16777215)
                            self.overlay.card.adjustSize()
                        self.overlay.set_target_rect(
                            rect,
                            mode=self.current_step.mode,
                            placement=self.current_step.placement,
                            card_anchor_rect=card_anchor,
                        )
                        self.overlay.reposition_card()
            elif event.type() == QEvent.Type.Close:
                if self.is_running:
                    self.stop()
        return super().eventFilter(watched, event)

    def start(self, step_index: int = 0) -> None:
        """
        Start the interactive tutorial from step_index (default 0).
        """
        if not self._steps:
            self.is_running = False
            self.is_finished = True
            return

        self._advance_timer.stop()
        self.current_index = max(0, min(step_index, len(self._steps) - 1))
        self.is_running = True
        self.is_finished = False
        self._advance_pending = False

        self._install_event_filter()
        self._install_i18n_listener()
        self._ensure_card_listeners()

        if not self._cmd_registry_connected:
            try:
                get_registry().command_executed.connect(self.handle_command_executed)
                self._cmd_registry_connected = True
            except Exception as exc:
                logger.warning("Failed to reconnect CommandRegistry.command_executed: %s", exc)

        self._show_step(self.current_index)

    def _unhook_drive_combo(self) -> None:
        """Disconnect drive_combo listener if previously attached."""
        if self._drive_combo_hooked is not None:
            combo, slot = self._drive_combo_hooked
            try:
                combo.currentIndexChanged.disconnect(slot)
            except Exception as exc:  # best-effort teardown; the listener may already be gone
                logger.debug("Failed to disconnect drive combo listener: %s", exc)
            self._drive_combo_hooked = None

    def _restore_pre_tutorial_tab_lock(self) -> None:
        """Restore a tab temporarily locked during the tab_lock step back to its prior mode."""
        if self._pre_tutorial_tab_lock is None:
            return
        panel, tab_obj, orig_mode = self._pre_tutorial_tab_lock
        self._pre_tutorial_tab_lock = None
        try:
            tabs = getattr(panel, "tabs", None)
            if tabs and tab_obj in tabs and getattr(tab_obj, "lock_mode", None) != orig_mode:
                idx = tabs.index(tab_obj)
                if hasattr(panel, "set_tab_lock_mode"):
                    try:
                        panel.set_tab_lock_mode(idx, orig_mode, emit_command=False)
                    except TypeError:
                        panel.set_tab_lock_mode(idx, orig_mode)
                else:
                    tab_obj.lock_mode = orig_mode
        except Exception as exc:
            logger.warning("Failed to restore pre-tutorial tab lock: %s", exc)

    def _dismiss_transient_panel_states(self) -> None:
        """Close transient popups/overlays/edit inputs and restore temporary tutorial tab locks."""
        self._restore_pre_tutorial_tab_lock()
        active = self._get_active_panel()
        if not active:
            return
        if hasattr(active, "_hotlist_popup") and active._hotlist_popup:
            try:
                active._hotlist_popup.close()
            except Exception as exc:  # best-effort teardown; the popup may already be closed
                logger.debug("Failed to close hotlist popup: %s", exc)
            active._hotlist_popup = None
        if hasattr(active, "_history_menu") and active._history_menu:
            try:
                active._history_menu.close()
            except Exception as exc:  # best-effort teardown; the menu may already be closed
                logger.debug("Failed to close history menu: %s", exc)
            active._history_menu = None
        if hasattr(active, "quick_search_overlay") and active.quick_search_overlay.isVisible():
            try:
                active._cancel_quick_search()
            except Exception as exc:  # best-effort teardown; the overlay may already be gone
                logger.debug("Failed to cancel quick search overlay: %s", exc)
        bread = getattr(active, "breadcrumb_bar", None)
        if bread is not None and getattr(bread, "is_editing", False) is True:
            try:
                if hasattr(active, "cancel_edit_path"):
                    active.cancel_edit_path(restore_focus=True)
                else:
                    bread.disable_edit_mode()
            except Exception as exc:  # best-effort teardown; edit mode may already be closed
                logger.debug("Failed to dismiss breadcrumb edit mode: %s", exc)

    def _show_step(self, index: int) -> None:
        """Render the step at the given index in the overlay and callout card."""
        if not (0 <= index < len(self._steps)):
            return

        self._unhook_drive_combo()
        self._dismiss_transient_panel_states()

        step = self._steps[index]
        self.current_index = index

        if step.id == "tab_lock":
            active = self._get_active_panel()
            tab = active.current_tab() if active and hasattr(active, "current_tab") else None
            if tab is not None and getattr(tab, "lock_mode", None) == "normal":
                self._pre_tutorial_tab_lock = (active, tab, "normal")

        # If entering nav_drive step, hook active panel's drive_combo index change
        if step.id == "nav_drive":
            active = self._get_active_panel()
            combo = getattr(active, "drive_combo", None)
            if combo is not None and hasattr(combo, "currentIndexChanged"):
                slot = lambda idx: self.handle_command_executed("cm_LeftOpenDrives")
                try:
                    combo.currentIndexChanged.connect(slot)
                    self._drive_combo_hooked = (combo, slot)
                except Exception as exc:  # the drive step falls back to command tracking
                    logger.debug("Failed to hook drive combo listener: %s", exc)

        # Ensure overlay geometry covers main window
        self.overlay.setGeometry(self._main_window.rect())

        # Resolve target widget geometry
        target_rect = self.resolve_target_rect(step)

        # For fkey button steps, use the full fkeys_widget row as the card
        # positioning anchor so the callout card maintains a consistent vertical
        # position across F3/F4/F5/F6/F7/F8 steps (different card heights would
        # otherwise cause the card to jump up and down).
        card_anchor = self._resolve_card_anchor_rect(step)

        # Determine uniform card height for chapters requiring it (e.g. ch_file_ops, steps 3-6)
        chapter_h = self._get_chapter_card_height(step.chapter)

        # Update card content for the current step
        self.overlay.card.set_step_info(index + 1, len(self._steps), step)

        if chapter_h is not None:
            self.overlay.card.setFixedHeight(chapter_h)
        else:
            self.overlay.card.setMinimumHeight(0)
            self.overlay.card.setMaximumHeight(16777215)
            self.overlay.card.adjustSize()

        # Update overlay mask & callout card position
        self.overlay.set_target_rect(
            target_rect,
            mode=step.mode,
            placement=step.placement,
            card_anchor_rect=card_anchor,
        )
        self.overlay.reposition_card()

        self.overlay.show()
        self.overlay.raise_()

        self.step_changed.emit(index, step)

    def next_step(self) -> None:
        """Advance to the next tutorial step, or finish if reaching the end."""
        if not self.is_running:
            return

        self._advance_timer.stop()
        self._advance_pending = False
        self._unhook_drive_combo()

        if self.current_index + 1 < len(self._steps):
            self.current_index += 1
            self._show_step(self.current_index)
        else:
            self.current_index = len(self._steps)
            self.finish()

    def prev_step(self) -> None:
        """Navigate back to the previous tutorial step."""
        if not self.is_running:
            return

        self._advance_timer.stop()
        self._advance_pending = False
        self._unhook_drive_combo()

        if self.current_index > 0:
            self.current_index -= 1
            self._show_step(self.current_index)

    def skip_step(self) -> None:
        """Skip the current interactive step and advance to the next step."""
        if not self.is_running:
            return
        self.next_step()

    def _cleanup(self) -> None:
        """Common teardown: stop pending advance timer, remove event filter, clean up card, hide overlay."""
        self._advance_timer.stop()
        self._unhook_drive_combo()
        self._advance_pending = False
        self._remove_i18n_listener()
        if self._cmd_registry_connected:
            try:
                get_registry().command_executed.disconnect(self.handle_command_executed)
            except Exception as exc:  # best-effort teardown; the listener may already be gone
                logger.debug("Failed to disconnect CommandRegistry.command_executed: %s", exc)
            self._cmd_registry_connected = False
        self._dismiss_transient_panel_states()
        if self._event_filter_installed:
            try:
                self._main_window.removeEventFilter(self)
            except Exception as exc:  # best-effort teardown; the filter may already be gone
                logger.debug("Failed to remove tutorial event filter: %s", exc)
            self._event_filter_installed = False
        if self.overlay:
            try:
                self.overlay.close_native_highlight()
            except Exception as exc:  # best-effort teardown; the highlight may already be closed
                logger.debug("Failed to close tutorial native highlight: %s", exc)
            try:
                self.overlay.card.cleanup()
            except Exception as exc:  # best-effort teardown; the card may already be deleted
                logger.debug("Failed to clean up tutorial card: %s", exc)
            self.overlay.hide()

    def finish(self) -> None:
        """
        Complete the tutorial: persist completion in Config, hide overlay, and emit finished.
        """
        self.is_running = False
        self.is_finished = True
        self._advance_pending = False

        try:
            cfg = Config()
            cfg.set("tutorial", "completed", True)
            cfg.set("tutorial", "welcome_shown", True)
            cfg.save()
        except Exception as e:
            logger.warning("Failed to persist tutorial completed config: %s", e)

        self._cleanup()
        self.finished.emit()

    def stop(self) -> None:
        """
        Exit or abort the tutorial without marking it as completed.
        """
        self.is_running = False
        self._advance_pending = False
        self._cleanup()
        self.stopped.emit()

    def handle_command_executed(self, cmd_name: str) -> None:
        """
        Advance to next step if executed command matches current step's expected command.
        Shows a success tick animation before transitioning.
        """
        if not self.is_running or not cmd_name or self._advance_pending:
            return

        step = self.current_step
        if step is None or step.mode != "interactive" or not step.expected_command:
            return

        expected = step.expected_command.strip()
        actual = cmd_name.strip()

        # Check match, including drive selector, quick search, and tab lock aliases
        matches = (
            expected == actual
            or (expected == "cm_LeftOpenDrives" and actual in ("cm_LeftOpenDrives", "cm_RightOpenDrives", "cm_Drives"))
            or (expected == "cm_QuickSearch" and actual in ("cm_QuickSearch", "cm_QuickFilter"))
            or (
                expected == "cm_ToggleLockTab"
                and actual
                in (
                    "cm_ToggleLockTab",
                    "cm_SetTabOptionLock",
                    "cm_SetTabOptionLockWithSubdirs",
                    "cm_SetTabOptionLockNoNavigation",
                    "cm_SetTabOptionNormal",
                )
            )
        )

        if matches:
            self._advance_pending = True
            self.command_matched.emit(cmd_name)
            # Show success tick on card, then advance after animation delay
            try:
                self.overlay.card.show_success_tick()
            except Exception as exc:  # cosmetic: the step still advances without the tick
                logger.debug("Failed to show tutorial success tick: %s", exc)
            delay = getattr(self, "advance_delay_ms", 400)
            if delay > 0:
                self._advance_timer.start(delay)
            else:
                self._do_advance()

    def _do_advance(self) -> None:
        """Perform the deferred step advance after success animation."""
        if not shiboken6.isValid(self):
            return
        self._advance_pending = False
        if self.is_running:
            self.next_step()


    def _get_active_panel(self) -> QWidget | None:
        """Helper to safely retrieve the active FilePanel from MainWindow."""
        active = getattr(self._main_window, "active_panel", None)
        if callable(active):
            try:
                active = active()
            except Exception:
                active = None
        if active is None:
            active = getattr(self._main_window, "left_panel", None) or getattr(
                self._main_window, "right_panel", None
            )
        return active

    def _on_language_changed(self, lang: str | None = None) -> None:
        """Invalidate chapter card heights cache on language change."""
        if hasattr(self, "_chapter_card_heights"):
            self._chapter_card_heights.clear()

    def _get_chapter_card_height(self, chapter: str) -> int | None:
        """
        Calculate and cache the uniform card height for steps in chapters that require
        consistent card height (e.g. Chapter 2 ch_file_ops, steps 3-6).
        """
        if chapter != "ch_file_ops":
            return None
        if not hasattr(self, "_chapter_card_heights"):
            self._chapter_card_heights = {}
        if chapter in self._chapter_card_heights:
            return self._chapter_card_heights[chapter]

        chapter_steps = [s for s in self._steps if s.chapter == chapter]
        if not chapter_steps or not self.overlay:
            return None

        # Measure maximum sizeHint height across steps in this chapter
        card = self.overlay.card
        max_h = 0
        for s in chapter_steps:
            card.set_step_info(self._steps.index(s) + 1, len(self._steps), s)
            card.setMinimumHeight(0)
            card.setMaximumHeight(16777215)
            card.adjustSize()
            max_h = max(max_h, card.sizeHint().height(), card.height())

        if self.current_step is not None and 0 <= self.current_index < len(self._steps):
            card.set_step_info(self.current_index + 1, len(self._steps), self.current_step)

        self._chapter_card_heights[chapter] = max_h
        return max_h

    def _resolve_card_anchor_rect(self, step: TutorialStep | None) -> QRect | None:
        """
        Resolve an optional card-positioning anchor rect for the given step.

        For fkey button steps (fkey_F3 through fkey_F8), returns the full
        fkeys_widget row rect so the callout card has a consistent vertical
        position regardless of which button is highlighted or how tall the card is.

        Returns None for all other steps (card positioning falls back to the
        spotlight target_rect).
        """
        if step is None:
            return None
        target_name = step.target_name.strip()
        if not (target_name.startswith("fkey_") or target_name.startswith("fkey")):
            return None

        # Retrieve the fkeys_widget (parent row containing all F-key buttons)
        fkeys_widget = getattr(self._main_window, "fkeys_widget", None)
        if fkeys_widget is None or not isinstance(fkeys_widget, QWidget):
            return None
        if not fkeys_widget.isVisible():
            return None

        try:
            top_left = fkeys_widget.mapTo(self._main_window, QPoint(0, 0))
            size = fkeys_widget.size()
            if size.width() <= 0 or size.height() <= 0:
                return None
            rect = QRect(top_left, size)
            if rect.isValid() and not rect.isEmpty():
                return rect
        except Exception as exc:  # card falls back to its default position
            logger.debug("Failed to resolve fkeys card anchor rect: %s", exc)

        return None

    def _resolve_target_widget(self, target_name: str) -> QWidget | None:
        """
        Resolve target widget reference from target_name string.
        """
        # 1. Active panel dot notation (e.g. active_panel.tab_widget, active_panel.drive_combo)
        if target_name.startswith("active_panel"):
            active = self._get_active_panel()
            if target_name == "active_panel":
                return active
            if active is not None and target_name.startswith("active_panel."):
                child_name = target_name[len("active_panel.") :]
                child = getattr(active, child_name, None)
                if child is not None and isinstance(child, QWidget):
                    return child
                # Fallback for tab_bar: if tab_widget exists on active panel, query its tabBar()
                if child_name == "tab_bar":
                    tab_w = getattr(active, "tab_widget", None)
                    if tab_w is not None and hasattr(tab_w, "tabBar"):
                        bar = tab_w.tabBar()
                        if bar is not None and isinstance(bar, QWidget):
                            return bar
                # Fallback for btn_history / btn_edit_path on mock panels lacking the button
                if child_name in ("btn_history", "btn_edit_path"):
                    bread = getattr(active, "breadcrumb_bar", None)
                    if bread is not None and isinstance(bread, QWidget):
                        return bread
                found = active.findChild(QWidget, child_name)
                if found is not None:
                    return found

        # 2. Direct panel references
        if target_name == "left_panel":
            return getattr(self._main_window, "left_panel", None)
        if target_name == "right_panel":
            return getattr(self._main_window, "right_panel", None)

        # 3. Bottom function keys (e.g. fkey_F3, fkey_F5, fkey_F7)
        if target_name.startswith("fkey_") or target_name.startswith("fkey"):
            key = target_name.replace("fkey_", "").replace("fkey", "").upper()
            fkeys = getattr(self._main_window, "_fkey_buttons", None)
            if isinstance(fkeys, dict):
                if target_name in fkeys:
                    return fkeys[target_name]
                if key in fkeys:
                    return fkeys[key]
                for k, v in fkeys.items():
                    if key in str(k) and isinstance(v, QWidget):
                        return v
            elif isinstance(fkeys, (list, tuple)):
                for item in fkeys:
                    if isinstance(item, (tuple, list)) and len(item) >= 2:
                        msgid, btn = item[0], item[-1]
                        if key in str(msgid) and isinstance(btn, QWidget):
                            return btn
                    elif isinstance(item, QWidget):
                        if hasattr(item, "text") and key in item.text():
                            return item

            # Search QPushButton children
            for btn in self._main_window.findChildren(QPushButton):
                text = btn.text()
                if text.startswith(key) or f" {key} " in f" {text} ":
                    return btn
                if btn.objectName() == target_name:
                    return btn

        # 4. Toolbars and menus
        if target_name == "main_toolbar":
            return getattr(self._main_window, "main_toolbar", None)
        if target_name in ("middle_toolbar", "middle_toolbar_bar"):
            return (
                getattr(self._main_window, "middle_toolbar_bar", None)
                or getattr(self._main_window, "middle_toolbar", None)
                or getattr(self._main_window, "main_toolbar", None)
            )
        if target_name == "menu_view":
            show_menu = getattr(self._main_window, "show_menu", None)
            if show_menu is not None and isinstance(show_menu, QWidget):
                return show_menu
            menubar = getattr(self._main_window, "menuBar", None)
            if callable(menubar):
                mb = menubar()
                if mb is not None:
                    # Language-independent: inspect actions inside each menu for View commands
                    for act in mb.actions():
                        menu = act.menu()
                        if menu is not None:
                            for sub_act in menu.actions():
                                cmd = getattr(sub_act, "_cm_command", "") or sub_act.objectName()
                                if any(k in cmd for k in ("TreeView", "HorizontalPanels", "BriefView")):
                                    return menu
                    try:
                        from atbcmder.core.i18n import tr
                        # The menu is titled View since #452; "Show" covers older layouts.
                        titles = {tr(t).replace("&", "").strip().lower() for t in ("View", "Show")}
                        for act in mb.actions():
                            if act.text().replace("&", "").strip().lower() in titles:
                                if act.menu() is not None:
                                    return act.menu()
                    except Exception as exc:  # falls back to the untranslated menu title
                        logger.debug("Failed to resolve Show menu by translation: %s", exc)
            return getattr(self._main_window, "main_toolbar", None)

        if target_name in ("menu_tools", "tools_menu"):
            tools_menu = getattr(self._main_window, "tools_menu", None)
            if tools_menu is not None and isinstance(tools_menu, QWidget):
                return tools_menu
            menubar = getattr(self._main_window, "menuBar", None)
            if callable(menubar):
                mb = menubar()
                if mb is not None:
                    # Language-independent: inspect actions inside each menu for Tools commands
                    for act in mb.actions():
                        menu = act.menu()
                        if menu is not None:
                            for sub_act in menu.actions():
                                cmd = getattr(sub_act, "_cm_command", "") or sub_act.objectName()
                                if any(k in cmd for k in ("DiskUsage", "SystemClean", "AppUninstall", "SystemStatus")):
                                    return menu
                    try:
                        from atbcmder.core.i18n import tr
                        translated_tools = tr("Tools").replace("&", "").strip().lower()
                        for act in mb.actions():
                            if act.text().replace("&", "").strip().lower() == translated_tools:
                                if act.menu() is not None:
                                    return act.menu()
                    except Exception as exc:  # falls back to the untranslated menu title
                        logger.debug("Failed to resolve Tools menu by translation: %s", exc)
            return getattr(self._main_window, "main_toolbar", None)

        if target_name == "status_bar_widget":
            status_bar = getattr(self._main_window, "status_bar_widget", None)
            if status_bar is not None and isinstance(status_bar, QWidget) and status_bar.isVisible():
                return status_bar
            return getattr(self._main_window, "main_toolbar", None)

        if target_name == "toolbar_history":
            direct = getattr(self._main_window, "toolbar_history", None)
            if direct is not None and isinstance(direct, QWidget):
                return direct
            tb = getattr(self._main_window, "main_toolbar", None)
            if tb and isinstance(tb, QToolBar):
                for action in tb.actions():
                    if (
                        "history" in action.text().lower()
                        or "history" in action.objectName().lower()
                    ):
                        w = tb.widgetForAction(action)
                        if w:
                            return w
            active = self._get_active_panel()
            if active and hasattr(active, "breadcrumb_bar"):
                return active.breadcrumb_bar
            return getattr(self._main_window, "main_toolbar", None)

        # 5. Direct attribute or findChild on main window
        direct_attr = getattr(self._main_window, target_name, None)
        if direct_attr is not None and isinstance(direct_attr, QWidget):
            return direct_attr

        child = self._main_window.findChild(QWidget, target_name)
        if child is not None:
            return child

        # 6. Generic dot-separated property path
        if "." in target_name:
            curr: object = self._main_window
            for part in target_name.split("."):
                if curr is None:
                    break
                if part == "active_panel":
                    curr = self._get_active_panel()
                else:
                    next_obj = getattr(curr, part, None)
                    if next_obj is None and isinstance(curr, QWidget):
                        next_obj = curr.findChild(QWidget, part)
                    curr = next_obj
            if isinstance(curr, QWidget):
                return curr

        return None

    def resolve_target_rect(self, step: TutorialStep | None) -> QRect | None:
        """
        Resolve the target widget bounding rectangle mapped to main_window coordinates.

        Returns None if target is center, window_center, None, or unresolved.
        """
        if step is None or not step.target_name:
            return None

        target_name = step.target_name.strip()
        if target_name in ("center", "window_center", "none", ""):
            return None

        widget = self._resolve_target_widget(target_name)
        if widget is None or not isinstance(widget, QWidget):
            return None

        # If target widget is a QMenu attached to QMenuBar (e.g. tools_menu, show_menu),
        # resolve its item rectangle on the menubar rather than the unmapped popup widget.
        from PySide6.QtWidgets import QMenu, QMenuBar
        if isinstance(widget, QMenu):
            menubar = getattr(self._main_window, "menuBar", None)
            if callable(menubar):
                menubar = menubar()
            if menubar is not None and isinstance(menubar, QMenuBar):
                action = widget.menuAction()
                if action in menubar.actions():
                    action_rect = menubar.actionGeometry(action)
                    if action_rect.isValid() and not action_rect.isEmpty() and not menubar.isNativeMenuBar():
                        top_left = menubar.mapTo(self._main_window, action_rect.topLeft())
                        rect = QRect(top_left, action_rect.size())
                        if rect.isValid() and not rect.isEmpty():
                            return rect
                    import re
                    import sys

                    is_mac = sys.platform == "darwin" and menubar.isNativeMenuBar()

                    def clean_title(title: str) -> str:
                        t = title.replace("&", "").strip()
                        return re.sub(r"\([A-Za-z0-9]\)$", "", t).strip()

                    if is_mac:
                        # 1. Dynamically query Cocoa's live system menu bar for the exact NSMenuItem position
                        try:
                            from AppKit import NSApplication
                            ns_app = NSApplication.sharedApplication()
                            main_menu = ns_app.mainMenu() if ns_app else None
                            if main_menu is not None:
                                clean_target = clean_title(action.text()).lower()
                                vis_items = [it for it in main_menu.itemArray() if not it.isHidden()]
                                matched_item = None

                                # Priority 1: Exact title match with localized action.text()
                                for item in vis_items:
                                    it_title = clean_title(item.title()).lower()
                                    if it_title == clean_target:
                                        matched_item = item
                                        break

                                # Priority 2: Submenu inspection (compare sub-item titles)
                                if matched_item is None and widget is not None:
                                    widget_sub_titles = [clean_title(a.text()).lower() for a in widget.actions() if a.text()]
                                    for item in vis_items:
                                        submenu = item.submenu()
                                        if submenu is not None:
                                            sub_titles = [clean_title(s.title()).lower() for s in submenu.itemArray() if s.title()]
                                            if sum(1 for st in widget_sub_titles if st in sub_titles) >= 2:
                                                matched_item = item
                                                break

                                # Priority 3: Visible actions index match (item 0 in Cocoa is Apple menu)
                                if matched_item is None:
                                    vis_actions = [a for a in menubar.actions() if a.isVisible() and a.text() != "Edit"]
                                    if action in vis_actions:
                                        act_idx = vis_actions.index(action)
                                        if len(vis_items) > act_idx + 1:
                                            matched_item = vis_items[act_idx + 1]

                                if matched_item is not None:
                                    frame = matched_item.accessibilityFrame()
                                    if frame.size.width > 0:
                                        screen_x = float(frame.origin.x)
                                        screen_w = float(frame.size.width)
                                        screen_h = float(frame.size.height) if frame.size.height > 0 else 25.0
                                        screen_y = 0.0

                                        win_global_pos = self._main_window.mapToGlobal(QPoint(0, 0))
                                        rel_x = int(round(screen_x - win_global_pos.x()))
                                        rel_y = int(round(screen_y - win_global_pos.y()))
                                        target_w = int(round(screen_w))
                                        target_h = int(round(screen_h))

                                        return QRect(rel_x, rel_y, target_w, target_h)
                        except Exception as e:  # card falls back to its default position
                            logger.debug("Failed to dynamically query macOS menu item accessibilityFrame: %s", e)

                    # Fallback (non-macOS or when dynamic Cocoa query is unavailable):
                    fm = menubar.fontMetrics()
                    x_offset = 8
                    target_w = 48
                    for act in menubar.actions():
                        if not act.isVisible():
                            continue
                        txt = clean_title(act.text())
                        w = fm.horizontalAdvance(txt) + 16
                        if act is action:
                            target_w = max(w, 36)
                            break
                        x_offset += w
                    menu_h = menubar.height() if menubar.height() > 0 else 24
                    return QRect(x_offset, 0, target_w, menu_h)

        try:
            top_left = widget.mapTo(self._main_window, QPoint(0, 0))
            w_size = widget.size()
            if w_size.width() <= 0 or w_size.height() <= 0:
                hint = widget.sizeHint()
                if hint.isValid() and hint.width() > 0 and hint.height() > 0:
                    w_size = hint
                else:
                    return None

            rect = QRect(top_left, w_size)
            if rect.isValid() and not rect.isEmpty():
                return rect
        except Exception as e:
            logger.debug("Failed to map widget geometry for %s: %s", target_name, e)
            return None

        return None
