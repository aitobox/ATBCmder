"""
Connection Manager Dialog — full CRUD UI for saved network connections.

Shows a list of saved connections on the left and an edit form on the right.
Supports Add, Edit, Delete, Duplicate, Test, and Connect.
"""

from __future__ import annotations

import logging
import threading
import time
from typing import Optional

from PySide6.QtCore import QRectF, QSize, Qt, QThread, Signal
from PySide6.QtGui import QBrush, QColor, QFont, QFontMetrics, QPainter
from PySide6.QtWidgets import (
    QDialog, QDialogButtonBox, QFrame, QHBoxLayout, QVBoxLayout, QLabel, QPushButton, QListWidget, QListWidgetItem, QMessageBox,
    QSplitter, QStyle, QStyledItemDelegate, QStyleOptionViewItem, QWidget, QAbstractItemView,
)
from shiboken6 import isValid

from ..core.i18n import safe_tr, tr
from ..core.theme_manager import ThemeManager
from ..core.theme_metrics import font_px
from ..utils.qt_utils import delete_thread_when_finished, retire_cancelled_thread, safe_disconnect
from ..vfs.connection_manager import ConnectionConfig, ConnectionManager, CredentialStoreError
from ..vfs.base_network import parse_vfs_url
from ..vfs.registry import create_driver
from ..vfs.vfs_manager import _credentials_match
from ..vfs.cloud_auth import CloudAuthManager

logger = logging.getLogger(__name__)
from .network_connection_dialog import (
    NetworkConnectionForm,
    _SCHEME_DEFAULTS,  # noqa: F401 - re-exported for tests
)
from atbcmder.core.theme_metrics import insets, space
from .dialog_chrome import make_hairline_divider
from .icons import get_protocol_icon
from .main_window_support import _safe_delete_later
from .in_window_feedback import notify_in_window
from .theme_binding import bind_style, bind_theme

_SCHEME_ROLE = Qt.ItemDataRole.UserRole + 1
_SUBTITLE_ROLE = Qt.ItemDataRole.UserRole + 2


class _ConnectionItemDelegate(QStyledItemDelegate):
    """Owner-drawn Finder/Transmit-style sidebar row for saved connections."""

    ROW_HEIGHT = 44
    INSET_X = 8
    CORNER_RADIUS = 6.0

    def sizeHint(self, option: QStyleOptionViewItem, index) -> QSize:
        if ThemeManager.instance().get_theme() != "stylish":
            return super().sizeHint(option, index)
        return QSize(option.rect.width(), self.ROW_HEIGHT)

    def paint(self, painter: QPainter, option: QStyleOptionViewItem, index) -> None:
        tm = ThemeManager.instance()
        if tm.get_theme() != "stylish":
            super().paint(painter, option, index)
            return

        tokens = tm.tokens()
        label = str(index.data(Qt.ItemDataRole.UserRole) or index.data(Qt.ItemDataRole.DisplayRole) or "")
        scheme = str(index.data(_SCHEME_ROLE) or "")
        subtitle = str(index.data(_SUBTITLE_ROLE) or "")
        selected = bool(option.state & QStyle.StateFlag.State_Selected)
        hovered = bool(option.state & QStyle.StateFlag.State_MouseOver)

        painter.save()
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        try:
            row_rect = QRectF(option.rect).adjusted(self.INSET_X, 2.0, -self.INSET_X, -2.0)
            if selected:
                painter.setBrush(QBrush(QColor(tokens.file_current)))
                painter.setPen(Qt.PenStyle.NoPen)
                painter.drawRoundedRect(row_rect, self.CORNER_RADIUS, self.CORNER_RADIUS)
            elif hovered:
                painter.setBrush(QBrush(QColor(tokens.chrome_hover)))
                painter.setPen(Qt.PenStyle.NoPen)
                painter.drawRoundedRect(row_rect, self.CORNER_RADIUS, self.CORNER_RADIUS)

            icon_color = tokens.accent if selected else tokens.secondary
            icon = get_protocol_icon(scheme, 18, icon_color)
            icon_rect = QRectF(row_rect.left() + 8.0, row_rect.center().y() - 9.0, 18.0, 18.0)
            icon.paint(painter, icon_rect.toRect())

            text_left = icon_rect.right() + 9.0
            text_w = max(0.0, row_rect.right() - 8.0 - text_left)

            title_font = QFont(option.font)
            title_font.setPixelSize(font_px("body"))
            title_font.setWeight(QFont.Weight.DemiBold if selected else QFont.Weight.Medium)
            painter.setFont(title_font)
            fm_title = QFontMetrics(title_font)
            painter.setPen(QColor(tokens.file_current_text if selected else tokens.text))
            title_rect = QRectF(text_left, row_rect.top() + 4.0, text_w, 18.0)
            painter.drawText(
                title_rect,
                int(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter | Qt.TextFlag.TextSingleLine),
                fm_title.elidedText(label, Qt.TextElideMode.ElideRight, int(text_w)),
            )

            sub_font = QFont(option.font)
            sub_font.setPixelSize(font_px("caption"))
            painter.setFont(sub_font)
            fm_sub = QFontMetrics(sub_font)
            painter.setPen(QColor(tokens.secondary))
            sub_rect = QRectF(text_left, row_rect.top() + 21.0, text_w, 15.0)
            painter.drawText(
                sub_rect,
                int(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter | Qt.TextFlag.TextSingleLine),
                fm_sub.elidedText(subtitle, Qt.TextElideMode.ElideMiddle, int(text_w)),
            )
        finally:
            painter.restore()


