"""
macOS Security-Scoped Bookmarks management.

Handles requesting access via NSOpenPanel and persisting bookmarks so that
the app (running inside the macOS App Sandbox) can reach the user's home
directory and mounted network drives across re-launches.

Public API
----------
is_sandboxed() -> bool
    Return True when running inside the macOS App Sandbox.

get_bookmark_manager() -> SandboxBookmarkManager
    Return the process-wide singleton manager.

SandboxBookmarkManager
    .restore_all()              – reload + re-activate persisted bookmarks
    .request_access(path, win)  – show NSOpenPanel and persist a new bookmark
    ._save()                    – flush bookmarks dict to plist on disk
"""
from __future__ import annotations

import os
import sys
from pathlib import Path


# ---------------------------------------------------------------------------
# Sandbox detection
# ---------------------------------------------------------------------------

def is_sandboxed() -> bool:
    """Return True if the app is currently running inside the macOS App Sandbox."""
    if sys.platform != "darwin":
        return False
    return "APP_SANDBOX_CONTAINER_ID" in os.environ or "/Library/Containers/" in os.environ.get("HOME", "")


def is_dir_readable(path: str) -> bool:
    """Return True if the directory path can actually be read.

    In the macOS App Sandbox, os.access(path, os.R_OK) is misleading because
    it only checks POSIX mode bits and returns True for '/' and system paths
    even when reading the directory raises PermissionError [Errno 1].
    """
    if not os.path.isabs(path) and not path.startswith("vfs://"):
        path = os.path.abspath(path)
    if not os.path.isdir(path):
        return False
    try:
        with os.scandir(path) as it:
            next(it, None)
        return True
    except (PermissionError, OSError):
        return False


# Probe targets for Full Disk Access detection (in priority order).
#
# Primary:   /Library/Application Support/com.apple.TCC/
#   - This directory ALWAYS exists on every macOS installation.
#   - It is protected by the TCC daemon and requires FDA to enumerate.
#   - It is NOT inside the user's home, so it won't be confused with
#     Security-Scoped Bookmarks.
#
# Fallback user-level dirs (may not exist on all machines, but if they
# exist and are readable, FDA is confirmed):
#   ~/Library/Mail, ~/Library/Safari, ~/Library/Messages, ~/Library/Calendars
_FDA_PROBE_PRIMARY = "/Library/Application Support/com.apple.TCC"


def _fda_probe_fallbacks() -> tuple[str, ...]:
    from ..utils.path_utils import real_home  # noqa: PLC0415
    home = real_home()
    return (
        os.path.join(home, "Library/Mail"),
        os.path.join(home, "Library/Safari"),
        os.path.join(home, "Library/Messages"),
        os.path.join(home, "Library/Calendars"),
    )


def has_full_disk_access() -> bool:
    """Return True if the app has been granted Full Disk Access (TCC).

    Full Disk Access is a macOS TCC permission that is entirely separate from
    Security-Scoped Bookmarks.  It cannot be detected via NSOpenPanel or the
    bookmark manager; the only reliable check is to attempt reading a directory
    that is protected by TCC.

    Detection strategy (in order):
    1. ``ATB_DEBUG_NO_FDA=1`` env var — forces False for UI development/testing.
       Useful when the binary is ad-hoc signed and TCC cannot be revoked via
       System Settings (non-sandboxed builds bypass TCC enforcement at the FS
       level).  Set via ``launchctl setenv ATB_DEBUG_NO_FDA 1`` before launching.
    2. ``/Library/Application Support/com.apple.TCC/`` — always present on
       every macOS installation; protected by TCC, requires FDA to enumerate.
    3. Per-user TCC-protected dirs (Mail, Safari, …) as fallback in case the
       primary probe fails for an unexpected reason.

    Returns True even when not sandboxed, if the actual probe succeeds.
    Returns False when running on a non-Darwin platform.
    """
    if sys.platform != "darwin":
        return False

    # Debug/test override: force "no FDA" state for UI development.
    # Usage: launchctl setenv ATB_DEBUG_NO_FDA 1  (then open -a ATBCmder)
    # Remove: launchctl unsetenv ATB_DEBUG_NO_FDA
    if os.environ.get("ATB_DEBUG_NO_FDA") == "1":
        return False

    # Primary probe: system TCC database directory (always exists).
    try:
        with os.scandir(_FDA_PROBE_PRIMARY) as it:
            next(it, None)
        return True
    except PermissionError:
        pass  # FDA not granted — expected path
    except OSError:
        pass  # Unexpected; fall through to per-user probes

    # Fallback probes: per-user TCC-protected directories.
    for probe in _fda_probe_fallbacks():
        if not os.path.isdir(probe):
            continue
        try:
            with os.scandir(probe) as it:
                next(it, None)
            return True
        except (PermissionError, OSError):
            pass

    return False


