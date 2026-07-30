# Finder Drag-Drop & Clipboard Interop Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Provide full bidirectional clipboard interop (Cmd+C/X/V), rich drag-and-drop with previews and spring-loaded folders, and macOS Services support for ATBCmder.

**Architecture:** A 4-layer design adding a cross-platform ClipboardService that tracks cut/copy state, delegating OS-specific behaviors (NSPasteboard, Services) to a platform abstraction layer (FinderBridge + macOS PyObjC implementation). The UI layer is updated to consume this service and provide enhanced Drag & Drop visuals.

**Tech Stack:** Python 3.12+, PySide6, PyObjC (AppKit, Cocoa).

## Global Constraints

- Python 3.12+ (type hints everywhere)
- PySide6 (Qt6 bindings)
- Tests using pytest
- macOS native menu bar and cross-platform Qt compatibility

---

### Task 1: Platform Abstraction Layer (Interfaces and Stub)

**Files:**
- Create: `src/atbcmder/platform/finder_bridge.py`
- Create: `src/atbcmder/platform/stub_finder.py`

**Interfaces:**
- Consumes: None
- Produces: `FinderBridge` protocol, `StubFinder` implementation

- [ ] **Step 1: Write `finder_bridge.py` protocol definition**
```python
from typing import Protocol
from PySide6.QtGui import QPixmap, QApplication

class FinderBridge(Protocol):
    def read_clipboard_files(self) -> list[tuple[str, bool]]:
        """Return [(path, is_cut), ...] where is_cut is True if copied via Cut."""
        ...

    def write_clipboard_files(self, paths: list[str], cut: bool = False) -> None:
        """Write file URLs to system clipboard. Add cut marker if cut=True."""
        ...

    def get_file_icon_pixmap(self, path: str, size: int = 32) -> QPixmap | None:
        """Get system icon for file, used for drag preview."""
        ...

    def register_services(self, app: QApplication) -> None:
        """Register macOS Services menu handler."""
        ...
```

- [ ] **Step 2: Write `stub_finder.py` implementation**
```python
import os
from PySide6.QtGui import QPixmap, QApplication
from PySide6.QtCore import QUrl
from atbcmder.platform.finder_bridge import FinderBridge

class StubFinder(FinderBridge):
    def read_clipboard_files(self) -> list[tuple[str, bool]]:
        mime = QApplication.clipboard().mimeData()
        if not mime or not mime.hasUrls():
            return []
        
        results = []
        for url in mime.urls():
            if url.isLocalFile():
                results.append((url.toLocalFile(), False))
        return results

    def write_clipboard_files(self, paths: list[str], cut: bool = False) -> None:
        mime = QApplication.clipboard().mimeData()
        urls = [QUrl.fromLocalFile(p) for p in paths if os.path.exists(p)]
        mime.setUrls(urls)
        QApplication.clipboard().setMimeData(mime)

    def get_file_icon_pixmap(self, path: str, size: int = 32) -> QPixmap | None:
        return None

    def register_services(self, app: QApplication) -> None:
        pass
```

- [ ] **Step 3: Commit**
```bash
git add src/atbcmder/platform/finder_bridge.py src/atbcmder/platform/stub_finder.py
git commit -m "feat: add FinderBridge protocol and stub implementation"
```

---

### Task 2: Platform Abstraction Layer (macOS Implementation)

**Files:**
- Create: `src/atbcmder/platform/macos_finder.py`

**Interfaces:**
- Consumes: `FinderBridge` protocol
- Produces: `MacOSFinder` implementation (using PyObjC)

