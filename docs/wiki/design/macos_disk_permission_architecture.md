# macOS Filesystem Permission and Sandbox Security Architecture Design

This document details ATBCmder's filesystem permission architecture on macOS, specifically addressing the dual-layer security model (TCC vs. App Sandbox), App Store Review Guideline 2.4.5(v) compliance, Security-Scoped Bookmarks persistence, path promotion strategies, unified multi-volume permission chaining, and fallback navigation.

---

## 1. Background and Core Challenges

In modern macOS environments—particularly for apps distributed via the Mac App Store—file manager applications face stringent kernel and user-space security constraints. Improper handling leads to degraded user experience, broken navigability, and rejection during Apple App Review.

```mermaid
graph TD
    subgraph "macOS Security Architecture"
        App["ATBCmder Application Process"]
        App --> FS["POSIX Filesystem Call (open, scandir, stat)"]
        
        FS --> KernelCheck{"Kernel Evaluation"}
        
        subgraph "Layer 1: App Sandbox (Kernel XNU / sandboxd)"
            KernelCheck --> SBCheck{"Inside App Container (~/.../Data)?"}
            SBCheck -- "Yes" --> SBOk["Allow Sandbox Access"]
            SBCheck -- "No" --> BookmarkCheck{"Security-Scoped Bookmark Active?"}
            BookmarkCheck -- "Yes" --> SBOk
            BookmarkCheck -- "No" --> SBFail["Errno 1: Operation not permitted"]
        end
        
        subgraph "Layer 2: TCC Privacy Framework (tccd)"
            SBOk --> TCCCheck{"Protected Privacy Directory? (Mail, Safari, Messages)"}
            TCCCheck -- "No" --> AccessGranted["Access Granted"]
            TCCCheck -- "Yes" --> FDACheck{"Full Disk Access (FDA) Granted?"}
            FDACheck -- "Yes" --> AccessGranted
            FDACheck -- "No" --> TCCFail["Errno 1: Operation not permitted"]
        end
    end
```

### 1.1 The Dual-Layer Security Model: TCC vs. App Sandbox

A common misconception is that granting **Full Disk Access (FDA)** in macOS System Settings allows an App Store sandboxed application to read any path on the disk. **This is fundamentally false**:

1. **TCC (Transparency, Consent, and Control)**:
   - Managed by the system daemon `tccd`.
   - Protects specific user-privacy databases (e.g., `~/Library/Mail`, `~/Library/Messages`, `~/Library/Safari`, `~/Library/Calendars`, and `/Library/Application Support/com.apple.TCC`).
   - Granted via macOS System Settings → Privacy & Security → Full Disk Access.
   - **TCC does not bypass or disable the App Sandbox.**

2. **App Sandbox (`sandboxd` / AppleSystemPolicy)**:
   - Enforced directly by the XNU kernel for binaries compiled with `com.apple.security.app-sandbox = true`.
   - Confines the application to its sandboxed container directory (`~/Library/Containers/com.aitobox.atbcmder/Data`).
   - **Blocks all filesystem access outside the container**, regardless of whether the user granted FDA in System Settings.
   - Access outside the container can **only** be unlocked through Apple's Powerbox framework (`NSOpenPanel` running in `com.apple.appkit.xpc.openAndSavePanelService`), which mints a cryptographic `Security-Scoped Bookmark` (`com.apple.security.files.user-selected.read-write`).

### 1.2 The Root Directory Rejection (Guideline 2.4.5(v))

Early versions of ATBCmder provided a button titled `"Grant Access to Root Directory (/)"` that invoked `NSOpenPanel` targeting `/`. Version 1.9.3 was rejected by Apple Review:

> **Guideline 2.4.5(v) - Performance - Software Requirements**  
> *"Your app requests admin or root privileges... requesting access to the root directory ('/') is unacceptable for a sandboxed utility."*

When commit `0c8f4648` removed the root directory prompt to comply with Guideline 2.4.5(v), it inadvertently omitted a dedicated grant path for the user's Home directory (`~`), leaving users with only the FDA toggle and an External Disks (`/Volumes`) button.

### 1.3 The "Whack-a-Mole" Subfolder Permission Avalanche

In macOS:
- `/Volumes` contains mount points for external drives, disk images, and a symlink to the root partition (`Macintosh HD -> /`).
- Granting `/Volumes` alone mints a bookmark for the canonical path `/Volumes`. Because the XNU sandbox checks canonical paths, a bookmark for `/Volumes` **does not cover `/Users/<username>`**.
- Consequently, whenever users navigated to `Desktop`, `Downloads`, `Pictures`, `Music`, or `Library`, the file panel trapped them in a "whack-a-mole" cycle, prompting for a separate sandbox bookmark on every directory transition.
- Navigating up (`..`) from the sandbox container `Data` directory triggered up to 5 consecutive permission modals (`Data` → `com.aitobox.atbcmder` → `Containers` → `Library` → `/Users/<user>`).

