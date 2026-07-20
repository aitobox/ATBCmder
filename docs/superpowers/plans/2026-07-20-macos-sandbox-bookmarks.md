# macOS Sandbox Bookmarks Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Implement macOS Security-Scoped Bookmarks to persistently authorize access to restricted directories (like Home and Volumes) in the App Sandbox without repeating user prompts.

**Architecture:** A new module `platform/macos_sandbox.py` will manage PyObjC calls for bookmark creation/restoration. An onboarding dialog at startup will request core permissions. A hook in `FilePanel` will intercept `PermissionError` during navigation and prompt for on-demand access via `NSOpenPanel`. Bookmarks are saved in `bookmarks.plist`.

**Tech Stack:** Python 3, PySide6, PyObjC (Foundation, AppKit), macOS Sandbox.

## Global Constraints

- Must work gracefully if not running in a sandboxed environment (i.e. if `APP_SANDBOX_CONTAINER_ID` is missing, skip all checks).
- Must fail cleanly if PyObjC is not available, avoiding hard crashes on non-macOS systems.
- Entitlements file must be updated to support app-scoped bookmarks.

---

### Task 1: Sandbox Bookmark Manager Module

**Files:**
- Create: `src/atbcmder/platform/macos_sandbox.py`

**Interfaces:**
- Produces: `SandboxBookmarkManager` class with methods `restore_all()`, `request_access(path: str, window) -> bool`, and `is_sandboxed() -> bool`.

- [ ] **Step 1: Write the SandboxBookmarkManager module**

Create `src/atbcmder/platform/macos_sandbox.py`:

```python
"""
macOS Security-Scoped Bookmarks management.
Handles requesting access via NSOpenPanel and persisting bookmarks.
"""
from __future__ import annotations
import os
import sys
from pathlib import Path

def is_sandboxed() -> bool:
    """Return True if the app is currently running inside the macOS App Sandbox."""
    if sys.platform != "darwin":
        return False
    return "APP_SANDBOX_CONTAINER_ID" in os.environ

class SandboxBookmarkManager:
    """Manages Security-Scoped Bookmarks for persistent filesystem access."""
    
    def __init__(self) -> None:
        from ..core.config import config_directory
        self._bookmarks_file = config_directory() / "sandbox_bookmarks.plist"
        self._bookmarks: dict[str, bytes] = {}
        self._accessed_urls: list = []
        
    def restore_all(self) -> None:
        """Load and resolve all bookmarks, starting access to them."""
        if not is_sandboxed():
            return
            
        try:
            import plistlib
            from Foundation import NSURL, NSData, NSURLBookmarkResolutionWithoutUI
            
            if not self._bookmarks_file.exists():
                return
                
            with open(self._bookmarks_file, "rb") as f:
                self._bookmarks = plistlib.load(f)
                
            valid_bookmarks = {}
            for path, data_bytes in self._bookmarks.items():
                ns_data = NSData.dataWithBytes_length_(data_bytes, len(data_bytes))
                url, is_stale, error = NSURL.URLByResolvingBookmarkData_options_relativeToURL_bookmarkDataIsStale_error_(
                    ns_data, NSURLBookmarkResolutionWithoutUI, None, None, None
                )
                if url and not error:
                    if url.startAccessingSecurityScopedResource():
                        self._accessed_urls.append(url)
                        valid_bookmarks[path] = data_bytes
                        
            # Save back in case some became invalid
            if len(valid_bookmarks) != len(self._bookmarks):
                self._bookmarks = valid_bookmarks
                self._save()
                
        except Exception as e:
            print(f"Error restoring bookmarks: {e}")

    def request_access(self, path: str, parent_widget=None) -> bool:
        """Prompt user to grant access to a path using NSOpenPanel."""
        if not is_sandboxed():
            return True
            
        try:
            from AppKit import NSOpenPanel, NSModalResponseOK
            from Foundation import NSURL
            import plistlib
            
            panel = NSOpenPanel.openPanel()
            panel.setCanChooseFiles_(False)
            panel.setCanChooseDirectories_(True)
            panel.setAllowsMultipleSelection_(False)
            panel.setMessage_(f"Please grant ATBCmder access to this directory:\\n{path}")
            panel.setPrompt_("Grant Access")
            
            url = NSURL.fileURLWithPath_(path)
            panel.setDirectoryURL_(url)
            
            # Note: NSOpenPanel.runModal blocks the main thread.
            response = panel.runModal()
            if response == NSModalResponseOK:
                selected_url = panel.URLs().objectAtIndex_(0)
                # Create bookmark
                bookmark_data, error = selected_url.bookmarkDataWithOptions_includingResourceValuesForKeys_relativeToURL_error_(
                    2048, None, None, None  # 2048 = NSURLBookmarkCreationWithSecurityScope
                )
                if bookmark_data and not error:
                    # PyObjC NSData -> bytes
                    b_data = bookmark_data.bytes().tobytes()
                    resolved_path = selected_url.path()
                    self._bookmarks[resolved_path] = b_data
                    self._save()
                    if selected_url.startAccessingSecurityScopedResource():
                        self._accessed_urls.append(selected_url)
                    return True
            return False
            
        except Exception as e:
            print(f"Error requesting access: {e}")
            return False

    def _save(self) -> None:
        try:
            import plistlib
            with open(self._bookmarks_file, "wb") as f:
                plistlib.dump(self._bookmarks, f)
        except Exception as e:
            print(f"Error saving bookmarks: {e}")

_instance = None

def get_bookmark_manager() -> SandboxBookmarkManager:
    global _instance
    if _instance is None:
        _instance = SandboxBookmarkManager()
    return _instance
```