# ---------------------------------------------------------------------------
# Background test worker (reused pattern from NetworkConnectionDialog)
# ---------------------------------------------------------------------------

class _TestWorker(QThread):
    done = Signal(bool, str)
    _host_key_confirm = Signal(str, str, str)  # hostname, fingerprint, key_type

    def __init__(
        self,
        uri: str,
        password: str,
        private_key: str = "",
        custom_client_id: str = "",
        custom_client_secret: str = "",
        verify_ssl: bool = True,
        passive_mode: bool = True,
        encoding: str = "utf-8",
        timeout: int = 15,
        parent_widget=None,
    ) -> None:
        super().__init__()
        self._uri = uri
        self._password = password
        self._private_key = private_key
        self._custom_client_id = custom_client_id
        self._custom_client_secret = custom_client_secret
        self._verify_ssl = verify_ssl
        self._passive_mode = passive_mode
        self._encoding = encoding
        self._timeout = timeout
        self._parent_widget = parent_widget
        self._host_key_decision: bool = False
        self._cancelled: bool = False
        self._active_host_key_box: Optional[QMessageBox] = None

        self._host_key_event = threading.Event()
        self._host_key_confirm.connect(self._on_host_key_confirm_main, Qt.ConnectionType.QueuedConnection)

    def cancel(self) -> None:
        """Request cooperative shutdown and unblock any pending host-key wait."""
        self._cancelled = True
        self._host_key_decision = False
        self._host_key_event.set()
        box = self._active_host_key_box
        if box is not None and isValid(box):
            box.reject()
        self.requestInterruption()

    def _on_host_key_confirm_main(self, hostname: str, fingerprint: str, key_type: str) -> None:
        """Runs on main thread. Shows dialog, stores answer, signals worker."""
        if (
            self._cancelled
            or self.isInterruptionRequested()
            or (self._parent_widget is not None and not isValid(self._parent_widget))
        ):
            self._host_key_decision = False
            self._host_key_event.set()
            return
        msg = tr(
            "The authenticity of host '{host}' cannot be established.\n\n"
            "Key type: {key_type}\n"
            "Fingerprint: {fp}\n\n"
            "Do you want to connect and trust this host?\n"
            "The key will be saved to ~/.ssh/known_hosts."
        ).format(host=hostname, key_type=key_type, fp=fingerprint)
        box = QMessageBox(
            QMessageBox.Icon.Question,
            tr("Unknown SSH Host Key"),
            msg,
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            self._parent_widget,
        )
        box.setDefaultButton(QMessageBox.StandardButton.No)
        self._active_host_key_box = box
        try:
            ret = box.exec()
        finally:
            self._active_host_key_box = None
            _safe_delete_later(box)
        if self._cancelled or self.isInterruptionRequested():
            self._host_key_decision = False
        else:
            self._host_key_decision = (ret == QMessageBox.StandardButton.Yes)
        self._host_key_event.set()

    def _host_key_callback(self, hostname: str, fingerprint: str, key_type: str) -> bool:
        """Called from worker thread. Delegates decision to main thread via signal."""
        if self._cancelled or self.isInterruptionRequested():
            return False
        self._host_key_event.clear()
        if self._cancelled or self.isInterruptionRequested():
            self._host_key_event.set()
            return False
        self._host_key_confirm.emit(hostname, fingerprint, key_type)
        deadline = time.monotonic() + 300.0
        while time.monotonic() < deadline:
            if self._host_key_event.wait(timeout=0.1):
                break
            if self._cancelled or self.isInterruptionRequested():
                return False
        return self._host_key_decision and not (self._cancelled or self.isInterruptionRequested())

    def run(self) -> None:
        if self._cancelled or self.isInterruptionRequested():
            return
        url_obj = parse_vfs_url(self._uri)
        if not url_obj:
            self.done.emit(False, tr("Invalid URI"))
            return
        if self._password:
            url_obj.password = self._password
        kwargs = {}
        if url_obj.scheme in ("ftps", "webdavs"):
            kwargs["verify_ssl"] = self._verify_ssl
        if url_obj.scheme in ("ftp", "ftps"):
            kwargs["passive"] = self._passive_mode
            kwargs["encoding"] = self._encoding
        if url_obj.scheme not in ("gdrive", "dropbox"):
            kwargs["timeout"] = self._timeout

        if url_obj.scheme == "sftp":
            kwargs["host_key_callback"] = self._host_key_callback
            if self._private_key:
                kwargs["private_key"] = self._private_key
        elif url_obj.scheme in ("gdrive", "dropbox"):
            if self._custom_client_id:
                kwargs["custom_client_id"] = self._custom_client_id
            if self._custom_client_secret:
                kwargs["custom_client_secret"] = self._custom_client_secret
        driver = None
        try:
            driver = create_driver(url_obj, **kwargs)
            if not driver:
                if not (self._cancelled or self.isInterruptionRequested()):
                    self.done.emit(False, safe_tr("No driver for scheme: %s", url_obj.scheme))
                return
            ok = driver.connect()
            if self._cancelled or self.isInterruptionRequested():
                return
            if ok:
                self.done.emit(True, tr("Connection successful ✓"))
            else:
                err_msg = getattr(driver, "last_error", "") or tr("Connection failed")
                self.done.emit(False, err_msg)
        except Exception as exc:
            if not (self._cancelled or self.isInterruptionRequested()):
                self.done.emit(False, str(exc))
        finally:
            if driver and getattr(driver, "is_connected", False):
                try:
                    driver.close()
                except Exception as exc:  # best-effort teardown; the process/stream may already be gone
                    logger.debug("Failed to close test driver: %s", exc)