---

## 2. Architecture and Subsystems

The permission architecture is divided across three layers:
1. Low-level Sandbox Bookmark and probe management ([`macos_sandbox.py`](file:///Users/brainzhang/work/aitobox/ATBCmder/src/atbcmder/platform/macos_sandbox.py)).
2. User onboarding and on-demand authorization UI ([`permission_onboarding.py`](file:///Users/brainzhang/work/aitobox/ATBCmder/src/atbcmder/ui/permission_onboarding.py), [`drag_to_grant_panel.py`](file:///Users/brainzhang/work/aitobox/ATBCmder/src/atbcmder/ui/drag_to_grant_panel.py)).
3. View-level error recovery and safe fallback navigation ([`file_panel.py`](file:///Users/brainzhang/work/aitobox/ATBCmder/src/atbcmder/ui/file_panel.py), [`main_window.py`](file:///Users/brainzhang/work/aitobox/ATBCmder/src/atbcmder/ui/main_window.py), [`config.py`](file:///Users/brainzhang/work/aitobox/ATBCmder/src/atbcmder/core/config.py)).

```mermaid
sequenceDiagram
    autonumber
    participant FP as FilePanel
    participant SM as SandboxBookmarkManager
    participant Dlg as PermissionOnboardingDialog
    participant PB as Apple Powerbox (NSOpenPanel)
    participant Kernel as macOS Kernel (XNU)

    FP->>FP: _on_load_error("[Errno 1] Operation not permitted")
    FP->>SM: is_dir_readable(target)?
    SM-->>FP: False
    FP->>SM: has_full_disk_access() && has_access_to(target)?
    SM-->>FP: False (Needs Sandbox / FDA grant)
    
    FP->>Dlg: Instantiate with target_path
    Dlg->>SM: promote_grant_path(target_path)
    Note over Dlg: If target in Home (~), promote to real_home()<br/>If target in /Volumes, promote to /Volumes
    
    Dlg->>PB: _grant_volumes() -> request_access("/Volumes")
    PB-->>Dlg: Selected URL (e.g. /Volumes or /Volumes/Macintosh HD)
    Dlg->>SM: Save Bookmark & startAccessingSecurityScopedResource()
    
    opt Personal Home (~) not yet covered
        Dlg->>PB: Auto-chain request_access(real_home())
        PB-->>Dlg: Selected URL (/Users/<username>)
        Dlg->>SM: Save Bookmark & startAccessingSecurityScopedResource()
    end
    
    Dlg->>FP: emit access_granted(path)
    FP->>FP: model.refresh()
    Dlg->>Dlg: _auto_accept_if_target_granted() -> accept()
```

---

## 3. Key Design Components

### 3.1 Smart Path Promotion (`promote_grant_path`)

To prevent the subfolder permission avalanche, [`promote_grant_path()`](file:///Users/brainzhang/work/aitobox/ATBCmder/src/atbcmder/platform/macos_sandbox.py#L167-L208) inspects the requested directory and promotes narrow subfolders to their broadest safe ancestor root:

```python
def promote_grant_path(path: str) -> str:
    if not path or path.startswith("vfs://"):
        return path

    home = os.path.abspath(real_home())
    abs_path = os.path.abspath(path)
    real_path = resolve_sandbox_path(abs_path)

    # 1. Any subfolder inside ~ (Desktop, Downloads, Library, or container symlinks)
    #    promotes to real_home() so one grant permanently unlocks the user's home tree.
    for candidate in (real_path, abs_path):
        try:
            if home and os.path.commonpath((candidate, home)) == home:
                return home
        except ValueError:
            pass

    # 2. Any path inside /Volumes promotes to /Volumes (or the mounted volume root).
    for candidate in (real_path, abs_path):
        try:
            if os.path.commonpath((candidate, "/Volumes")) == "/Volumes":
                mgr = get_bookmark_manager()
                if not mgr.has_access_to("/Volumes"):
                    return "/Volumes"
                rel = os.path.relpath(candidate, "/Volumes")
                if rel and rel != ".":
                    top_vol = rel.split(os.sep, 1)[0]
                    return os.path.join("/Volumes", top_vol)
                return "/Volumes"
        except ValueError:
            pass

    return path
```

#### Resolution of Sandbox Symlinks
Inside the sandbox container (`~/Library/Containers/com.aitobox.atbcmder/Data`), macOS creates symlinks for standard folders (`Desktop -> ../../../../Desktop`, etc.). [`resolve_sandbox_path()`](file:///Users/brainzhang/work/aitobox/ATBCmder/src/atbcmder/platform/macos_sandbox.py#L151-L165) calls `os.path.realpath()` safely to canonicalize paths before evaluating membership.

### 3.2 Unified 2-in-1 Permission Flow (`_grant_volumes`)

To preserve the clean "two switches" UI requested by users while adhering strictly to Guideline 2.4.5(v), the dialog offers:
1. **Switch 1**: Full Disk Access (FDA) via System Settings.
2. **Switch 2**: Combined Disk & Home Directory Authorization via `_grant_volumes()`.

```python
def _grant_volumes(self) -> None:
    mgr = get_bookmark_manager()
    granted_any = False

    # Step 1: Request /Volumes.
    # If the user selects 'Macintosh HD' inside /Volumes, this single step
    # resolves to '/' and unlocks both /Volumes and ~ simultaneously!
    if not mgr.has_access_to("/Volumes"):
        if mgr.request_access("/Volumes", self):
            granted_any = True
            self.access_granted.emit("/Volumes")
        else:
            QMessageBox.warning(self, tr("Access Denied"), tr("Permission was not granted."))
            return

    # Step 2: If Personal Home (~) is still not covered (e.g. user clicked
    # Grant Access directly on /Volumes without selecting Macintosh HD),
    # automatically chain the Home directory request in sequence.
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
```

#### Outcomes of the Unified Workflow:
- **1-Click Total Grant**: If the user selects the `Macintosh HD` symlink inside `/Volumes`, `NSOpenPanel` returns `'/'`. `has_access_to("/")` covers both `/Volumes` and `~`. The second panel is skipped automatically.
- **Seamless 2-Step Chaining**: If the user clicks "Grant Access" directly on `/Volumes`, Step 1 succeeds for `/Volumes`, and Step 2 immediately presents the prompt for `~`. The user taps Enter / Grant Access, completing both without returning to the dialog.
- **Accurate State Tracking**: Switch 2 only displays `✓ External Disks Access Granted` when **both** `/Volumes` and `real_home()` are active. If an existing install only granted `/Volumes`, Switch 2 displays `Grant Access to Home Directory (~)` as an active button.

### 3.3 Hidden and System Directory Support in `NSOpenPanel`

In macOS, system paths (`/opt`, `/private/etc`, `/var`, `/tmp`, `/usr`, `~/Library`) possess the BSD `UF_HIDDEN` flag (`0x8000`). By default, `NSOpenPanel.showsHiddenFiles` is `False`, causing the panel to refuse navigation or hide directory contents.

In [`SandboxBookmarkManager.request_access()`](file:///Users/brainzhang/work/aitobox/ATBCmder/src/atbcmder/platform/macos_sandbox.py#L305-L318):

```python
if _is_hidden_or_system_path(path):
    panel.setShowsHiddenFiles_(True)
```

`_is_hidden_or_system_path` inspects path components for leading dots, known system prefixes, and verifies `stat.st_flags & stat.UF_HIDDEN` on ancestor directories.

### 3.4 Security-Scoped Bookmark Persistence Lifecycle

In [`SandboxBookmarkManager`](file:///Users/brainzhang/work/aitobox/ATBCmder/src/atbcmder/platform/macos_sandbox.py#L214-L385):

1. **Creation**:
   ```python
   bookmark_data, error = selected_url.bookmarkDataWithOptions_includingResourceValuesForKeys_relativeToURL_error_(
       NSURLBookmarkCreationWithSecurityScope, None, None, None
   )
   ```
2. **Persistence**:
   Saved as binary plist data to `~/Library/Containers/com.aitobox.atbcmder/Data/Library/Preferences/atbcmder/sandbox_bookmarks.plist`.
3. **Restoration on App Launch**:
   Resolved via `NSURLBookmarkResolutionWithSecurityScope | NSURLBookmarkResolutionWithoutUI (256)`.
   Upon resolution, `startAccessingSecurityScopedResource()` activates the kernel sandbox extension.
   Stale bookmarks are automatically refreshed and written back.
4. **Symlink-Aware Access Check**:
   `has_access_to(path)` tests both canonical `realpath` and `abspath` against all stored bookmarks:
   ```python
   targets = {os.path.abspath(path), resolve_sandbox_path(path)}
   for bookmarked_path in self._bookmarks:
       granted_set = {os.path.abspath(bookmarked_path), resolve_sandbox_path(bookmarked_path)}
       for target in targets:
           for granted in granted_set:
               if os.path.commonpath((target, granted)) == granted:
                   return True
   ```

### 3.5 Non-Modal Execution with Termination Support

Standard Qt `QDialog.exec()` creates an AppKit modal session (`[NSApp runModalForWindow:]`), which causes Qt's Cocoa delegate to reject macOS system termination requests (such as the "Quit & Reopen" prompt triggered when toggling Full Disk Access in System Settings).

In [`PermissionOnboardingDialog.exec()`](file:///Users/brainzhang/work/aitobox/ATBCmder/src/atbcmder/ui/permission_onboarding.py#L209-L232):

```python
def exec(self) -> int:
    self.setModal(False)
    loop = QEventLoop(self)
    self.finished.connect(loop.quit)
    app = QApplication.instance()
    if app is not None:
        app.aboutToQuit.connect(loop.quit)
    self.show()
    loop.exec()
    return self.result()
```

This guarantees synchronous caller semantics while allowing macOS `terminate:` signals to exit cleanly.

### 3.6 Default Path Migration and POSIX Conflict Handling

1. **Safe Default Path ([`config.py`](file:///Users/brainzhang/work/aitobox/ATBCmder/src/atbcmder/core/config.py#L66-L92))**:
   - `_default_panel_path()` checks if `real_home()` is readable (via an active bookmark).
   - If readable, it returns `real_home()`.
   - On first run before onboarding, it falls back to the container `Data` directory.
2. **Automatic Panel Migration ([`main_window.py`](file:///Users/brainzhang/work/aitobox/ATBCmder/src/atbcmder/ui/main_window.py#L504-L520), [`main.py`](file:///Users/brainzhang/work/aitobox/ATBCmder/src/atbcmder/main.py#L350-L371))**:
   - As soon as the user completes onboarding, any panel still pointing to the internal container `Data` directory is automatically navigated to `real_home()`.
3. **Distinguishing POSIX Permissions from Sandbox Blocks ([`file_panel.py`](file:///Users/brainzhang/work/aitobox/ATBCmder/src/atbcmder/ui/file_panel.py#L2667-L2706))**:
   - When both FDA and Sandbox Bookmark are active for a path, but access is still denied (e.g. `/var/root` owned by `root:wheel` with mode `0700`), the dialog is **not** shown.
   - The file panel falls back to status bar reporting, avoiding a confusing modal where all buttons are disabled.

---

## 4. Code Sign Entitlements Reference

To support Security-Scoped Bookmarks, the following entitlements are strictly maintained in [`scripts/entitlements.mas.plist`](file:///Users/brainzhang/work/aitobox/ATBCmder/scripts/entitlements.mas.plist), [`scripts/build_app_nuitka_for_store.sh`](file:///Users/brainzhang/work/aitobox/ATBCmder/scripts/build_app_nuitka_for_store.sh), and [`scripts/ci/package_store_pkg.sh`](file:///Users/brainzhang/work/aitobox/ATBCmder/scripts/ci/package_store_pkg.sh):

```xml
<dict>
    <!-- App Sandbox Activation -->
    <key>com.apple.security.app-sandbox</key>
    <true/>
    
    <!-- User-selected read/write through Powerbox (NSOpenPanel) -->
    <key>com.apple.security.files.user-selected.read-write</key>
    <true/>
    
    <!-- Persist and resolve Security-Scoped Bookmarks across app launches -->
    <key>com.apple.security.files.bookmarks.app-scope</key>
    <true/>
    
    <!-- Hardened runtime exemptions for Python/PySide6 JIT and FFI -->
    <key>com.apple.security.cs.allow-unsigned-executable-memory</key>
    <true/>
    <key>com.apple.security.cs.disable-library-validation</key>
    <true/>
    <key>com.apple.security.cs.allow-jit</key>
    <true/>
</dict>
```

---

## 5. Verification and Test Suite

The permission architecture is covered by automated unit and integration tests:

| Test File | Test Case | Purpose |
| :--- | :--- | :--- |
| `tests/test_permission_onboarding.py` | `test_permission_dialog_sandbox_state` | Verifies two-switch presentation and absence of root (`/`) request. |
| `tests/test_permission_onboarding.py` | `test_grant_volumes_chains_home_and_covers_subfolders` | Tests automatic sequential chaining of `/Volumes` and `real_home()`. |
| `tests/test_permission_onboarding.py` | `test_fda_polling_triggers_restart_flow` | Tests dynamic detection when FDA is toggled in System Settings. |
| `tests/test_permission_onboarding.py` | `test_permission_dialog_i18n_multilingual` | Verifies localization across all 31 supported languages. |
| `tests/test_file_panel.py` | `test_file_panel_on_demand_access_request` | Verifies on-demand permission interception upon load errors. |
| `tests/test_file_panel.py` | `test_is_dir_readable` | Validates sandbox directory readability probing. |