- [ ] **Step 1: Write `macos_finder.py` implementation**
```python
import os
import sys
from PySide6.QtGui import QPixmap, QImage, QApplication
from PySide6.QtCore import QUrl
from atbcmder.platform.finder_bridge import FinderBridge

try:
    import objc
    from AppKit import NSPasteboard, NSURL, NSWorkspace, NSApplication, NSObject, NSImage
    
    class ATBCmderServiceHandler(NSObject):
        @objc.typedSelector(b'v@:@@o^@')
        def openFiles_userData_error_(self, pasteboard, userData, error):
            if pasteboard.types().containsObject_("public.file-url"):
                classes = [NSURL]
                options = {}
                urls = pasteboard.readObjectsForClasses_options_(classes, options)
                if urls:
                    paths = [url.path() for url in urls]
                    # Post custom event or signal to main app to navigate
                    # Implementation depends on how main_window can be reached
            return None

except ImportError:
    pass

class MacOSFinder(FinderBridge):
    def __init__(self):
        super().__init__()
        
    def read_clipboard_files(self) -> list[tuple[str, bool]]:
        if "AppKit" not in sys.modules:
            # Fallback if PyObjC not installed
            from atbcmder.platform.stub_finder import StubFinder
            return StubFinder().read_clipboard_files()
            
        pb = NSPasteboard.generalPasteboard()
        if not pb.types().containsObject_("public.file-url"):
            return []
            
        classes = [NSURL]
        options = {}
        urls = pb.readObjectsForClasses_options_(classes, options)
        
        is_cut = pb.types().containsObject_("org.nspasteboard.CutBuffer")
        
        results = []
        if urls:
            for url in urls:
                results.append((url.path(), is_cut))
        return results

    def write_clipboard_files(self, paths: list[str], cut: bool = False) -> None:
        if "AppKit" not in sys.modules:
            from atbcmder.platform.stub_finder import StubFinder
            return StubFinder().write_clipboard_files(paths, cut)
            
        pb = NSPasteboard.generalPasteboard()
        pb.clearContents()
        
        urls = [NSURL.fileURLWithPath_(p) for p in paths if os.path.exists(p)]
        if urls:
            pb.writeObjects_(urls)
            if cut:
                # Add cut marker
                pb.setString_forType_("Y", "org.nspasteboard.CutBuffer")

    def get_file_icon_pixmap(self, path: str, size: int = 32) -> QPixmap | None:
        if "AppKit" not in sys.modules or not os.path.exists(path):
            return None
            
        workspace = NSWorkspace.sharedWorkspace()
        icon = workspace.iconForFile_(path)
        if not icon:
            return None
            
        icon.setSize_((size, size))
        tiff_data = icon.TIFFRepresentation()
        
        image = QImage.fromData(tiff_data)
        if not image.isNull():
            return QPixmap.fromImage(image)
        return None

    def register_services(self, app: QApplication) -> None:
        if "AppKit" not in sys.modules:
            return
            
        ns_app = NSApplication.sharedApplication()
        handler = ATBCmderServiceHandler.alloc().init()
        ns_app.setServicesProvider_(handler)
```

- [ ] **Step 2: Commit**
```bash
git add src/atbcmder/platform/macos_finder.py
git commit -m "feat: implement macOS specific Finder bridge using PyObjC"
```

---

### Task 3: Clipboard Service State Machine

**Files:**
- Create: `src/atbcmder/core/clipboard_service.py`
- Create: `tests/test_clipboard_service.py`

**Interfaces:**
- Consumes: `FinderBridge` (platform module)
- Produces: `ClipboardService` singleton

- [ ] **Step 1: Write the failing test**
```python
# tests/test_clipboard_service.py
import pytest
from atbcmder.core.clipboard_service import ClipboardService
from atbcmder.platform.stub_finder import StubFinder

def test_clipboard_service_cut_state():
    service = ClipboardService(bridge=StubFinder())
    paths = ["/tmp/file1.txt"]
    service.cut(paths)
    
    assert "/tmp/file1.txt" in service.get_cut_paths()
    service.clear()
    assert "/tmp/file1.txt" not in service.get_cut_paths()
```

- [ ] **Step 2: Run test to verify it fails**
Run: `PYTHONPATH=src pytest tests/test_clipboard_service.py -v`
Expected: FAIL with ModuleNotFoundError or ImportError

