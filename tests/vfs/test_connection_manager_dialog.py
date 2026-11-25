import pytest
from unittest.mock import patch, MagicMock
from PySide6.QtWidgets import QApplication, QMessageBox, QFormLayout
from atbcmder.ui.connection_manager_dialog import ConnectionManagerDialog
from atbcmder.vfs.connection_manager import ConnectionConfig

@pytest.fixture(scope="session")
def qapp():
    app = QApplication.instance()
    if app is None:
        app = QApplication([])
    return app

@pytest.fixture
def mock_vfs_config():
    with patch("atbcmder.vfs.connection_manager.VFSConfig") as mock_cfg_cls:
        mock_cfg = MagicMock()
        mock_cfg_cls.return_value = mock_cfg
        mock_cfg.get_connections.return_value = []
        yield mock_cfg

def test_on_connect_auto_saves_new_connection(qapp, mock_vfs_config):
    dlg = ConnectionManagerDialog()
    dlg._on_new()
    dlg._edit.label_edit.setText("ProdServer")
    dlg._edit.scheme_combo.setCurrentText("sftp")
    dlg._edit.host_edit.setText("prod.example.com")
    dlg._edit.port_edit.setText("2222")
    dlg._edit.user_edit.setText("deployer")
    dlg._edit.path_edit.setText("/var/www")

    with patch.object(dlg, "accept") as mock_accept:
        dlg._on_connect()
        assert mock_accept.called

    saved = dlg._cm.get_connection("ProdServer")
    assert saved is not None
    assert saved.host == "prod.example.com"
    assert saved.port == 2222
    assert saved.user == "deployer"
    assert saved.remote_path == "/var/www"
    assert dlg.connect_uri == saved.uri

def test_on_connect_auto_saves_updated_connection(qapp, mock_vfs_config):
    initial = ConnectionConfig(
        label="StagingServer",
        scheme="ftp",
        host="staging.example.com",
        port=21,
        user="test",
        remote_path="/"
    )
    dlg = ConnectionManagerDialog()
    dlg._cm.add_connection(initial)
    dlg._populate_list(select_label="StagingServer")

    dlg._edit.host_edit.setText("staging-v2.example.com")
    dlg._edit.path_edit.setText("/releases")

    with patch.object(dlg, "accept") as mock_accept:
        dlg._on_connect()
        assert mock_accept.called

    updated = dlg._cm.get_connection("StagingServer")
    assert updated is not None
    assert updated.host == "staging-v2.example.com"
    assert updated.remote_path == "/releases"

def test_on_connect_aborts_on_validation_failure(qapp, mock_vfs_config, monkeypatch):
    warn_boxes = []
    monkeypatch.setattr(QMessageBox, "warning", lambda parent, title, text: warn_boxes.append((title, text)))

    dlg = ConnectionManagerDialog()
    dlg._on_new()
    dlg._edit.scheme_combo.setCurrentText("sftp")
    dlg._edit.host_edit.setText("")  # Missing required host

    with patch.object(dlg, "accept") as mock_accept:
        dlg._on_connect()
        assert not mock_accept.called

    assert len(warn_boxes) == 1
    assert "Host is required" in warn_boxes[0][1]

def test_on_connect_aborts_on_duplicate_label(qapp, mock_vfs_config, monkeypatch):
    warn_boxes = []
    monkeypatch.setattr(QMessageBox, "warning", lambda parent, title, text: warn_boxes.append((title, text)))

    existing = ConnectionConfig(
        label="ExistingConn",
        scheme="sftp",
        host="host1.com",
        user="user1"
    )
    dlg = ConnectionManagerDialog()
    dlg._cm.add_connection(existing)

    dlg._on_new()
    dlg._edit.label_edit.setText("ExistingConn")
    dlg._edit.host_edit.setText("host2.com")

    with patch.object(dlg, "accept") as mock_accept:
        dlg._on_connect()
        assert not mock_accept.called

    assert len(warn_boxes) == 1
    assert "already exists" in warn_boxes[0][1]


def test_oauth_button_row_ordered_as_last_control(qapp, mock_vfs_config):
    dlg = ConnectionManagerDialog()
    dlg._on_new()
    dlg._edit.scheme_combo.setCurrentText("gdrive")
    form = dlg._edit.findChild(QFormLayout)
    assert form is not None

    user_row = form.getWidgetPosition(dlg._edit.user_edit)[0]
    path_row = form.getWidgetPosition(dlg._edit.path_edit)[0]
    cid_row = form.getWidgetPosition(dlg._edit.client_id_edit)[0]
    csec_row = form.getWidgetPosition(dlg._edit.client_secret_edit)[0]
    help_row = form.getWidgetPosition(dlg._edit.oauth_help_label)[0]
    oauth_row = form.getWidgetPosition(dlg._edit.oauth_box)[0]

    assert user_row < path_row
    assert path_row < cid_row
    assert cid_row < csec_row
    assert csec_row < help_row
    assert help_row < oauth_row
    assert oauth_row == form.rowCount() - 1


def test_unremembered_password_preserved_on_save(qapp, mock_vfs_config):
    dlg = ConnectionManagerDialog()
    dlg._on_new()
    dlg._edit.label_edit.setText("SessionHost")
    dlg._edit.scheme_combo.setCurrentText("sftp")
    dlg._edit.host_edit.setText("session.example.com")
    dlg._edit.user_edit.setText("user1")
    dlg._edit.pass_edit.setText("temporary_pass_123")
    dlg._edit.remember_cb.setChecked(False)

    # Click save
    dlg._save_current_config(show_message=False)

    # Form must STILL have the temporary password, not be wiped out!
    assert dlg._edit.pass_edit.text() == "temporary_pass_123"


def test_on_connect_with_unremembered_password_registers_in_session_cache(qapp, mock_vfs_config):
    from atbcmder.vfs.session_cache import VFSSessionCache
    VFSSessionCache._temp_passwords.clear()

    dlg = ConnectionManagerDialog()
    dlg._on_new()
    dlg._edit.label_edit.setText("SessionHost2")
    dlg._edit.scheme_combo.setCurrentText("sftp")
    dlg._edit.host_edit.setText("session2.example.com")
    dlg._edit.user_edit.setText("user2")
    dlg._edit.pass_edit.setText("temp_pass_456")
    dlg._edit.remember_cb.setChecked(False)

    dlg._save_current_config(show_message=False)
    with patch.object(dlg, "accept"):
        dlg._on_connect()

    assert VFSSessionCache.get_temp_password("sftp://user2@session2.example.com:22") == "temp_pass_456"


def test_on_connect_after_save_preserves_password_in_session_cache(qapp, mock_vfs_config):
    from atbcmder.vfs.session_cache import VFSSessionCache
    VFSSessionCache._temp_passwords.clear()

    dlg = ConnectionManagerDialog()
    dlg._on_new()
    dlg._edit.label_edit.setText("SaveAndConnectHost")
    dlg._edit.scheme_combo.setCurrentText("sftp")
    dlg._edit.host_edit.setText("saveconnect.example.com")
    dlg._edit.user_edit.setText("user3")
    dlg._edit.pass_edit.setText("my_temp_password_999")
    dlg._edit.remember_cb.setChecked(False)

    # 1. User clicks Save
    dlg._on_save()
    assert dlg._edit.pass_edit.text() == "my_temp_password_999"

    # 2. Then user clicks Connect
    with patch.object(dlg, "accept"):
        dlg._on_connect()

    assert VFSSessionCache.get_temp_password("sftp://user3@saveconnect.example.com:22") == "my_temp_password_999"