- [ ] **Step 2: Commit SandboxBookmarkManager**

```bash
git add src/atbcmder/platform/macos_sandbox.py
git commit -m "feat: add SandboxBookmarkManager for macOS Security-Scoped Bookmarks"
```

### Task 2: Permission Onboarding UI

**Files:**
- Create: `src/atbcmder/ui/permission_onboarding.py`

**Interfaces:**
- Consumes: `platform.macos_sandbox.SandboxBookmarkManager`
- Produces: `PermissionOnboardingDialog`

- [ ] **Step 1: Write the PermissionOnboardingDialog**

Create `src/atbcmder/ui/permission_onboarding.py`:

```python
"""
First-launch onboarding dialog for Mac App Store Sandbox permissions.
"""
from __future__ import annotations
from pathlib import Path
from PySide6.QtWidgets import (
    QDialog, QVBoxLayout, QHBoxLayout, QLabel, QPushButton, QMessageBox
)
from PySide6.QtCore import Qt
from ..core.i18n import tr
from ..platform.macos_sandbox import get_bookmark_manager

class PermissionOnboardingDialog(QDialog):
    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self.setWindowTitle(tr("Grant Filesystem Access"))
        self.setModal(True)
        self.resize(500, 300)
        
        layout = QVBoxLayout(self)
        
        lbl_title = QLabel(tr("Welcome to ATBCmder!"))
        lbl_title.setStyleSheet("font-size: 18px; font-weight: bold;")
        layout.addWidget(lbl_title)
        
        lbl_desc = QLabel(tr(
            "Because this version of ATBCmder is distributed via the Mac App Store, "
            "it runs inside a secure Sandbox.\\n\\n"
            "To function properly as a file manager, it needs your permission to access "
            "critical folders. Please click the buttons below to grant access."
        ))
        lbl_desc.setWordWrap(True)
        layout.addWidget(lbl_desc)
        
        self.btn_home = QPushButton(tr("Grant Access to Home (~)"))
        self.btn_home.clicked.connect(self._grant_home)
        layout.addWidget(self.btn_home)
        
        self.btn_volumes = QPushButton(tr("Grant Access to External Disks (/Volumes)"))
        self.btn_volumes.clicked.connect(self._grant_volumes)
        layout.addWidget(self.btn_volumes)
        
        layout.addStretch()
        
        btn_close = QPushButton(tr("Done"))
        btn_close.clicked.connect(self.accept)
        layout.addWidget(btn_close, alignment=Qt.AlignmentFlag.AlignRight)

    def _grant_home(self) -> None:
        mgr = get_bookmark_manager()
        if mgr.request_access(str(Path.home()), self):
            self.btn_home.setEnabled(False)
            self.btn_home.setText(tr("Home Access Granted"))
        else:
            QMessageBox.warning(self, tr("Access Denied"), tr("Permission was not granted."))

    def _grant_volumes(self) -> None:
        mgr = get_bookmark_manager()
        if mgr.request_access("/Volumes", self):
            self.btn_volumes.setEnabled(False)
            self.btn_volumes.setText(tr("External Disks Granted"))
        else:
            QMessageBox.warning(self, tr("Access Denied"), tr("Permission was not granted."))
```

- [ ] **Step 2: Commit PermissionOnboardingDialog**

```bash
git add src/atbcmder/ui/permission_onboarding.py
git commit -m "feat: add PermissionOnboardingDialog for initial sandbox setup"
```

