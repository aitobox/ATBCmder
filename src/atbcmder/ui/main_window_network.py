"""
Drive bars, the VFS list and network connection commands.

Split out of ``main_window.py`` (issue #130).
"""
from __future__ import annotations

from PySide6.QtCore import QThread, Signal
from PySide6.QtGui import QAction
from PySide6.QtWidgets import QMessageBox

from ..core import volume_eject

from ..core.i18n import safe_tr, tr
from ..utils.path_utils import real_home
from ..utils.qt_utils import delete_thread_when_finished
from .main_window_support import _safe_delete_later
from .in_window_feedback import notify_in_window

# Protocol family -> (display name, URL schemes). Display names are product names, not translated.
_PROTOCOL_FAMILIES: dict[str, tuple[str, tuple[str, ...]]] = {
    "ftp": ("FTP", ("ftp", "ftps")),
    "sftp": ("SFTP", ("sftp",)),
    "smb": ("Samba", ("smb",)),
    "webdav": ("WebDAV", ("webdav", "webdavs")),
    "gdrive": ("Google Drive", ("gdrive",)),
}


class _EjectThread(QThread):
    """Run ``diskutil`` for :func:`volume_eject.eject` off the GUI thread."""

    done = Signal(bool, str)

    def __init__(self, volume: volume_eject.Volume, force: bool) -> None:
        super().__init__()
        self.volume = volume
        self.force = force

    def run(self) -> None:
        ok, message = volume_eject.eject(self.volume, self.force)
        self.done.emit(ok, message)