# ---------------------------------------------------------------------------
# Edit panel (right side)
# ---------------------------------------------------------------------------

class _EditPanel(NetworkConnectionForm):
    """Form for editing a single connection config."""

    def __init__(self, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent=parent, show_title=True)
        self._working_passwords: dict[str, str] = {}
        self._cm: Optional[ConnectionManager] = None
        self.setEnabled(False)  # disabled until a connection is selected or "New" is clicked

    def load(self, conn: ConnectionConfig) -> None:
        prev_suppress = getattr(self, "_suppress_changed", False)
        self._suppress_changed = True
        try:
            super().load(conn)
            # Fetch password lazily from keyring (avoids prompt until actually edited/viewed)
            cm = getattr(self, "_cm", None)
            actual_password = cm.get_password(conn.label) if cm is not None else conn.password
            if not actual_password and conn.label in self._working_passwords:
                actual_password = self._working_passwords[conn.label]
            self.pass_edit.setText(actual_password)
            # Fetch cloud credentials lazily from keyring
            cid, sec = cm.get_client_credentials(conn.label) if cm is not None else ("", "")
            if not cid:
                cid = getattr(conn, "custom_client_id", "") or ""
            if not sec:
                sec = getattr(conn, "custom_client_secret", "") or ""
            self.client_id_edit.setText(cid)
            self.client_secret_edit.setText(sec)
            self._on_scheme_changed(conn.scheme, emit_changed=False)
        finally:
            self._suppress_changed = prev_suppress
        self.setEnabled(True)

    def clear(self) -> None:
        super().clear()
        self.setEnabled(True)


