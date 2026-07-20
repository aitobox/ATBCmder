# macOS Sandbox Bookmarks Design

## Goal
Implement a user-friendly mechanism to request and persist filesystem access permissions in the macOS App Sandbox environments (specifically for Mac App Store distribution). This uses macOS Security-Scoped Bookmarks to remember permissions granted by the user via `NSOpenPanel`.

## Architecture Overview
The system relies on a hybrid approach to user authorization:
1. **Initial Onboarding**: On first launch, a dialog guides the user to grant access to critical directories (Home `~` and `/Volumes`).
2. **On-Demand Requests**: When the user tries to access a directory that is restricted (e.g., resulting in a `PermissionError`), an `NSOpenPanel` is presented to request access just-in-time.

The permissions granted are persisted as Security-Scoped Bookmarks, allowing subsequent app launches to silently regain access without prompting the user again.

## Components

### 1. `platform/macos_sandbox.py` (New)
Encapsulates all logic for interacting with macOS Security-Scoped Bookmarks via PyObjC.
* **Responsibilities**:
    *   Create bookmark data from a URL using `NSURL.bookmarkDataWithOptions:includingResourceValuesForKeys:relativeToURL:error:`.
    *   Resolve bookmark data into a URL and start accessing the security-scoped resource using `NSURL.URLByResolvingBookmarkData:options:relativeToURL:bookmarkDataIsStale:error:` and `startAccessingSecurityScopedResource`.
    *   Stop accessing the resource using `stopAccessingSecurityScopedResource`.
    *   Manage a persistent store of these bookmarks (e.g., in `~/Library/Application Support/ATBCmder/bookmarks.plist`).
    *   Provide a high-level API to request access to a path (triggering `NSOpenPanel`).

### 2. `ui/permission_onboarding.py` (New)
A dialog presented to the user on their first launch.
* **Responsibilities**:
    *   Explain *why* ATBCmder needs permissions (App Store Sandboxing rules).
    *   Provide buttons/actions to authorize the Home directory (`~`) and External/Network Volumes (`/Volumes`).
    *   Call into `macos_sandbox.py` to trigger the `NSOpenPanel` and save the bookmarks when the user proceeds.

### 3. `main.py` (Modified)
The application entry point.
* **Responsibilities**:
    *   During startup, call `macos_sandbox.py` to restore and start accessing all previously saved bookmarks.
    *   Check if it's the first run (e.g., via a setting in `atbcmder.xml` or the absence of the bookmarks plist).
    *   If it is the first run, show the `PermissionOnboardingDialog` before or alongside the main window.

### 4. `ui/file_panel.py` / `core/fs_model.py` (Modified)
The core file system navigation logic.
* **Responsibilities**:
    *   When an operation (like listing directory contents) fails due to a permission error (`EPERM` or similar access denied), catch the error.
    *   Prompt the user to authorize the path by calling the on-demand access request API in `macos_sandbox.py`.
    *   If authorized, retry the operation.

### 5. `scripts/entitlements.mas.plist` (Modified)
The entitlements file used for App Store builds.
* **Responsibilities**:
    *   Ensure `com.apple.security.app-sandbox` is `true`.
    *   Ensure `com.apple.security.files.user-selected.read-write` is `true`.
    *   Add `com.apple.security.files.bookmarks.app-scope` set to `true` to allow persisting these bookmarks.

## Data Flow
1. **Creation**: `NSOpenPanel` returns an `NSURL` -> Generate Bookmark `NSData` -> Save to `bookmarks.plist`.
2. **Restoration**: Read `bookmarks.plist` -> Resolve `NSData` to `NSURL` -> Call `startAccessingSecurityScopedResource` -> Keep track of accessed URLs to `stopAccessingSecurityScopedResource` on app exit if needed (though the OS often cleans up process-scoped access when the app quits, doing it cleanly is best practice).

## Error Handling
* If bookmark resolution fails (e.g., the directory was deleted or the bookmark is stale), the system should remove the invalid bookmark from the plist and degrade gracefully.
* If the user cancels the `NSOpenPanel`, the operation (onboarding or on-demand access) should fail cleanly without crashing.

## Testing Strategy
Testing sandboxed behavior requires running the app within the sandbox.
* We will verify the `macos_sandbox.py` logic can correctly create and resolve bookmarks in a non-sandboxed environment (the fallback behavior usually works, or we can mock PyObjC calls).
* For full validation, the app must be built and run with the sandbox entitlements enabled.

## Ambiguity / Refinements
* **State Management**: The UI should track whether it's running in a sandboxed environment to decide whether to show the onboarding or trigger on-demand requests. If not sandboxed, it shouldn't bother the user. We can check for the existence of the `APP_SANDBOX_CONTAINER_ID` environment variable to detect sandboxing.