# ---------------------------------------------------------------------------
# Bookmark flags (may be imported from Foundation; fall back to literals)
# ---------------------------------------------------------------------------

try:
    from Foundation import (  # type: ignore[import]
        NSURLBookmarkCreationWithSecurityScope,
        NSURLBookmarkResolutionWithSecurityScope,
    )
except Exception:
    NSURLBookmarkCreationWithSecurityScope = 2048   # type: ignore[assignment]
    NSURLBookmarkResolutionWithSecurityScope = 1024  # type: ignore[assignment]


# ---------------------------------------------------------------------------
# SandboxBookmarkManager
# ---------------------------------------------------------------------------

class SandboxBookmarkManager:
    """Manages Security-Scoped Bookmarks for persistent filesystem access.

    Bookmarks are stored as a plist in the app's Application Support directory.
    Each entry maps an absolute path string to the raw bookmark bytes.
    """

    def __init__(self) -> None:
        # Import here to avoid hard dependency on atbcmder.core at module load.
        from ..core.config import config_directory  # noqa: PLC0415

        self._bookmarks_file: Path = config_directory() / "sandbox_bookmarks.plist"
        self._bookmarks: dict[str, bytes] = {}
        # Keep references to NSURL objects whose security scope we have started,
        # so they are not GC'd and so we can stop access on teardown.
        self._accessed_urls: list = []

    # ------------------------------------------------------------------
    # Public interface
    # ------------------------------------------------------------------

    def restore_all(self) -> None:
        """Load and resolve all bookmarks, starting access to each one.

        Safe to call when not sandboxed (returns immediately) or when
        PyObjC is unavailable (catches ImportError gracefully).
        """
        if not is_sandboxed():
            return

        try:
            import plistlib  # stdlib – always available

            from Foundation import NSURL, NSData  # type: ignore[import]

            if not self._bookmarks_file.exists():
                return

            with open(self._bookmarks_file, "rb") as fh:
                self._bookmarks = plistlib.load(fh)

            resolution_flags = (
                NSURLBookmarkResolutionWithSecurityScope
                | 256  # NSURLBookmarkResolutionWithoutUI = 256 (no picker dialog)
            )

            valid_bookmarks: dict[str, bytes] = {}
            for path, data_bytes in self._bookmarks.items():
                try:
                    ns_data = NSData.dataWithBytes_length_(data_bytes, len(data_bytes))
                    url, is_stale, error = (
                        NSURL.URLByResolvingBookmarkData_options_relativeToURL_bookmarkDataIsStale_error_(
                            ns_data,
                            resolution_flags,
                            None,
                            None,
                            None,
                        )
                    )
                    if url and not error:
                        resolved_path: str = url.path() or path
                        if url.startAccessingSecurityScopedResource():
                            self._accessed_urls.append(url)
                        # After successful resolution, check for staleness
                        if is_stale and url:
                            # Refresh the bookmark
                            refreshed, err = url.bookmarkDataWithOptions_includingResourceValuesForKeys_relativeToURL_error_(
                                NSURLBookmarkCreationWithSecurityScope, None, None, None
                            )
                            if refreshed and not err:
                                valid_bookmarks[resolved_path] = bytes(refreshed)
                            else:
                                valid_bookmarks[resolved_path] = data_bytes  # keep old if refresh fails
                        else:
                            valid_bookmarks[resolved_path] = data_bytes
                except Exception as inner_exc:  # noqa: BLE001
                    print(f"[SandboxBookmarkManager] Skipping bookmark for {path!r}: {inner_exc}")

            # Prune any bookmarks that failed to resolve.
            if len(valid_bookmarks) != len(self._bookmarks):
                self._bookmarks = valid_bookmarks
                self._save()

        except Exception as exc:  # noqa: BLE001
            print(f"[SandboxBookmarkManager] Error restoring bookmarks: {exc}")

    def request_access(self, path: str, parent_widget=None) -> bool:
        """Prompt the user to grant access to *path* via NSOpenPanel.

        When not sandboxed, returns True immediately (no panel needed).
        On success the bookmark is persisted and access is started.

        Args:
            path: The directory path for which access is requested.
            parent_widget: Unused; kept for API symmetry with Qt callers.

        Returns:
            True if access was granted and the bookmark was saved.
        """
        if not is_sandboxed():
            return True

        try:
            from AppKit import NSOpenPanel, NSModalResponseOK  # type: ignore[import]
            from Foundation import NSURL  # type: ignore[import]

            panel = NSOpenPanel.openPanel()
            panel.setCanChooseFiles_(False)
            panel.setCanChooseDirectories_(True)
            panel.setAllowsMultipleSelection_(False)
            panel.setMessage_(
                f"Please grant ATBCmder access to this directory:\n{path}"
            )
            panel.setPrompt_("Grant Access")

            url = NSURL.fileURLWithPath_(path)
            panel.setDirectoryURL_(url)

            # runModal() blocks the main thread until the user dismisses the panel.
            response = panel.runModal()
            if response != NSModalResponseOK:
                return False

            selected_url = panel.URLs().objectAtIndex_(0)

            # Create a Security-Scoped Bookmark from the selected URL.
            bookmark_data, error = (
                selected_url.bookmarkDataWithOptions_includingResourceValuesForKeys_relativeToURL_error_(
                    NSURLBookmarkCreationWithSecurityScope,
                    None,
                    None,
                    None,
                )
            )
            if not bookmark_data or error:
                return False

            # Convert NSData -> bytes using bytes() builtin (PyObjC ≥ 9 compatible).
            b_data: bytes = bytes(bookmark_data)
            resolved_path: str = selected_url.path()
            self._bookmarks[resolved_path] = b_data
            self._save()

            if selected_url.startAccessingSecurityScopedResource():
                self._accessed_urls.append(selected_url)

            return True

        except Exception as exc:  # noqa: BLE001
            print(f"[SandboxBookmarkManager] Error requesting access: {exc}")
            return False

    def has_access_to(self, path: str) -> bool:
        """Return whether an App Sandbox bookmark covers *path*."""
        target = os.path.abspath(path)
        for bookmarked_path in self._bookmarks:
            granted = os.path.abspath(bookmarked_path)
            try:
                if os.path.commonpath((target, granted)) == granted:
                    return True
            except ValueError:
                continue
        return False

    def _save(self) -> None:
        """Flush in-memory bookmarks dict to the plist file on disk."""
        try:
            import plistlib

            # Ensure parent directory exists.
            self._bookmarks_file.parent.mkdir(parents=True, exist_ok=True)
            with open(self._bookmarks_file, "wb") as fh:
                plistlib.dump(self._bookmarks, fh)
        except Exception as exc:  # noqa: BLE001
            print(f"[SandboxBookmarkManager] Error saving bookmarks: {exc}")

    # ------------------------------------------------------------------
    # Teardown helper (optional – call on app exit)
    # ------------------------------------------------------------------

    def stop_all(self) -> None:
        """Stop accessing all security-scoped URLs.  Call on application exit."""
        for url in self._accessed_urls:
            try:
                url.stopAccessingSecurityScopedResource()
            except Exception:  # noqa: BLE001
                pass
        self._accessed_urls.clear()


# ---------------------------------------------------------------------------
# Module-level singleton
# ---------------------------------------------------------------------------

_instance: SandboxBookmarkManager | None = None


def get_bookmark_manager() -> SandboxBookmarkManager:
    """Return the process-wide :class:`SandboxBookmarkManager` singleton."""
    global _instance
    if _instance is None:
        _instance = SandboxBookmarkManager()
    return _instance
