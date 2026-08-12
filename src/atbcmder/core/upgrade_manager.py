"""Upgrade manager core functionality for ATBCmder.

Provides version parsing and comparison utilities, as well as data structures
for application updates.
"""

from dataclasses import dataclass
import re


@dataclass
class VersionInfo:
    """Dataclass storing details about an available application version."""

    version: str
    download_url: str
    filename: str


def parse_version_from_filename(filename: str) -> str | None:
    """Parse semver string (x.y.z) from an ATBCmder installer DMG filename.

    Example filenames:
        ATBCmder-1.2.3.dmg -> "1.2.3"
        ATBCmder_1.2.3_macOS.dmg -> "1.2.3"

    Returns:
        The extracted version string, or None if no match is found.
    """
    match = re.search(r"ATBCmder[-_]?(\d+\.\d+\.\d+).*\.dmg", filename, re.IGNORECASE)
    return match.group(1) if match else None


def compare_versions(v1: str, v2: str) -> int:
    """Compare two semver-like version strings.

    Args:
        v1: First version string (e.g. "1.2.3").
        v2: Second version string (e.g. "1.2.4").

    Returns:
        -1 if v1 < v2
         0 if v1 == v2
         1 if v1 > v2
    """
    parts1 = [int(x) for x in v1.split(".") if x.isdigit()]
    parts2 = [int(x) for x in v2.split(".") if x.isdigit()]

    length = max(len(parts1), len(parts2))
    parts1.extend([0] * (length - len(parts1)))
    parts2.extend([0] * (length - len(parts2)))

    for p1, p2 in zip(parts1, parts2):
        if p1 > p2:
            return 1
        if p1 < p2:
            return -1
    return 0


# ── Network helpers ──────────────────────────────────────────────────────────

import os
import subprocess
import sys
import urllib.error
import urllib.request
import ssl

from PySide6.QtCore import QThread, Signal


def fetch_latest_version(url: str, timeout: int = 10) -> "VersionInfo | None":
    """Fetch the latest ATBCmder release by scraping *url* for `.dmg` hrefs.

    Args:
        url:     Page URL to scrape (e.g. GitHub releases page).
        timeout: HTTP request timeout in seconds.

    Returns:
        A :class:`VersionInfo` for the highest-versioned `.dmg` found, or
        ``None`` if no parseable DMG link is present on the page.

    Raises:
        Exception: Propagated on any network or I/O error so callers can handle.
    """
    req = urllib.request.Request(
        url,
        headers={
            "User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36"
        },
    )
    ctx = ssl.create_default_context()
    ctx.check_hostname = False
    ctx.verify_mode = ssl.CERT_NONE
    # Let network errors propagate to the caller (do not swallow them here).
    with urllib.request.urlopen(req, timeout=timeout, context=ctx) as response:
        html = response.read().decode("utf-8", errors="replace")

    links = re.findall(r'href="([^"]+\.dmg)"', html)

    latest_info: VersionInfo | None = None
    for link in links:
        filename = link.split("/")[-1]
        ver = parse_version_from_filename(filename)
        if ver:
            if latest_info is None or compare_versions(ver, latest_info.version) > 0:
                latest_info = VersionInfo(
                    version=ver,
                    download_url=link,
                    filename=filename,
                )
    return latest_info


# ── Qt workers ───────────────────────────────────────────────────────────────


class FetchWorker(QThread):
    """Background thread that checks for a newer ATBCmder release.

    Signals:
        result_ready: Emitted with a :class:`VersionInfo` (or ``None``) on success.
        error:        Emitted with a human-readable error message on failure.
    """

    result_ready = Signal(object)  # VersionInfo | None
    error = Signal(str)

    def __init__(self, url: str) -> None:
        super().__init__()
        self.url = url

    def run(self) -> None:  # noqa: D102
        try:
            info = fetch_latest_version(self.url)
            self.result_ready.emit(info)
        except Exception as exc:  # noqa: BLE001
            self.error.emit(str(exc))


