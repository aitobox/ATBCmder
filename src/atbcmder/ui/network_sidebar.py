"""
Network sidebar for displaying saved network connections.
"""
from PySide6.QtWidgets import (
    QWidget, QVBoxLayout, QTreeWidget, QTreeWidgetItem, QMenu, QMessageBox
)
from PySide6.QtCore import Qt, Signal

from ..vfs.connection_manager import ConnectionManager
from ..vfs.session_cache import VFSSessionCache
from .network_connection_dialog import NetworkConnectionDialog
from ..core.i18n import tr

class NetworkSidebar(QWidget):
    connection_activated = Signal(str)  # Emits the vfs URI when double-clicked
    disconnect_requested = Signal(str)  # Emits when disconnect is clicked

    def __init__(self, parent=None):
        super().__init__(parent)
        self.conn_manager = ConnectionManager()
        
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        
        self.tree = QTreeWidget()
        self.tree.setHeaderHidden(True)
        self.tree.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.tree.customContextMenuRequested.connect(self.show_context_menu)
        self.tree.itemDoubleClicked.connect(self.on_item_double_clicked)
        
        layout.addWidget(self.tree)
        
        self.refresh()

    def refresh(self):
        self.tree.clear()
        self.conn_manager.load()
        
        # Group by protocol
        schemes = {}
        for conn in self.conn_manager.list_connections():
            if conn.scheme not in schemes:
                schemes[conn.scheme] = []
            schemes[conn.scheme].append(conn)
            
        for scheme, conns in schemes.items():
            scheme_item = QTreeWidgetItem(self.tree, [scheme.upper()])
            scheme_item.setFlags(scheme_item.flags() & ~Qt.ItemFlag.ItemIsSelectable)
            
            for conn in conns:
                conn_item = QTreeWidgetItem(scheme_item, [conn.label])
                conn_item.setData(0, Qt.ItemDataRole.UserRole, conn.label)
                
            scheme_item.setExpanded(True)

    def show_context_menu(self, pos):
        item = self.tree.itemAt(pos)
        if not item or not item.data(0, Qt.ItemDataRole.UserRole):
            # Probably clicked empty space or category header
            menu = QMenu(self)
            add_act = menu.addAction(tr("Add Connection..."))
            add_act.triggered.connect(self.add_connection)
            menu.exec(self.tree.mapToGlobal(pos))
            return

        label = item.data(0, Qt.ItemDataRole.UserRole)
        conn = self.conn_manager.get_connection(label)
        
        menu = QMenu(self)
        conn_act = menu.addAction(tr("Connect"))
        disc_act = menu.addAction(tr("Disconnect"))
        edit_act = menu.addAction(tr("Edit..."))
        del_act = menu.addAction(tr("Delete"))
        
        conn_act.triggered.connect(lambda: self.connection_activated.emit(conn.uri))
        disc_act.triggered.connect(lambda: self.disconnect_connection(conn.uri))
        edit_act.triggered.connect(lambda: self.edit_connection(label))
        del_act.triggered.connect(lambda: self.delete_connection(label))
        
        menu.exec(self.tree.mapToGlobal(pos))

    def on_item_double_clicked(self, item, column):
        label = item.data(0, Qt.ItemDataRole.UserRole)
        if label:
            conn = self.conn_manager.get_connection(label)
            if conn:
                self.connection_activated.emit(conn.uri)

    def add_connection(self):
        dlg = NetworkConnectionDialog(self)
        if dlg.exec():
            self.refresh()
            if dlg.result_url:
                self.connection_activated.emit(dlg.result_url)

    def edit_connection(self, label: str):
        conn = self.conn_manager.get_connection(label)
        if not conn:
            return
            
        dlg = NetworkConnectionDialog(self, conn)
        if dlg.exec():
            self.refresh()
            if dlg.result_url:
                self.connection_activated.emit(dlg.result_url)

    def delete_connection(self, label: str):
        reply = QMessageBox.question(
            self, tr("Confirm Delete"), 
            tr("Are you sure you want to delete connection '%s'?") % label
        )
        if reply == QMessageBox.StandardButton.Yes:
            self.conn_manager.delete_connection(label)
            self.refresh()

    def disconnect_connection(self, uri: str):
        VFSSessionCache.disconnect(uri)
        self.disconnect_requested.emit(uri)