### Task 3: Integrate into Main Entry Point

**Files:**
- Modify: `src/atbcmder/main.py:80-90`

**Interfaces:**
- Consumes: `platform.macos_sandbox.is_sandboxed`, `platform.macos_sandbox.get_bookmark_manager`, `ui.permission_onboarding.PermissionOnboardingDialog`

- [ ] **Step 1: Modify main.py to restore bookmarks and show onboarding**

In `src/atbcmder/main.py`, replace the end of the `main()` function:

```python
    # ... before `window = MainWindow()` ...
    from .platform.macos_sandbox import get_bookmark_manager, is_sandboxed
    
    if is_sandboxed():
        bm_manager = get_bookmark_manager()
        bm_manager.restore_all()
        
        # Check if first run (if bookmarks file is empty/non-existent)
        if not bm_manager._bookmarks_file.exists():
            from .ui.permission_onboarding import PermissionOnboardingDialog
            dlg = PermissionOnboardingDialog()
            dlg.exec()

    # Launch main window
    window = MainWindow()
    
    # Check if window should be maximized
    if cfg.get("window", "maximized", default=False):
        window.showMaximized()
    else:
        window.show()

    sys.exit(app.exec())
```

- [ ] **Step 2: Commit main.py modifications**

```bash
git add src/atbcmder/main.py
git commit -m "feat: integrate sandbox bookmarks restore and onboarding in main.py"
```

### Task 4: On-Demand Access in File Panel

**Files:**
- Modify: `src/atbcmder/ui/file_panel.py` (specifically `set_model` and `_on_load_error`)

**Interfaces:**
- Consumes: `core.fs_model.FileSystemModel.load_error`, `platform.macos_sandbox.is_sandboxed`, `platform.macos_sandbox.get_bookmark_manager`

- [ ] **Step 1: Connect load_error in FilePanel**

In `src/atbcmder/ui/file_panel.py`, locate `def set_model(self, model: FileSystemModel) -> None:`.
Add a connection to `load_error`:

```python
    def set_model(self, model: FileSystemModel) -> None:
        # ... existing disconnects ...
        
        self.tab_widget.currentWidget().setModel(model)
        
        # Connect to load_error
        model.load_error.connect(self._on_load_error)
        # ... existing connects ...
```

- [ ] **Step 2: Implement _on_load_error to request on-demand access**

Add the `_on_load_error` method to `FilePanel`:

```python
    def _on_load_error(self, msg: str) -> None:
        """Handle errors emitted when loading a directory (e.g., PermissionError)."""
        from ..platform.macos_sandbox import is_sandboxed, get_bookmark_manager
        
        if is_sandboxed() and "Permission denied" in msg:
            model = self.current_model()
            if model:
                path = model.current_path
                reply = QMessageBox.question(
                    self, 
                    tr("Access Denied"), 
                    tr("You do not have permission to access:\\n\\n%s\\n\\nWould you like to request access?") % path,
                    QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No
                )
                if reply == QMessageBox.StandardButton.Yes:
                    mgr = get_bookmark_manager()
                    if mgr.request_access(path, self):
                        # Retry loading the directory
                        model.refresh()
                        return
        
        # Fallback to standard error display if not handled
        QMessageBox.warning(self, tr("Error loading directory"), msg)
```

*(Note: Adjust the `"Permission denied"` string check based on the exact exception text emitted by `os.scandir` in `DirectoryLoader` if needed, typically it contains "Permission denied" or `[Errno 13]`).*

- [ ] **Step 3: Commit file_panel.py modifications**

```bash
git add src/atbcmder/ui/file_panel.py
git commit -m "feat: handle PermissionError with on-demand sandbox access request"
```

### Task 5: Update App Store Entitlements

**Files:**
- Modify: `scripts/entitlements.mas.plist`

- [ ] **Step 1: Add bookmark entitlement**

Modify `scripts/entitlements.mas.plist` to add the `com.apple.security.files.bookmarks.app-scope` entitlement.

```xml
    <!-- Allow opening files/folders explicitly selected by the user -->
    <key>com.apple.security.files.user-selected.read-write</key>
    <true/>
    
    <!-- Allow persisting security-scoped bookmarks -->
    <key>com.apple.security.files.bookmarks.app-scope</key>
    <true/>
```

- [ ] **Step 2: Commit entitlements modification**

```bash
git add scripts/entitlements.mas.plist
git commit -m "build: add bookmarks.app-scope entitlement for macOS Sandbox"
```
