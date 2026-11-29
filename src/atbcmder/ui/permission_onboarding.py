"""Onboarding and on-demand dialog for macOS filesystem permissions."""
from __future__ import annotations

from PySide6.QtCore import Qt, QTimer, Signal
from PySide6.QtWidgets import (
    QDialog,
    QHBoxLayout,
    QLabel,
    QMessageBox,
    QPushButton,
    QVBoxLayout,
    QWidget,
)
import shiboken6

from ..core.i18n import safe_tr, tr
from ..platform.macos import open_full_disk_access_settings, relaunch_app
from ..platform.macos_sandbox import (
    get_bookmark_manager,
    has_full_disk_access,
    is_sandboxed,
    promote_grant_path,
)
from ..core.theme_manager import ThemeManager
from ..core.theme_tokens import ThemeTokens
from ..core.theme_styles import accent_button_qss
from ..utils.path_utils import real_home
from .drag_to_grant_panel import DragToGrantPanel
from .theme_binding import bind_theme
from atbcmder.core.theme_metrics import font_px


class PermissionOnboardingDialog(QDialog):
    """Permission onboarding / on-demand dialog for macOS sandbox access.

    Emits ``access_granted(path)`` whenever a bookmark is successfully
    created for *path*.  Callers (e.g. FilePanel._on_load_error) connect
    to this signal to refresh the directory listing immediately without
    requiring the user to click Done or re-navigate.
    """

    #: Emitted after any successful NSOpenPanel bookmark grant.
    #: The argument is the path that was granted (e.g. "/Volumes" or a specific dir).
    access_granted = Signal(str)

    def __init__(
        self,
        parent: QWidget | None = None,
        target_path: str | None = None,
    ) -> None:
        super().__init__(parent)
        self.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose, True)
        self.setModal(False)
        self.resize(580, 500)
        self.target_path = target_path
        self._home_path = real_home()
        self._promoted_target = promote_grant_path(target_path) if target_path else None
        self._sandboxed = is_sandboxed()

        layout = QVBoxLayout(self)

        self._lbl_title = QLabel()
        self._lbl_title.setStyleSheet(f"font-size: {font_px('title2')}px; font-weight: bold;")
        layout.addWidget(self._lbl_title)

        self.lbl_desc = QLabel()
        self.lbl_desc.setWordWrap(True)
        layout.addWidget(self.lbl_desc)

        # Full Disk Access — directs user to System Settings (TCC permission,
        # cannot be granted via NSOpenPanel; this is the only correct approach).
        self._fda_granted = has_full_disk_access()
        self._drag_panel: DragToGrantPanel | None = None

        # --- Drag-to-grant button (preferred UX when available) ---
        if DragToGrantPanel.is_supported():
            self.btn_drag: QPushButton | None = QPushButton()
            self.btn_drag.setEnabled(not self._fda_granted)
            self.btn_drag.clicked.connect(self._show_drag_panel)
            layout.addWidget(self.btn_drag)
        else:
            self.btn_drag = None

        # --- Standard fallback: open System Settings manually ---
        self.btn_fda = QPushButton()
        self.btn_fda.setEnabled(not self._fda_granted)
        self.btn_fda.clicked.connect(self._request_full_disk_access)
        layout.addWidget(self.btn_fda)
        if self.btn_drag is not None:
            self.btn_fda.setVisible(False)

        if self._sandboxed:
            self.btn_volumes: QPushButton | None = QPushButton()
            self.btn_volumes.clicked.connect(self._grant_volumes)
            layout.addWidget(self.btn_volumes)
        else:
            self.btn_volumes = None

        # --- Specific target folder via NSOpenPanel (only when outside ~ and /Volumes) ---
        if (
            self._sandboxed
            and self._promoted_target
            and self._promoted_target not in ("/", "/Volumes", self._home_path)
        ):
            self.btn_target = QPushButton()
            self.btn_target.clicked.connect(self._grant_target_deferred)
            layout.addWidget(self.btn_target)
        else:
            self.btn_target = None

        self._fda_granted_live = False  # FDA toggled on while this dialog was open
        self._lbl_hint = QLabel()
        self._lbl_hint.setWordWrap(True)
        layout.addWidget(self._lbl_hint)

        layout.addStretch()

        bottom_layout = QHBoxLayout()
        self.btn_restart = QPushButton()
        bind_theme(self.btn_restart, self._style_restart_button)
        self.btn_restart.clicked.connect(relaunch_app)
        self.btn_restart.setVisible(False)
        bottom_layout.addWidget(self.btn_restart)
        bottom_layout.addStretch()

        self._btn_close = QPushButton()
        self._btn_close.clicked.connect(self.accept)
        bottom_layout.addWidget(self._btn_close)
        layout.addLayout(bottom_layout)

        # Owned child timers so closing/deleting the dialog stops them safely
        self._grant_target_timer = QTimer(self)
        self._grant_target_timer.setSingleShot(True)
        self._grant_target_timer.setInterval(0)
        self._grant_target_timer.timeout.connect(self._grant_target)

        self._auto_accept_timer = QTimer(self)
        self._auto_accept_timer.setSingleShot(True)
        self._auto_accept_timer.setInterval(400)
        self._auto_accept_timer.timeout.connect(self.accept)

        # Background polling: continuously detect when FDA is toggled ON in System Settings
        self._fda_poll_timer = QTimer(self)
        self._fda_poll_timer.setInterval(600)
        self._fda_poll_timer.timeout.connect(self._update_button_states)
        self._fda_poll_timer.start()

        self.retranslate_ui()
        # Re-colour the state hint when the appearance changes.
        bind_theme(self, self._apply_hint)

    def _description_text(self) -> str:
        target_path = self.target_path
        if target_path and self._sandboxed:
            desc_text = safe_tr(
                "ATBCmder needs your permission to access:\n%s\n\n"
                "💡 Two switches to unlock full file superpowers:\n"
                "1. Full Disk Access (FDA) — unlocks system-protected user data.\n"
                "2. External Disks (/Volumes) — frees you from the App Store sandbox for all folders.\n\n"
                "We know this 'two-step permission dance' feels a bit silly, but Apple's strict sandbox guidelines leave us no choice. Thanks a million for your patience, awesome user! (つд⊂)",
                target_path,
            )
        elif self._sandboxed:
            desc_text = tr(
                "Because this version of ATBCmder is distributed via the Mac App Store, "
                "it runs inside a secure sandbox.\n\n"
                "💡 Two switches to unlock full file superpowers:\n"
                "1. Full Disk Access (FDA) — unlocks system-protected user data.\n"
                "2. External Disks (/Volumes) — frees you from the App Store sandbox for all folders.\n\n"
                "We know this 'two-step permission dance' feels a bit silly, but Apple's strict sandbox guidelines leave us no choice. Thanks a million for your patience, awesome user! (つд⊂)"
            )
        elif target_path:
            desc_text = safe_tr(
                "ATBCmder needs your permission to access:\n\n%s\n\n"
                "macOS protects some user data separately from normal filesystem permissions. "
                "You can open System Settings below and manually allow ATBCmder to access protected data.",
                target_path,
            )
        else:
            desc_text = tr(
                "macOS protects some user data separately from normal filesystem permissions.\n\n"
                "You can open System Settings below and manually allow ATBCmder to access "
                "protected data."
            )

        return desc_text

    def retranslate_ui(self) -> None:
        """Re-apply every translatable string (called on live language change)."""
        self.setWindowTitle(tr("Grant Filesystem Access"))
        self._lbl_title.setText(tr("Grant Filesystem Access"))
        self.lbl_desc.setText(self._description_text())
        fda_text = tr("Full Disk Access Granted ✓")
        if self.btn_drag is not None:
            self.btn_drag.setText(
                fda_text if self._fda_granted else tr("Drag Icon to Grant Full Disk Access…")
            )
            self.btn_drag.setToolTip(
                tr(
                    "Opens a floating panel with the ATBCmder icon.\n"
                    "Drag the icon into the Full Disk Access list in System Settings\n"
                    "to grant permission without clicking [+]."
                )
            )
        self.btn_fda.setText(fda_text if self._fda_granted else tr("Open Full Disk Access Settings…"))
        self.btn_fda.setToolTip(
            tr(
                "Opens macOS System Settings → Privacy & Security → Full Disk Access.\n"
                "macOS requires this permission to be enabled manually."
            )
        )
        if self.btn_volumes is not None:
            self.btn_volumes.setText(tr("Grant Access to External Disks (/Volumes)"))
            self.btn_volumes.setToolTip(
                tr(
                    "Recommended: One-click ticket to unlock all drives and folders across your Mac (/Volumes).\n"
                    "Say goodbye to App Store sandbox prompts forever!"
                )
            )
        if self.btn_target is not None:
            self.btn_target.setText(safe_tr("Grant Access to Folder (%s)", self._promoted_target))
            self.btn_target.setToolTip(
                tr("Just passing by? Grants temporary access to this folder only.")
            )
        self._apply_hint()
        self.btn_restart.setText(tr("Restart ATBCmder Now"))
        self._btn_close.setText(tr("Done"))
        # Re-apply state-dependent labels (granted ✓ texts) on top of the defaults.
        self._update_button_states()

    @staticmethod
    def _tokens() -> ThemeTokens:
        return ThemeManager.instance().tokens()

    def _style_restart_button(self) -> None:
        self.btn_restart.setStyleSheet(accent_button_qss(self._tokens(), radius=4, padding="6px 14px"))

    def _apply_hint(self) -> None:
        if self._fda_granted_live:
            self._lbl_hint.setText(tr(
                "<i>✓ Full Disk Access granted! Please restart ATBCmder for changes to take full effect.</i>"
            ))
            self._lbl_hint.setStyleSheet(f"color: {self._tokens().success}; font-size: {font_px('caption')}px; font-weight: bold;")
        elif self._fda_granted:
            self._lbl_hint.setText(tr(
                "<i>✓ Full Disk Access is already granted. "
                "If ATBCmder still cannot read some folders, try quitting and restarting the app.</i>"
            ))
            self._lbl_hint.setStyleSheet(f"color: {self._tokens().success}; font-size: {font_px('caption')}px;")
        else:
            self._lbl_hint.setText(tr(
                "<i>Full Disk Access is a macOS permission for protected user data. "
                "After enabling it in System Settings, <b>quit and relaunch ATBCmder</b> "
                "for the permission to take effect.</i>"
            ))
            self._lbl_hint.setStyleSheet(f"color: {self._tokens().secondary}; font-size: {font_px('caption')}px;")

    def exec(self) -> int:
        """Run event loop without AppKit modal session to allow OS termination.

        Qt's standard QDialog.exec() creates an AppKit modal session, which causes
        QCocoaApplicationDelegate to actively reject OS termination requests
        (like the 'Quit & Reopen' button in System Settings).

        By running a QEventLoop with setModal(False), callers still wait synchronously
        matching exec() semantics, but macOS can gracefully terminate and relaunch
        the application.
        """
        from PySide6.QtCore import QEventLoop
        from PySide6.QtWidgets import QApplication

        self.setModal(False)
        res = [0]

        def _on_finished(code: int) -> None:
            res[0] = code
            loop.quit()

        loop = QEventLoop(self)
        self.finished.connect(_on_finished)
        app = QApplication.instance()
        if app is not None:
            app.aboutToQuit.connect(loop.quit)
        self.show()
        loop.exec()
        return res[0]

    def _stop_owned_timers(self) -> None:
        for timer_attr in ("_fda_poll_timer", "_grant_target_timer", "_auto_accept_timer"):
            timer = getattr(self, timer_attr, None)
            if timer is not None and shiboken6.isValid(timer) and timer.isActive():
                timer.stop()

    def _teardown_drag_panel(self) -> None:
        panel = getattr(self, "_drag_panel", None)
        if panel is None:
            return
        self._drag_panel = None
        for sig, slot in (
            (getattr(panel, "drag_completed", None), self._on_drag_completed),
            (getattr(panel, "granted", None), self._on_drag_granted),
            (getattr(panel, "dismissed", None), self._on_drag_dismissed),
        ):
            if sig is not None:
                try:
                    sig.disconnect(slot)
                except (RuntimeError, TypeError):
                    pass
        try:
            panel.close()
        except (RuntimeError, AttributeError):
            pass
        if shiboken6.isValid(panel):
            panel.deleteLater()

    def _cleanup_resources(self) -> None:
        self._stop_owned_timers()
        self._teardown_drag_panel()

    def done(self, result: int) -> None:
        self._cleanup_resources()
        super().done(result)

    def closeEvent(self, event) -> None:
        self._cleanup_resources()
        super().closeEvent(event)

    # ------------------------------------------------------------------
    # Button state
    # ------------------------------------------------------------------

    def _on_fda_granted_restart(self) -> None:
        """Handle Full Disk Access being granted in System Settings.

        Updates the UI to reflect the permission grant and exposes a manual
        'Restart ATBCmder Now' button. We do NOT restart automatically on a timer
        so that we respect the user's choice (e.g. if they click 'Later' in the
        macOS system dialog or want to finish current work before restarting).
        If the user clicks 'Quit & Reopen' in the macOS dialog, macOS sends
        terminate: which our non-modal exec loop allows to proceed immediately.
        """
        self._fda_granted = True
        if hasattr(self, "btn_fda") and self.btn_fda:
            self.btn_fda.setText(tr("Full Disk Access Granted ✓"))
            self.btn_fda.setEnabled(False)
        if hasattr(self, "btn_drag") and self.btn_drag:
            self.btn_drag.setText(tr("Full Disk Access Granted ✓"))
            self.btn_drag.setEnabled(False)
        self._fda_granted_live = True
        self._apply_hint()
        if hasattr(self, "btn_restart"):
            self.btn_restart.setVisible(True)

    def _update_button_states(self) -> None:
        if not shiboken6.isValid(self):
            return
        if self._sandboxed:
            mgr = get_bookmark_manager()
            has_vol = mgr.has_access_to("/Volumes")
            has_home = mgr.has_access_to(self._home_path)
            if self.btn_volumes:
                if has_vol and has_home:
                    self.btn_volumes.setText(tr("External Disks Access Granted ✓"))
                    self.btn_volumes.setEnabled(False)
                elif has_vol and not has_home:
                    self.btn_volumes.setText(tr("Grant Access to Home Directory (~)"))
                    self.btn_volumes.setEnabled(True)
            target_check = self._promoted_target or self.target_path
            if self.btn_target and target_check and mgr.has_access_to(target_check):
                self.btn_target.setText(tr("Folder Access Granted ✓"))
                self.btn_target.setEnabled(False)

        # Re-check FDA in case user just granted it while dialog was open
        if not self._fda_granted and has_full_disk_access():
            self._fda_granted = True
            if hasattr(self, "_fda_poll_timer") and self._fda_poll_timer.isActive():
                self._fda_poll_timer.stop()
            self._on_fda_granted_restart()

    # ------------------------------------------------------------------
    # Actions
    # ------------------------------------------------------------------

    def _show_drag_panel(self) -> None:
        """Open System Settings and show the floating drag panel.

        This dialog is hidden while the drag panel is visible so that when
        the user clicks the drag panel (making ATBCmder the active app), the
        modal dialog doesn't jump to the front and block the flow.
        The dialog is restored when the panel is dismissed or after grant.
        """
        open_full_disk_access_settings()

        # Re-show existing panel if already active
        if self._drag_panel is not None:
            self._drag_panel.show()
            if getattr(self._drag_panel, "_showing", False):
                self.hide()
            return

        self._drag_panel = DragToGrantPanel(
            permission_name="Full Disk Access",
            parent=self,
        )
        self._drag_panel.drag_completed.connect(self._on_drag_completed)
        self._drag_panel.granted.connect(self._on_drag_granted)
        self._drag_panel.dismissed.connect(self._on_drag_dismissed)

        self._drag_panel.show()
        if getattr(self._drag_panel, "_showing", False):
            # Hide this dialog only after panel successfully shows so there is no window
            # that jumps to front when ATBCmder is activated by the panel click.
            self.hide()
        else:
            # Fallback if floating panel failed to show: keep dialog visible
            # and unhide manual button so user is never stranded
            self.btn_fda.setVisible(True)

    def _on_drag_completed(self) -> None:
        """Drag session started — FDA not yet confirmed."""

    def _on_drag_granted(self) -> None:
        """FDA polling confirmed permission is now active."""
        self._teardown_drag_panel()
        if not shiboken6.isValid(self):
            return
        # Restore dialog in background without stealing focus or activating
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating, True)
        self.show()
        self._on_fda_granted_restart()

    def _on_drag_dismissed(self) -> None:
        """User closed the drag panel without completing the grant."""
        self._teardown_drag_panel()
        if not shiboken6.isValid(self):
            return
        # Restore dialog in background without aggressively forcing to front
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating, True)
        self.show()


    def _reposition_beside_system_settings(self) -> None:
        """Move this dialog to the left portion of the screen.

        System Settings opens roughly in the upper-centre/right area.
        Placing our dialog at the left edge lets both windows coexist
        without overlap on typical 13-inch and larger screens.
        """
        from PySide6.QtWidgets import QApplication
        screen = self.screen() or QApplication.primaryScreen()
        if screen is None:
            return
        avail = screen.availableGeometry()
        # Cap to ~40% of screen width so System Settings has room on the right
        target_w = min(self.width(), max(440, avail.width() * 2 // 5))
        target_h = min(self.height(), avail.height() - 120)
        self.resize(target_w, target_h)
        # Left edge, vertically in the upper third
        x = avail.left() + 20
        y = avail.top() + max(60, (avail.height() - target_h) // 3)
        self.move(x, y)
        QApplication.processEvents()

    def _request_full_disk_access(self) -> None:
        """Open System Settings → Full Disk Access and guide the user through the steps."""
        # Move this dialog to the left so it doesn't overlap System Settings
        self._reposition_beside_system_settings()

        if not open_full_disk_access_settings():
            QMessageBox.warning(
                self,
                tr("Unable to Open System Settings"),
                tr(
                    "Open System Settings → Privacy & Security → Full Disk Access, "
                    "then enable ATBCmder manually."
                ),
            )
            return

        # Give the user clear step-by-step instructions and a restart reminder.
        # Since this dialog is placed at the left edge of the screen, the QMessageBox
        # (centered over self) will also be on the left side, keeping it completely
        # staggered and visible alongside the System Settings window on the right.
        QMessageBox.information(
            self,
            tr("Grant Full Disk Access"),
            tr(
                "System Settings has been opened.\n\n"
                "Steps:\n"
                "  1. In the Full Disk Access list, find ATBCmder.\n"
                "     (If it is not listed, click the [+] button and add it manually.)\n"
                "  2. Toggle the switch next to ATBCmder to ON.\n"
                "  3. Close System Settings.\n"
                "  4. Quit ATBCmder completely and relaunch it.\n\n"
                "Full Disk Access takes effect only after restarting the app."
            ),
        )

        # After the user dismisses the guide, re-check if FDA is now active
        # (some users enable it without restarting when the process already has the token).
        self._update_button_states()

    def _grant_volumes(self) -> None:
        mgr = get_bookmark_manager()
        granted_any = False

        # Step 1: Request /Volumes if not already granted.
        # (If the user selects 'Macintosh HD' inside /Volumes, this single step
        # resolves to '/' and unlocks both /Volumes and ~ simultaneously!)
        if not mgr.has_access_to("/Volumes"):
            if mgr.request_access("/Volumes", self):
                granted_any = True
                self.access_granted.emit("/Volumes")
            else:
                QMessageBox.warning(self, tr("Access Denied"), tr("Permission was not granted."))
                return

        # Step 2: If Personal Home (~) is still not covered (e.g. user clicked
        # Grant Access directly on /Volumes without selecting Macintosh HD),
        # automatically chain the Home directory request so both are unlocked
        # from this single button click.
        if not mgr.has_access_to(self._home_path):
            if mgr.request_access(self._home_path, self):
                granted_any = True
                self.access_granted.emit(self._home_path)
            elif not granted_any:
                QMessageBox.warning(self, tr("Access Denied"), tr("Permission was not granted."))
                return

        self._update_button_states()
        if granted_any:
            self._auto_accept_if_target_granted()

    def _grant_target_deferred(self) -> None:
        """Defer the NSOpenPanel call so the Qt event loop is idle first.

        Calling NSOpenPanel.runModal() synchronously from within a Qt signal
        handler can block Qt's native event processing and cause the UI to
        appear frozen.  Deferring via a child QTimer lets the current
        handler return before the modal sheet opens.
        """
        if self.btn_target:
            self.btn_target.setEnabled(False)
            self.btn_target.setText(tr("Opening file picker…"))
        self._grant_target_timer.start(0)

    def _grant_target(self) -> None:
        if not shiboken6.isValid(self):
            return
        target = self._promoted_target or self.target_path
        if not target:
            return
        mgr = get_bookmark_manager()
        granted = mgr.request_access(target, self)
        if not shiboken6.isValid(self):
            return
        if granted:
            self._update_button_states()
            self.access_granted.emit(target)
            self._auto_accept_if_target_granted()
        else:
            # Re-enable button so user can try again
            if self.btn_target:
                self.btn_target.setText(safe_tr("Grant Access to Folder (%s)", target))
                self.btn_target.setEnabled(True)
            QMessageBox.warning(self, tr("Access Denied"), tr("Permission was not granted."))

    def _auto_accept_if_target_granted(self) -> None:
        """Close the dialog automatically when the target access is now granted.

        Only auto-closes when the dialog was triggered by a specific path
        (i.e., ``target_path`` is set) and that path is now covered by a
        bookmark.  When opened manually from the menu without a path, the
        user may want to grant multiple permissions so we leave it open.
        """
        if self.target_path:
            mgr = get_bookmark_manager()
            if mgr.has_access_to(self.target_path) or (
                self._promoted_target and mgr.has_access_to(self._promoted_target)
            ):
                # Brief delay so the user can see the "✓ Granted" button state.
                self._auto_accept_timer.start(400)