- [ ] **Step 3: Write minimal implementation**
```python
# src/atbcmder/core/clipboard_service.py
import sys
from PySide6.QtCore import QObject, Signal
from PySide6.QtGui import QApplication
from atbcmder.platform.finder_bridge import FinderBridge

class ClipboardService(QObject):
    clipboard_changed = Signal()

    def __init__(self, bridge: FinderBridge | None = None, parent: QObject | None = None):
        super().__init__(parent)
        self._cut_paths: set[str] = set()
        
        if bridge is None:
            if sys.platform == "darwin":
                from atbcmder.platform.macos_finder import MacOSFinder
                self._bridge = MacOSFinder()
            else:
                from atbcmder.platform.stub_finder import StubFinder
                self._bridge = StubFinder()
        else:
            self._bridge = bridge
            
        # Optional: connect QApplication.clipboard().dataChanged to self.clear

    def copy(self, paths: list[str]) -> None:
        self._bridge.write_clipboard_files(paths, cut=False)
        self.clear()

    def cut(self, paths: list[str]) -> None:
        self._bridge.write_clipboard_files(paths, cut=True)
        self._cut_paths = set(paths)
        self.clipboard_changed.emit()

    def paste(self, dest_dir: str, callback) -> None:
        files = self._bridge.read_clipboard_files()
        if not files:
            return
            
        paths_to_move = [p for p, is_cut in files if is_cut]
        paths_to_copy = [p for p, is_cut in files if not is_cut]
        
        if paths_to_copy:
            callback(paths_to_copy, dest_dir, move=False)
        if paths_to_move:
            callback(paths_to_move, dest_dir, move=True)
            
        self.clear()

    def paste_as_move(self, dest_dir: str, callback) -> None:
        files = self._bridge.read_clipboard_files()
        if not files:
            return
            
        paths = [p for p, _ in files]
        callback(paths, dest_dir, move=True)
        self.clear()

    def get_cut_paths(self) -> frozenset[str]:
        return frozenset(self._cut_paths)
        
    def clear(self) -> None:
        if self._cut_paths:
            self._cut_paths.clear()
            self.clipboard_changed.emit()
```

- [ ] **Step 4: Run test to verify it passes**
Run: `PYTHONPATH=src pytest tests/test_clipboard_service.py -v`
Expected: PASS

- [ ] **Step 5: Commit**
```bash
git add src/atbcmder/core/clipboard_service.py tests/test_clipboard_service.py
git commit -m "feat: add ClipboardService state machine"
```

---

### Task 4: Drag and Drop Enhancements & Cut Visuals

**Files:**
- Modify: `src/atbcmder/ui/file_panel.py`

**Interfaces:**
- Consumes: `ClipboardService` (for visual cut state), `FinderBridge` (for drag icons)
- Produces: Enhanced visual drag drop and spring-loaded folder capabilities in FileTableView

- [ ] **Step 1: Modify `FileTableView.startDrag` for visuals**
Modify `startDrag` to include `QPixmap` generation using `MacOSFinder.get_file_icon_pixmap` (via a global instance of `FinderBridge`).

- [ ] **Step 2: Modify `FileTableView.dropEvent` and `dragMoveEvent`**
Implement spring-loaded folder timer (`QTimer`) in `dragMoveEvent`. Detect Option/Alt key for `MoveAction`.

- [ ] **Step 3: Modify visual cut feedback**
In `FileTableDelegate` (if exists, or via stylesheet/paint), change opacity if the item path is in `ClipboardService.get_cut_paths()`.

- [ ] **Step 4: Commit**
```bash
git add src/atbcmder/ui/file_panel.py
git commit -m "feat: enhance drag and drop visuals and add spring-loaded folders"
```

---

### Task 5: App Integration and Hotkey Bindings

**Files:**
- Modify: `src/atbcmder/ui/main_window.py`
- Modify: `src/atbcmder/core/commands/mark_commands.py`
- Modify: `src/atbcmder/main.py`

**Interfaces:**
- Consumes: `ClipboardService`, `FinderBridge`
- Produces: Dual bindings (Cmd+C/X/V & Ctrl+C/X/V), fully functional copy/cut/paste system.

- [ ] **Step 1: Update Command Registries**
In `src/atbcmder/core/commands/mark_commands.py`, add `cm_PasteAsMove` with hotkey `Cmd+Option+V` (or `Meta+Alt+V`).

- [ ] **Step 2: Update `main_window.py`**
Instantiate a global `ClipboardService` in `MainWindow` (or pass it through config).
Modify `cmd_CopyToClipboard`, `cmd_CutToClipboard`, and `cmd_PasteFromClipboard` to call `self.clipboard_service.copy(paths)`, `cut(paths)`, and `paste(dest_dir, self._execute_copy_move)` respectively.
Add `cmd_PasteAsMove(self)`.
Map macOS hotkeys alongside existing Ctrl hotkeys for those actions.

- [ ] **Step 3: Register Services in `main.py`**
In `src/atbcmder/main.py` after `QApplication` initialization, call `bridge.register_services(app)`.

- [ ] **Step 4: Commit**
```bash
git add src/atbcmder/ui/main_window.py src/atbcmder/core/commands/mark_commands.py src/atbcmder/main.py
git commit -m "feat: integrate clipboard service and bind Cmd/Ctrl hotkeys"
```
