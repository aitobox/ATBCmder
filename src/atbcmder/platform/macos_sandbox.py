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

import logging
import os
import sys
from pathlib import Path

logger = logging.getLogger(__name__)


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
    from ..utils.path_utils import real_home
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
# Path resolution & promotion helpers
# ---------------------------------------------------------------------------

_HIDDEN_SYSTEM_PREFIXES = (
    "/opt",
    "/etc",
    "/private",
    "/var",
    "/tmp",
    "/usr",
    "/bin",
    "/sbin",
)


def resolve_sandbox_path(path: str) -> str:
    """Return the canonical real path, resolving symlinks safely."""
    if not path or path.startswith("vfs://"):
        return path
    abs_path = os.path.abspath(path)
    try:
        real = os.path.realpath(abs_path)
        if real:
            return real
    except OSError:
        pass
    return abs_path


def promote_grant_path(path: str) -> str:
    """Promote a narrow directory path to its top-level grantable root.

    - Any path inside the user's real Home directory (``real_home()``, e.g.
      ``~/Desktop``, ``~/Downloads``, or symlinks inside the sandbox
      container ``Data/``) is promoted to ``real_home()`` so a single grant
      unlocks all personal folders at once.
    - Any path inside ``/Volumes/...`` is promoted to ``/Volumes`` (or the
      volume mount root if ``/Volumes`` is already bookmarked).
    - All other paths are returned as-is.
    """
    if not path or path.startswith("vfs://"):
        return path

    from ..utils.path_utils import real_home

    home = os.path.abspath(real_home())
    abs_path = os.path.abspath(path)
    real_path = resolve_sandbox_path(abs_path)

    for candidate in (real_path, abs_path):
        try:
            if home and os.path.commonpath((candidate, home)) == home:
                return home
        except ValueError:
            pass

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


def _is_hidden_or_system_path(path: str) -> bool:
    """Return True if *path* (or an ancestor) is hidden in Finder/NSOpenPanel."""
    if not path or path == "/Volumes":
        return False
    import stat

    for candidate in {os.path.abspath(path), resolve_sandbox_path(path)}:
        if candidate == "/Volumes":
            continue
        parts = Path(candidate).parts
        if any(p.startswith(".") for p in parts):
            return True
        for prefix in _HIDDEN_SYSTEM_PREFIXES:
            try:
                if os.path.commonpath((candidate, prefix)) == prefix:
                    return True
            except ValueError:
                pass
        cur = candidate
        while cur and cur != "/":
            try:
                st = os.stat(cur)
                if getattr(st, "st_flags", 0) & getattr(stat, "UF_HIDDEN", 0x8000):
                    return True
            except OSError:
                pass
            parent = os.path.dirname(cur)
            if parent == cur:
                break
            cur = parent
    return False


# ---------------------------------------------------------------------------
# Bookmark flags (Apple Foundation constants; defined statically to avoid
# loading PyObjC Foundation during application startup)
# ---------------------------------------------------------------------------

NSURLBookmarkCreationWithSecurityScope: int = 2048
NSURLBookmarkResolutionWithSecurityScope: int = 1024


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
        from ..core.config import config_directory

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
                        raw_path = None
                        try:
                            if callable(getattr(url, "path", None)):
                                raw_path = url.path()
                            else:
                                raw_path = getattr(url, "path", None)
                        except Exception as exc:
                            logger.debug("Could not read resolved URL path: %s", exc)
                        resolved_path: str = raw_path if isinstance(raw_path, str) and raw_path else path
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
                except Exception as inner_exc:
                    print(f"[SandboxBookmarkManager] Skipping bookmark for {path!r}: {inner_exc}")

            # Prune or update any bookmarks that changed or failed to resolve.
            if valid_bookmarks != self._bookmarks:
                self._bookmarks = valid_bookmarks
                self._save()

        except Exception as exc:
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
            from ..core.i18n import safe_tr, tr

            panel = NSOpenPanel.openPanel()
            panel.setCanChooseFiles_(False)
            panel.setCanChooseDirectories_(True)
            panel.setAllowsMultipleSelection_(False)
            if _is_hidden_or_system_path(path):
                panel.setShowsHiddenFiles_(True)
            panel.setMessage_(
                safe_tr(
                    "Please click 'Grant Access' at the bottom-right to authorize this directory:\n%s",
                    path,
                )
            )
            panel.setPrompt_(tr("Grant Access"))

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
            raw_path = None
            try:
                if callable(getattr(selected_url, "path", None)):
                    raw_path = selected_url.path()
                else:
                    raw_path = getattr(selected_url, "path", None)
            except Exception as exc:
                logger.debug("Could not read selected URL path: %s", exc)
            resolved_path: str = raw_path if isinstance(raw_path, str) and raw_path else path
            self._bookmarks[resolved_path] = b_data
            self._save()

            if selected_url.startAccessingSecurityScopedResource():
                self._accessed_urls.append(selected_url)

            return True

        except Exception as exc:
            print(f"[SandboxBookmarkManager] Error requesting access: {exc}")
            return False

    def has_access_to(self, path: str) -> bool:
        """Return whether an App Sandbox bookmark covers *path*."""
        if not path:
            return False
        targets = {os.path.abspath(path), resolve_sandbox_path(path)}
        for bookmarked_path in self._bookmarks:
            granted_set = {os.path.abspath(bookmarked_path), resolve_sandbox_path(bookmarked_path)}
            for target in targets:
                for granted in granted_set:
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
            from ..utils.atomic_write import atomic_write_bytes

            # Ensure parent directory exists.
            self._bookmarks_file.parent.mkdir(parents=True, exist_ok=True)
            clean_bookmarks = {
                str(k): bytes(v) if not isinstance(v, bytes) else v
                for k, v in self._bookmarks.items()
                if isinstance(k, str)
            }
            atomic_write_bytes(self._bookmarks_file, plistlib.dumps(clean_bookmarks))
        except Exception as exc:
            print(f"[SandboxBookmarkManager] Error saving bookmarks: {exc}")

    # ------------------------------------------------------------------
    # Teardown helper (optional – call on app exit)
    # ------------------------------------------------------------------

    def stop_all(self) -> None:
        """Stop accessing all security-scoped URLs.  Call on application exit."""
        for url in self._accessed_urls:
            try:
                url.stopAccessingSecurityScopedResource()
            except Exception as exc:
                logger.debug("stopAccessingSecurityScopedResource failed: %s", exc)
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