class DownloadWorker(QThread):
    """Background thread that downloads a file in 8 KiB chunks.

    Signals:
        progress: ``(downloaded_bytes, total_bytes)`` emitted after each chunk.
                  *total_bytes* is 0 when the server omits Content-Length.
        finished: Emitted with *dest_path* when the download completes.
        error:    Emitted with a human-readable message on failure.
    """

    progress = Signal(int, int)  # downloaded, total
    finished = Signal(str)  # dest_path
    error = Signal(str)

    def __init__(self, url: str, dest_path: str) -> None:
        super().__init__()
        self.url = url
        self.dest_path = dest_path
        self._is_cancelled = False

    def cancel(self) -> None:
        """Request cancellation.  The download loop checks this flag per chunk."""
        self._is_cancelled = True

    def run(self) -> None:  # noqa: D102
        try:
            req = urllib.request.Request(
                self.url,
                headers={
                    "User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36"
                },
            )
            ctx = ssl.create_default_context()
            ctx.check_hostname = False
            ctx.verify_mode = ssl.CERT_NONE
            with urllib.request.urlopen(req, timeout=30, context=ctx) as response:
                total_size = int(response.info().get("Content-Length") or 0)
                downloaded = 0

                with open(self.dest_path, "wb") as fh:
                    while True:
                        if self._is_cancelled:
                            break
                        chunk = response.read(8192)
                        if not chunk:
                            break
                        fh.write(chunk)
                        downloaded += len(chunk)
                        self.progress.emit(downloaded, total_size)

            if self._is_cancelled:
                # Clean up the partial file so we don't leave corrupt data.
                if os.path.exists(self.dest_path):
                    os.remove(self.dest_path)
                # Do NOT emit finished — caller interprets absence as cancellation.
            else:
                self.finished.emit(self.dest_path)

        except Exception as exc:  # noqa: BLE001
            self.error.emit(str(exc))


# ── DMG installation helper ───────────────────────────────────────────────────


def install_dmg(dmg_path: str) -> None:
    """Install ATBCmder from a downloaded DMG and relaunch the application.

    On macOS:
      1. Attaches the DMG with ``hdiutil attach``.
      2. Copies ``ATBCmder.app`` to ``/Applications/``.
      3. Detaches the DMG volume.
      4. Deletes the DMG file.
      5. Relaunches via :func:`os.execv`.

      If any subprocess step fails, falls back to ``open <dmg_path>``.

    On non-macOS platforms, opens the DMG with the system default handler via
    :func:`~PySide6.QtGui.QDesktopServices.openUrl`.

    Args:
        dmg_path: Absolute path to the downloaded ``.dmg`` file.
    """
    if sys.platform != "darwin":
        # On non-macOS we cannot mount a DMG — let the OS deal with it.
        from PySide6.QtCore import QUrl
        from PySide6.QtGui import QDesktopServices

        QDesktopServices.openUrl(QUrl.fromLocalFile(dmg_path))
        return

    try:
        import plistlib

        # Attach and parse plist to discover the mount point.
        raw = subprocess.check_output(
            ["hdiutil", "attach", "-nobrowse", "-plist", dmg_path],
            text=True,
        )
        plist_data = plistlib.loads(raw.encode("utf-8"))
        mount_point: str | None = None
        for entity in plist_data.get("system-entities", []):
            if "mount-point" in entity:
                mount_point = entity["mount-point"]
                break

        if not mount_point:
            raise RuntimeError("hdiutil attach succeeded but no mount-point found.")

        app_path = os.path.join(mount_point, "ATBCmder.app")
        if not os.path.exists(app_path):
            raise FileNotFoundError(
                f"ATBCmder.app not found in DMG at {mount_point!r}."
            )

        # Install — delete old bundle first to avoid partial overwrites.
        old_app = "/Applications/ATBCmder.app"
        if os.path.exists(old_app):
            subprocess.run(["rm", "-rf", old_app], check=True)
        subprocess.run(["cp", "-R", app_path, "/Applications/"], check=True)

        # Detach the volume.
        subprocess.run(["hdiutil", "detach", mount_point, "-quiet"], check=True)

        # Remove the downloaded DMG to reclaim disk space.
        os.remove(dmg_path)

        # Relaunch the newly installed application bundle and quit this process.
        subprocess.Popen(["open", "-a", "/Applications/ATBCmder.app"])
        from PySide6.QtWidgets import QApplication as _QApp
        app = _QApp.instance()
        if app:
            app.quit()
        else:
            sys.exit(0)

    except Exception:
        # Fallback: let macOS Finder open the DMG so the user can install manually.
        # This catches CalledProcessError, plistlib parse errors, OSError, etc.
        subprocess.run(["open", dmg_path])