# ---------------------------------------------------------------------------
# Main dialog
# ---------------------------------------------------------------------------

class ConnectionManagerDialog(QDialog):
    """
    Full CRUD manager for saved network connections.

    Usage::

        dlg = ConnectionManagerDialog(parent)
        if dlg.exec() and dlg.connect_uri:
            panel.navigate_to(dlg.connect_uri)
    """

    def __init__(self, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.setWindowTitle(tr("Manage Network Connections"))
        self.resize(820, 520)
        self.connect_uri: str = ""   # set when user clicks "Connect"

        self._cm = ConnectionManager()
        self._current_label: Optional[str] = None   # label of the connection being edited
        self._is_new = False
        self._test_worker: Optional[_TestWorker] = None

        self._build_ui()
        self._populate_list()

    # ------------------------------------------------------------------
    # UI construction
    # ------------------------------------------------------------------

    def _build_ui(self) -> None:
        root = QHBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)
        splitter = QSplitter(Qt.Orientation.Horizontal)
        splitter.setHandleWidth(1)
        root.addWidget(splitter)

        # ---- Left panel: Finder/Transmit-style sidebar + action bar ----
        left = QWidget()
        left.setObjectName("ConnectionSidebarPane")
        left_layout = QVBoxLayout(left)
        left_layout.setContentsMargins(*insets("none", "lg", "none", "window"))
        left_layout.setSpacing(space("sm"))

        self._lbl_saved = QLabel(tr("Saved Connections"))
        font = QFont()
        font.setBold(True)
        self._lbl_saved.setFont(font)
        self._lbl_saved.setContentsMargins(*insets("lg", "none", "md", "xxs"))
        bind_style(self._lbl_saved, "color: {secondary};")
        left_layout.addWidget(self._lbl_saved)

        self._list = QListWidget()
        self._list.setObjectName("ConnectionSidebarList")
        self._list.setFrameShape(QFrame.Shape.NoFrame)
        self._list.setAlternatingRowColors(False)
        self._list.setMouseTracking(True)
        self._list.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self._list.setItemDelegate(_ConnectionItemDelegate(self._list))
        self._list.currentItemChanged.connect(self._on_list_selection_changed)
        left_layout.addWidget(self._list, 1)

        left_layout.addWidget(make_hairline_divider(left))

        # Action buttons under the list (plain text — no icons or emoji, per test_p1_125)
        btn_bar = QHBoxLayout()
        btn_bar.setContentsMargins(*insets("lg", "xxs", "lg", "none"))
        btn_bar.setSpacing(space("xs"))
        self._btn_new = QPushButton(tr("➕ New").lstrip("➕ ").strip())
        self._btn_new.setAutoDefault(False)
        self._btn_new.setToolTip(tr("Add a new connection"))
        self._btn_new.clicked.connect(self._on_new)
        btn_bar.addWidget(self._btn_new)

        self._btn_dup = QPushButton(tr("⧉ Duplicate").lstrip("⧉ ").strip())
        self._btn_dup.setAutoDefault(False)
        self._btn_dup.setToolTip(tr("Duplicate selected connection"))
        self._btn_dup.setEnabled(False)
        self._btn_dup.clicked.connect(self._on_duplicate)
        btn_bar.addWidget(self._btn_dup)

        self._btn_delete = QPushButton(tr("🗑 Delete").lstrip("🗑 ").strip())
        self._btn_delete.setAutoDefault(False)
        self._btn_delete.setProperty("role", "destructive")
        self._btn_delete.setToolTip(tr("Delete selected connection"))
        self._btn_delete.setEnabled(False)
        self._btn_delete.clicked.connect(self._on_delete)
        btn_bar.addWidget(self._btn_delete)

        left_layout.addLayout(btn_bar)
        splitter.addWidget(left)

        # ---- Right panel: edit form ----
        right = QWidget()
        right_layout = QVBoxLayout(right)
        right_layout.setContentsMargins(*insets("window"))
        right_layout.setSpacing(space("md"))

        self._edit = _EditPanel()
        self._edit._cm = self._cm
        right_layout.addWidget(self._edit, 1)

        self.status_label = QLabel("")
        self.status_label.setObjectName("ConnectionStatusLabel")
        self.status_label.setWordWrap(True)
        self.status_label.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        bind_style(self.status_label, "color: {secondary};")
        right_layout.addWidget(self.status_label)

        right_layout.addWidget(make_hairline_divider(right))

        # Action buttons at bottom of form; platform order via roles
        # (macOS: [Test][Save] ... [Close][Connect]).
        action_bar = QDialogButtonBox()
        self._btn_test = QPushButton(tr("Test Connection"))
        self._btn_test.setAutoDefault(False)
        self._btn_test.setEnabled(False)
        self._btn_test.clicked.connect(self._on_test)
        action_bar.addButton(self._btn_test, QDialogButtonBox.ButtonRole.ActionRole)

        self._btn_save = QPushButton(tr("Save"))
        self._btn_save.setAutoDefault(False)
        self._btn_save.setToolTip(tr("Save changes to this connection"))
        self._btn_save.setEnabled(False)
        self._btn_save.clicked.connect(self._on_save)
        action_bar.addButton(self._btn_save, QDialogButtonBox.ButtonRole.ActionRole)

        self._btn_connect = QPushButton(tr("Connect"))
        self._btn_connect.setToolTip(tr("Save and connect to this server"))
        self._btn_connect.setEnabled(False)
        self._btn_connect.setDefault(True)
        self._btn_connect.clicked.connect(self._on_connect)
        action_bar.addButton(self._btn_connect, QDialogButtonBox.ButtonRole.AcceptRole)

        self._btn_cancel = QPushButton(tr("Close"))
        self._btn_cancel.setAutoDefault(False)
        self._btn_cancel.clicked.connect(self.reject)
        action_bar.addButton(self._btn_cancel, QDialogButtonBox.ButtonRole.RejectRole)
        self._action_bar = action_bar

        right_layout.addWidget(action_bar)
        splitter.addWidget(right)

        splitter.setSizes([260, 560])

        # Track edits to enable Save button
        self._edit.changed.connect(self._on_form_changed)
        bind_theme(self, self._refresh_list_theme)

    def _refresh_list_theme(self) -> None:
        self._list.doItemsLayout()
        self._list.viewport().update()

    # ------------------------------------------------------------------
    # List population
    # ------------------------------------------------------------------

    def _populate_list(self, select_label: Optional[str] = None) -> None:
        self._list.blockSignals(True)
        self._list.clear()
        conns = self._cm.list_connections()
        for conn in conns:
            scheme = (conn.scheme or "").lower()
            host = getattr(conn, "host", "") or getattr(conn, "user", "") or ""
            subtitle = f"{scheme.upper()} · {host}" if host else scheme.upper()
            item = QListWidgetItem(conn.label)
            item.setData(Qt.ItemDataRole.UserRole, conn.label)
            item.setData(_SCHEME_ROLE, scheme)
            item.setData(_SUBTITLE_ROLE, subtitle)
            item.setToolTip(conn.uri)
            self._list.addItem(item)
        self._list.blockSignals(False)

        if select_label:
            for i in range(self._list.count()):
                if self._list.item(i).data(Qt.ItemDataRole.UserRole) == select_label:
                    self._list.setCurrentRow(i)
                    break
        elif self._list.count() > 0:
            self._list.setCurrentRow(0)
        else:
            self._edit.setEnabled(False)
            self._set_buttons_enabled(False)

    def _set_buttons_enabled(self, has_selection: bool) -> None:
        self._btn_dup.setEnabled(has_selection)
        self._btn_delete.setEnabled(has_selection)
        self._btn_test.setEnabled(has_selection or self._is_new)
        self._btn_save.setEnabled(has_selection or self._is_new)
        self._btn_connect.setEnabled(has_selection or self._is_new)

    # ------------------------------------------------------------------
    # Retranslate UI
    # ------------------------------------------------------------------

    def retranslate_ui(self) -> None:
        """Update dialog titles and button text when the application language changes."""
        self.setWindowTitle(tr("Manage Network Connections"))
        if hasattr(self, "_lbl_saved"):
            self._lbl_saved.setText(tr("Saved Connections"))
        self._btn_new.setText(tr("➕ New").lstrip("➕ ").strip())
        self._btn_new.setToolTip(tr("Add a new connection"))
        self._btn_dup.setText(tr("⧉ Duplicate").lstrip("⧉ ").strip())
        self._btn_dup.setToolTip(tr("Duplicate selected connection"))
        self._btn_delete.setText(tr("🗑 Delete").lstrip("🗑 ").strip())
        self._btn_delete.setToolTip(tr("Delete selected connection"))
        self._btn_test.setText(tr("Test Connection"))
        self._btn_save.setText(tr("Save"))
        self._btn_save.setToolTip(tr("Save changes to this connection"))
        self._btn_connect.setText(tr("Connect"))
        self._btn_connect.setToolTip(tr("Save and connect to this server"))
        self._btn_cancel.setText(tr("Close"))
        if hasattr(self, "_edit"):
            self._edit.retranslate_ui()

    # ------------------------------------------------------------------
    # Slots: list
    # ------------------------------------------------------------------

    def _on_list_selection_changed(
        self,
        current: Optional[QListWidgetItem],
        previous: Optional[QListWidgetItem],
    ) -> None:
        self.status_label.clear()
        if current is None:
            self._current_label = None
            self._is_new = False
            self._edit.setEnabled(False)
            self._set_buttons_enabled(False)
            return

        label = current.data(Qt.ItemDataRole.UserRole)
        conn = self._cm.get_connection(label)
        if conn:
            self._current_label = label
            self._is_new = False
            self._edit.load(conn)
            self._set_buttons_enabled(True)

    def _on_form_changed(self) -> None:
        self.status_label.clear()
        self._btn_save.setEnabled(True)
        self._btn_connect.setEnabled(True)
        self._btn_test.setEnabled(True)

    # ------------------------------------------------------------------
    # Slots: CRUD
    # ------------------------------------------------------------------

    def _on_new(self) -> None:
        self.status_label.clear()
        self._current_label = None
        self._is_new = True
        self._edit.clear()
        self._list.clearSelection()
        self._set_buttons_enabled(True)

    def _on_duplicate(self) -> None:
        if self._current_label is None:
            return
        conn = self._cm.get_connection(self._current_label)
        if conn is None:
            return
        # Build a unique label
        base = f"{conn.label} (copy)"
        label = base
        counter = 2
        while self._cm.get_connection(label) is not None:
            label = f"{base} {counter}"
            counter += 1
        import dataclasses
        dup = dataclasses.replace(conn, label=label)
        try:
            self._cm.add_connection(dup)
        except CredentialStoreError as e:
            self._warn_credential_error(e)
        self._populate_list(select_label=label)

    def _on_delete(self) -> None:
        if self._current_label is None:
            return
        reply = QMessageBox.question(
            self,
            tr("Delete Connection"),
            safe_tr("Delete connection '%s'?", self._current_label),
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
        )
        if reply != QMessageBox.StandardButton.Yes:
            return
        if self._current_label in self._edit._working_passwords:
            del self._edit._working_passwords[self._current_label]
        try:
            self._cm.delete_connection(self._current_label)
        except CredentialStoreError as e:
            self._warn_credential_error(e)
        self._current_label = None
        self._is_new = False
        self._populate_list()

    def _warn_credential_error(self, error: CredentialStoreError) -> None:
        QMessageBox.warning(self, tr("Keychain Error"), str(error))

    def _validate_config(self, cfg: ConnectionConfig) -> bool:
        if cfg.scheme in ("gdrive", "dropbox"):
            if not cfg.user:
                QMessageBox.warning(self, tr("Account Required"), tr("Please log in with browser to authorize your account before connecting."))
                return False
            auth = CloudAuthManager()
            if not auth.load_tokens(cfg.scheme, cfg.user):
                QMessageBox.warning(self, tr("Not Authorized"), safe_tr("No authorization token found for %s. Please click 'Log in with Browser...'.", cfg.user))
                return False
            return True

        if not cfg.host:
            QMessageBox.warning(self, tr("Validation"), tr("Host is required."))
            return False
        if cfg.scheme == "smb":
            path_parts = [p for p in cfg.remote_path.split('/') if p]
            if not path_parts:
                QMessageBox.warning(
                    self,
                    tr("Share Name Required"),
                    tr("SMB connection requires a share name in Remote Path.\nExample: /NASPool or /share")
                )
                return False
        return True

    def _password_is_new(self, cfg: ConnectionConfig) -> bool:
        """True if the user typed the password of *cfg*, or saves a known one for another account.

        Otherwise the form only shows what was saved before, and a password typed for this
        account since then is newer.
        """
        if not cfg.password:
            return False
        saved = self._cm.get_connection(self._current_label or "")
        return self._edit.pass_edit.isModified() or saved is None or not _credentials_match(
            saved.scheme, saved.host, saved.user, saved.port, cfg.scheme, cfg.host, cfg.user, cfg.port,
        )

    def _save_current_config(self, show_message: bool = False) -> bool:
        cfg = self._edit.build()
        if not self._validate_config(cfg):
            return False
        if cfg.password:
            self._edit._working_passwords[cfg.label] = cfg.password
        password_is_new = self._password_is_new(cfg)
        cred_error: Optional[CredentialStoreError] = None
        if self._is_new:
            if self._cm.get_connection(cfg.label) is not None:
                QMessageBox.warning(
                    self, tr("Validation"),
                    safe_tr("A connection named '%s' already exists.\nUse a different label.", cfg.label)
                )
                return False
            try:
                self._cm.add_connection(cfg)
            except CredentialStoreError as e:
                cred_error = e
            self._is_new = False
            self._current_label = cfg.label
        else:
            # Label may have changed
            old_label = self._current_label
            if old_label and old_label != cfg.label:
                # Check new label doesn't clash with another existing connection
                existing = self._cm.get_connection(cfg.label)
                if existing is not None:
                    QMessageBox.warning(
                        self, tr("Validation"),
                        safe_tr("A connection named '%s' already exists.\nUse a different label.", cfg.label)
                    )
                    return False
                if old_label in self._edit._working_passwords:
                    self._edit._working_passwords[cfg.label] = self._edit._working_passwords.pop(old_label)
            try:
                self._cm.update_connection(old_label or cfg.label, cfg)
            except CredentialStoreError as e:
                cred_error = e
            self._current_label = cfg.label
        self._populate_list(select_label=self._current_label)
        if password_is_new and cred_error is None:
            from ..vfs.session_cache import VFSSessionCache
            VFSSessionCache.register_temp_password(cfg.uri, cfg.password, only_replace=True)
        if cred_error is not None:
            self._warn_credential_error(cred_error)
        elif show_message:
            notify_in_window(self, safe_tr("Connection '%s' saved.", cfg.label))
        return True

    def _on_save(self) -> None:
        self._save_current_config(show_message=True)

    # ------------------------------------------------------------------
    # Slots: test / connect
    # ------------------------------------------------------------------

    def _retire_test_worker(self) -> None:
        worker = getattr(self, "_test_worker", None)
        if worker is None:
            return
        self._test_worker = None
        if isValid(worker):
            safe_disconnect(worker.done, self._on_test_done)
            if hasattr(worker, "cancel"):
                worker.cancel()
            else:
                worker.requestInterruption()
            retire_cancelled_thread(worker, 250)

    def _retire_workers(self) -> None:
        self._retire_test_worker()
        edit = getattr(self, "_edit", None)
        if edit is None or not isValid(edit):
            return
        if callable(getattr(edit, "_retire_oauth_worker", None)):
            edit._retire_oauth_worker()
        elif getattr(edit, "oauth_worker", None) is not None:
            oauth = edit.oauth_worker
            edit.oauth_worker = None
            if isValid(oauth):
                if hasattr(oauth, "cancel"):
                    oauth.cancel()
                else:
                    oauth.requestInterruption()
                retire_cancelled_thread(oauth, 250)
        if callable(getattr(edit, "_retire_test_worker", None)):
            edit._retire_test_worker()

    def _on_test(self) -> None:
        cfg = self._edit.build()
        if not self._validate_config(cfg):
            return
        self.status_label.clear()
        self._retire_test_worker()
        self._btn_test.setEnabled(False)
        self._btn_test.setText(tr("Testing…"))
        worker = _TestWorker(
            cfg.uri,
            cfg.password,
            private_key=cfg.private_key,
            custom_client_id=cfg.custom_client_id,
            custom_client_secret=cfg.custom_client_secret,
            verify_ssl=cfg.verify_ssl,
            passive_mode=cfg.passive_mode,
            encoding=cfg.encoding,
            timeout=cfg.timeout,
            parent_widget=self,
        )
        self._test_worker = worker
        worker.done.connect(self._on_test_done)
        worker.finished.connect(lambda w=worker: delete_thread_when_finished(w))
        worker.start()

    def _on_test_done(self, success: bool, message: str) -> None:
        if not isValid(self):
            return
        sender = self.sender()
        if sender is not None and self._test_worker is not None and sender is not self._test_worker:
            return
        if sender is None or sender is self._test_worker:
            self._test_worker = None
        self._btn_test.setEnabled(True)
        self._btn_test.setText(tr("Test Connection"))
        if success:
            notify_in_window(self, message)
        else:
            QMessageBox.critical(self, tr("Test Result"), safe_tr("Failed: %s", message))

    def _on_connect(self) -> None:
        cfg = self._edit.build()
        if not self._validate_config(cfg):
            return
        if not self._save_current_config(show_message=False):
            return
        from ..vfs.session_cache import VFSSessionCache
        # Also if it was saved: a password typed earlier in this session would win over the keychain
        if cfg.password:
            VFSSessionCache.register_temp_password(cfg.uri, cfg.password)
        if cfg.private_key:
            VFSSessionCache.register_temp_private_key(cfg.uri, cfg.private_key)
        if cfg.custom_client_id:
            VFSSessionCache.register_temp_client_credentials(cfg.uri, cfg.custom_client_id, cfg.custom_client_secret)
        self.connect_uri = cfg.uri
        self.accept()

    def reject(self) -> None:
        self._retire_workers()
        super().reject()

    def done(self, result: int) -> None:
        self._retire_workers()
        super().done(result)

    def closeEvent(self, event) -> None:
        """Stop running OAuth and Test workers on dialog close to prevent leaks and dangling callbacks."""
        self._retire_workers()
        super().closeEvent(event)
