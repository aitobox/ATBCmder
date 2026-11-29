"""
Drive bars, the VFS list and network connection commands.

Split out of ``main_window.py`` (issue #130).
"""
from __future__ import annotations

from PySide6.QtGui import QAction
from PySide6.QtWidgets import QMessageBox

from ..core.i18n import tr
from .main_window_support import _safe_delete_later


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
                tr("Available") if ("smb" in available_schemes or get_driver("smb") is not None) else tr("Not implemented"),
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
        QMessageBox.information(self, tr("Map Network Drive"), tr("Network drive mapping is not yet implemented on this platform."))

    def cmd_NetworkConnect(self) -> None:
        """Quick-connect: open a lightweight dialog to connect without saving."""
        from .network_connection_dialog import NetworkConnectionDialog
        dlg = NetworkConnectionDialog(self)
        try:
            if dlg.exec():
                self.left_panel._refresh_drive_list()
                self.right_panel._refresh_drive_list()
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
                self.left_panel._refresh_drive_list()
                self.right_panel._refresh_drive_list()
                self._rebuild_saved_connections_menu()
                if dlg.connect_uri:
                    self._navigate_vfs(dlg.connect_uri)
            else:
                # User closed — still refresh in case they saved/deleted connections
                self.left_panel._refresh_drive_list()
                self.right_panel._refresh_drive_list()
                self._rebuild_saved_connections_menu()
        finally:
            _safe_delete_later(dlg)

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
                    lambda checked=False, uri=conn.uri: self._navigate_vfs(uri)
                )
                menu.addAction(act)
        menu.addSeparator()
        manage_act = QAction(tr("Manage Connections..."), menu)
        manage_act.triggered.connect(self.cmd_ManageConnections)
        menu.addAction(manage_act)