class NetworkMixin:
    """Drive bars, the VFS list and network connection commands. Mixed into ``MainWindow``."""

    def cmd_OpenVirtualFileSystemList(self) -> None:
        """Show available virtual filesystem list (archives, network)."""
        from PySide6.QtWidgets import QDialog, QDialogButtonBox, QVBoxLayout, QTableWidget, QTableWidgetItem
        dlg = QDialog(self)
        dlg.setWindowTitle(tr("Virtual Filesystems"))
        layout = QVBoxLayout(dlg)
        table = QTableWidget(0, 3, dlg)
        table.setHorizontalHeaderLabels([tr("Type"), tr("Description"), tr("Status")])
        from ..platform.capabilities import feature_available
        from ..vfs.registry import get_driver, list_schemes
        available_schemes = set(list_schemes())
        items = [
            (tr("Archive (zip/7z/rar/tar)"), tr("Read-only archive VFS"), tr("Available")),
            (
                tr("FTP/SFTP"),
                tr("Network VFS"),
                tr("Available") if ("ftp" in available_schemes or "sftp" in available_schemes or get_driver("sftp") is not None) else tr("Not implemented"),
            ),
            (
                tr("Samba"),
                tr("SMB VFS"),
                (tr("Available") if ("smb" in available_schemes or get_driver("smb") is not None) else tr("Not implemented"))
                if feature_available("smb_mount") else tr("Not available on Linux"),
            ),
            (
                tr("WebDAV"),
                tr("WebDAV VFS"),
                tr("Available") if ("webdav" in available_schemes or get_driver("webdav") is not None) else tr("Not implemented"),
            ),
            (
                tr("Google Drive"),
                tr("Cloud VFS"),
                tr("Available") if ("gdrive" in available_schemes or get_driver("gdrive") is not None) else tr("Not implemented"),
            ),
            (
                tr("Dropbox"),
                tr("Cloud VFS"),
                tr("Available") if ("dropbox" in available_schemes or get_driver("dropbox") is not None) else tr("Not implemented"),
            ),
        ]
        for row, (typ, desc, status) in enumerate(items):
            table.insertRow(row)
            table.setItem(row, 0, QTableWidgetItem(typ))
            table.setItem(row, 1, QTableWidgetItem(desc))
            table.setItem(row, 2, QTableWidgetItem(status))
        if not items:
            table.setRowCount(1)
            table.setItem(0, 0, QTableWidgetItem(tr("No VFS plugins available")))
        table.resizeColumnsToContents()
        layout.addWidget(table)
        btn_box = QDialogButtonBox(QDialogButtonBox.StandardButton.Close, dlg)
        btn_box.rejected.connect(dlg.reject)
        layout.addWidget(btn_box)
        try:
            dlg.exec()
        finally:
            _safe_delete_later(dlg)

    def cmd_OpenDriveByIndex(self, index: int) -> None:
        """Navigate active panel to drive at given index."""
        panel = self.active_panel
        if panel and 0 <= index < panel.drive_combo.count():
            panel.drive_combo.setCurrentIndex(index)
            panel._on_drive_combo_changed(index)

    def eject_path(self, path: str) -> None:
        """Eject (or, for a network share, unmount) the volume holding *path*."""
        volume = volume_eject.ejectable_volume(path)
        if volume is None:
            self._show_panel_message(tr("This folder is not on a volume that can be ejected."), 4000)
            return
        self._start_eject(volume, force=False)

    def cmd_Eject(self) -> None:
        """Eject (or, for a network share, unmount) the volume the active panel shows."""
        model = self.active_panel.current_model() if self.active_panel else None
        path = model.current_path if model else ""
        self.eject_path(path)

    def _start_eject(self, volume: volume_eject.Volume, force: bool) -> None:
        threads: set[_EjectThread] | None = getattr(self, "_eject_threads", None)
        if threads is None:
            threads = self._eject_threads = set()
        if any(t.volume == volume for t in threads):
            return
        # Leave the volume first, or ATBCmder's own folder watchers keep it busy.
        home = real_home()
        for panel in (self.left_panel, self.right_panel):
            for model in panel.all_models() if panel else []:
                if volume_eject.is_on_volume(model.current_path, volume):
                    model.navigate_to(home)
        thread = _EjectThread(volume, force)
        thread.done.connect(lambda ok, message, t=thread: self._on_eject_done(t, ok, message))
        threads.add(thread)
        self._show_panel_message(safe_tr("Ejecting %s...", volume.name), 3000)
        thread.start()

    def _on_eject_done(self, thread: _EjectThread, ok: bool, message: str) -> None:
        getattr(self, "_eject_threads", set()).discard(thread)
        delete_thread_when_finished(thread)
        volume = thread.volume
        if ok:
            self._show_panel_message(safe_tr("%s was ejected. You can remove it now.", volume.name), 5000)
            for panel in (getattr(self, "left_panel", None), getattr(self, "right_panel", None)):
                if panel is not None:
                    if hasattr(panel, "_refresh_drive_list"):
                        panel._refresh_drive_list()
                    if hasattr(panel, "refresh_sidebars"):
                        panel.refresh_sidebars()
            return
        if thread.force:
            QMessageBox.warning(
                self, tr("Eject"), safe_tr("Could not eject %s:\n\n%s", volume.name, message or tr("Unknown error"))
            )
            return
        answer = QMessageBox.question(
            self,
            tr("Eject"),
            safe_tr(
                "Could not eject %s, probably because a program is using it:\n\n%s\n\n"
                "Force the eject? Programs with open files on it may lose unsaved changes.",
                volume.name,
                message or tr("Unknown error"),
            ),
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        )
        if answer == QMessageBox.StandardButton.Yes:
            self._start_eject(volume, force=True)

    def cmd_GoToNextDrive(self) -> None:
        """Open the next local drive in the active panel's drive list (wraps around)."""
        self._step_drive(1)

    def cmd_GoToPrevDrive(self) -> None:
        """Open the previous local drive in the active panel's drive list (wraps around)."""
        self._step_drive(-1)

    def _step_drive(self, step: int) -> None:
        panel = self.active_panel
        combo = getattr(panel, "drive_combo", None) if panel else None
        if combo is None:
            return
        # Network entries may prompt for a password, so cycling stays on local volumes.
        drives = [i for i in range(combo.count()) if combo.itemData(i) and "://" not in str(combo.itemData(i))]
        if not drives:
            return
        current = combo.currentIndex()
        if current in drives:
            target = drives[(drives.index(current) + step) % len(drives)]
        else:
            later = [i for i in drives if (i > current if step > 0 else i < current)]
            target = (later[0] if step > 0 else later[-1]) if later else drives[0 if step > 0 else -1]
        self.cmd_OpenDriveByIndex(target)

    def cmd_SrcOpenDrives(self) -> None:
        """Show drives popup for active panel."""
        panel = self.active_panel
        if panel:
            panel.drive_combo.showPopup()

    def cmd_LeftOpenDrives(self) -> None:
        """Show drives popup for left panel."""
        self._set_active_panel(self.left_panel)
        self.left_panel.drive_combo.setFocus()
        self.left_panel.drive_combo.showPopup()

    def cmd_RightOpenDrives(self) -> None:
        """Show drives popup for right panel."""
        self._set_active_panel(self.right_panel)
        self.right_panel.drive_combo.setFocus()
        self.right_panel.drive_combo.showPopup()

    def cmd_MapNetworkDrive(self) -> None:
        """Map a network drive — platform-specific."""
        notify_in_window(self, tr("Network drive mapping is not yet implemented on this platform."))

    def cmd_NetworkConnect(self) -> None:
        """Quick-connect: open a lightweight dialog to connect without saving."""
        self._open_network_connect_dialog()

    def cmd_FTPQuickConnect(self) -> None:
        self._open_network_connect_dialog("ftp")

    def cmd_SFTPConnect(self) -> None:
        self._open_network_connect_dialog("sftp")

    def cmd_SambaConnect(self) -> None:
        from ..platform.capabilities import feature_available, notify_feature_unavailable
        if not feature_available("smb_mount"):
            notify_feature_unavailable(self, tr("Samba"))
            return
        self._open_network_connect_dialog("smb")

    def cmd_WebDAVConnect(self) -> None:
        self._open_network_connect_dialog("webdav")

    def cmd_GDriveConnect(self) -> None:
        self._open_network_connect_dialog("gdrive")

    def cmd_FTPDisconnect(self) -> None:
        self._disconnect_protocol("ftp")

    def cmd_SFTPDisconnect(self) -> None:
        self._disconnect_protocol("sftp")

    def cmd_SambaDisconnect(self) -> None:
        self._disconnect_protocol("smb")

    def cmd_WebDAVDisconnect(self) -> None:
        self._disconnect_protocol("webdav")

    def cmd_GDriveDisconnect(self) -> None:
        self._disconnect_protocol("gdrive")

    def _refresh_drive_lists(self) -> None:
        """Re-sample drives once and repopulate both panels' drive combos."""
        from .file_panel import collect_drive_snapshot
        drives = collect_drive_snapshot()
        self.left_panel._refresh_drive_list(drives)
        self.right_panel._refresh_drive_list(drives)

    def cmd_RefreshNetwork(self) -> None:
        """Reload saved connections into the drive lists and the Saved Connections menu."""
        self._refresh_drive_lists()
        self._rebuild_saved_connections_menu()
        self._show_panel_message(tr("Network connections refreshed."), 3000)

    def _disconnect_protocol(self, family: str) -> None:
        """Close one live session of *family*: the active panel's, the only one, or a chosen one."""
        from ..vfs.session_cache import VFSSessionCache

        label, schemes = _PROTOCOL_FAMILIES[family]
        panel = self.active_panel
        model = panel.current_model() if panel else None
        current_key = VFSSessionCache.session_key(model.current_path) if model else ""
        keys = [key for key, _driver in VFSSessionCache.iter_session_items()
                if key.split("://", 1)[0] in schemes]
        if current_key and current_key.split("://", 1)[0] in schemes:
            key = current_key
        elif not keys:
            notify_in_window(self, safe_tr("No active %s connections.", label))
            return
        elif len(keys) == 1:
            key = keys[0]
        else:
            from PySide6.QtWidgets import QInputDialog
            key, ok = QInputDialog.getItem(self, tr("Network Disconnect"),
                                           tr("Select network connection to disconnect:"), keys, 0, False)
            if not ok or not key:
                return
        self._close_network_session(key)

    def _close_network_session(self, key: str) -> None:
        """Disconnect session *key* and send every panel tab browsing it back to the home folder."""
        from ..vfs.session_cache import VFSSessionCache

        models = [
            model
            for panel in (self.left_panel, self.right_panel) if panel
            for tab in panel.tabs
            if (model := getattr(tab, "model", None)) is not None
            and VFSSessionCache.session_key(model.current_path) == key
        ]
        VFSSessionCache.disconnect_key(key, models[0].current_path if models else "")
        for model in models:
            model.navigate_to(real_home())
        self._show_panel_message(safe_tr("Disconnected from %s", key), 4000)

    def _open_network_connect_dialog(self, scheme: str | None = None) -> None:
        """Open the connect dialog, with *scheme* preselected when given."""
        from .network_connection_dialog import NetworkConnectionDialog
        dlg = NetworkConnectionDialog(self)
        if scheme:
            index = dlg.scheme_combo.findText(scheme)
            if index >= 0:
                dlg.scheme_combo.setCurrentIndex(index)
        try:
            if dlg.exec():
                self._refresh_drive_lists()
                self._rebuild_saved_connections_menu()
                if dlg.result_url:
                    self._navigate_vfs(dlg.result_url)
        finally:
            _safe_delete_later(dlg)

    def cmd_ManageConnections(self) -> None:
        """Open the full CRUD Connection Manager dialog."""
        from .connection_manager_dialog import ConnectionManagerDialog
        dlg = ConnectionManagerDialog(self)
        try:
            if dlg.exec():
                # User clicked Connect
                self._refresh_drive_lists()
                self._rebuild_saved_connections_menu()
                if dlg.connect_uri:
                    self._navigate_vfs(dlg.connect_uri)
            else:
                # User closed — still refresh in case they saved/deleted connections
                self._refresh_drive_lists()
                self._rebuild_saved_connections_menu()
        finally:
            _safe_delete_later(dlg)

    def _open_saved_connection(self, uri: str, label: str) -> None:
        from ..vfs.session_cache import VFSSessionCache
        VFSSessionCache.open_saved(uri, label)
        self._navigate_vfs(uri)

    def _navigate_vfs(self, uri: str) -> None:
        from .network_credentials_helper import resolve_or_prompt_network_credentials
        proceed, target_uri = resolve_or_prompt_network_credentials(self, uri)
        if not proceed:
            return
        self.active_panel.add_tab(target_uri or uri)

    def _rebuild_saved_connections_menu(self) -> None:
        """Repopulate the Saved Connections submenu from ConnectionManager."""
        menu = self._saved_connections_menu
        menu.clear()
        try:
            from ..vfs.connection_manager import ConnectionManager
            cm = ConnectionManager()
            conns = cm.list_connections()
        except Exception:
            conns = []

        if not conns:
            empty = QAction(tr("(No saved connections)"), menu)
            empty.setEnabled(False)
            menu.addAction(empty)
        else:
            for conn in conns:
                label = conn.label or f"{conn.scheme}://{conn.host}"
                icon_map = {
                    "sftp": "🔐",
                    "ftp": "📂",
                    "ftps": "🔒",
                    "smb": "🖧",
                    "webdav": "🌐",
                    "webdavs": "🔐",
                    "gdrive": "☁️",
                    "dropbox": "📦",
                }
                icon = icon_map.get(conn.scheme, "🔌")
                act = QAction(f"{icon} {label}", menu)
                act.setToolTip(conn.uri)
                act.triggered.connect(
                    lambda checked=False, uri=conn.uri, label=conn.label: self._open_saved_connection(uri, label)
                )
                menu.addAction(act)
        menu.addSeparator()
        manage_act = QAction(tr("Manage Connections..."), menu)
        manage_act.triggered.connect(self.cmd_ManageConnections)
        menu.addAction(manage_act)
