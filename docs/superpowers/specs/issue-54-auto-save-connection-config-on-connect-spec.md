# Specification: Issue #54 — Auto-Save Connection Config on Connect in ConnectionManagerDialog

## 1. Problem Statement
In `ConnectionManagerDialog` (`src/atbcmder/ui/connection_manager_dialog.py`), when a user adds or edits a connection and clicks "Connect" (`_btn_connect`), the dialog only extracts the URI and calls `self.accept()`, but never persists the configuration to `ConnectionManager` (`self._cm`). 

Although `_btn_connect` has the tooltip "Save and connect to this server", the actual configuration is not saved. If the network connection fails or the user re-opens the Connection Manager later, all entered settings (host, port, credentials, path) are lost.

## 2. Requirements & Goals
1. When the user clicks the "Connect" button in `ConnectionManagerDialog`:
   - Validate form inputs (`_validate_config(cfg)`).
   - Automatically persist the connection configuration to `ConnectionManager` (`_cm.add_connection` for new, `_cm.update_connection` for existing).
   - If validation fails or a label conflict occurs, show the warning message and do not proceed with connection or dialog accept.
   - Do NOT display an intrusive "Saved" notification when connecting; save silently (`show_message=False`), whereas clicking the explicit "Save" button continues to show the confirmation popup (`show_message=True`).
   - Register session credentials (temporary passwords, keys, cloud credentials) as before.
   - Set `connect_uri = cfg.uri` and call `self.accept()`.
2. Ensure full regression coverage by writing unit tests in `tests/test_connection_manager_dialog.py`.

## 3. Architecture & Design
### 3.1 Refactoring `_on_save` and `_on_connect` in `ConnectionManagerDialog`
Extract common persistence logic into `_save_current_config(self, show_message: bool = False) -> bool`:
```python
def _save_current_config(self, show_message: bool = False) -> bool:
    cfg = self._edit.build()
    if not self._validate_config(cfg):
        return False
    if self._is_new:
        if self._cm.get_connection(cfg.label) is not None:
            QMessageBox.warning(
                self, tr("Validation"),
                tr("A connection named '%s' already exists.\nUse a different label.") % cfg.label
            )
            return False
        self._cm.add_connection(cfg)
        self._is_new = False
        self._current_label = cfg.label
    else:
        old_label = self._current_label
        if old_label and old_label != cfg.label:
            existing = self._cm.get_connection(cfg.label)
            if existing is not None:
                QMessageBox.warning(
                    self, tr("Validation"),
                    tr("A connection named '%s' already exists.\nUse a different label.") % cfg.label
                )
                return False
        self._cm.update_connection(old_label or cfg.label, cfg)
        self._current_label = cfg.label

    self._populate_list(select_label=self._current_label)
    if show_message:
        QMessageBox.information(self, tr("Saved"), tr("Connection '%s' saved.") % cfg.label)
    return True
```

`_on_save` simply delegates:
```python
def _on_save(self) -> None:
    self._save_current_config(show_message=True)
```

`_on_connect` saves first and aborts if saving failed:
```python
def _on_connect(self) -> None:
    cfg = self._edit.build()
    if not self._validate_config(cfg):
        return
    if not self._save_current_config(show_message=False):
        return

    from ..vfs.session_cache import VFSSessionCache
    if not cfg.save_password and cfg.password:
        VFSSessionCache.register_temp_password(cfg.uri, cfg.password)
    if cfg.private_key:
        VFSSessionCache.register_temp_private_key(cfg.uri, cfg.private_key)
    if cfg.custom_client_id:
        VFSSessionCache.register_temp_client_credentials(cfg.uri, cfg.custom_client_id, cfg.custom_client_secret)
    self.connect_uri = cfg.uri
    self.accept()
```

## 4. Test Strategy
Create `tests/test_connection_manager_dialog.py`:
- `test_on_connect_auto_saves_new_connection`:
  Create `ConnectionManagerDialog`, click `➕ New`, enter host and user, trigger `_on_connect()`, verify dialog accepts and `_cm.get_connection(label)` returns the saved configuration.
- `test_on_connect_auto_saves_updated_connection`:
  Load existing connection, edit remote path or port, trigger `_on_connect()`, verify `_cm.get_connection(label)` has updated values.
- `test_on_connect_aborts_on_validation_failure`:
  Create new connection with empty host, trigger `_on_connect()`, verify dialog does not accept and nothing is saved.
- `test_on_connect_aborts_on_duplicate_label`:
  Create connection with label identical to existing connection, trigger `_on_connect()`, verify warning shown, dialog does not accept, and duplicate is rejected.
