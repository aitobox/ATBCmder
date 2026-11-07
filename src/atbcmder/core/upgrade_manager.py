"""Upgrade manager core functionality for ATBCmder.

Provides version parsing and comparison utilities, as well as data structures
for application updates.
"""

from dataclasses import dataclass
import re

#: Anchored installer filename pattern (basename only, no path separators).
_DMG_NAME_RE = re.compile(r"ATBCmder[-_]?(\d+\.\d+\.\d+)[A-Za-z0-9._-]*\.dmg", re.IGNORECASE)


@dataclass
class VersionInfo:
    """Dataclass storing details about an available application version."""

    version: str
    download_url: str
    filename: str
    sha256_url: str | None = None


def parse_version_from_filename(filename: str) -> str | None:
    """Parse semver string (x.y.z) from an ATBCmder installer DMG filename.

    Example filenames:
        ATBCmder-1.2.3.dmg -> "1.2.3"
        ATBCmder_1.2.3_macOS.dmg -> "1.2.3"

    Returns:
        The extracted version string, or None if no match is found.
    """
    match = _DMG_NAME_RE.fullmatch(filename or "")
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

import hashlib
import json
import os
import plistlib
import shutil
import ssl
import subprocess
import sys
import urllib.error
import urllib.parse
import urllib.request

from PySide6.QtCore import QThread, Signal

from atbcmder.core.i18n import safe_tr, tr

#: Developer ID Team that signs official releases (``TEAM_ID`` in scripts/build_app_dmg.sh).
RELEASE_TEAM_ID = "WC7C59Q92T"
#: Hard upper bound for a downloaded installer image.
MAX_DOWNLOAD_BYTES = 1024 * 1024 * 1024
#: Upper bound for a ``.sha256`` sidecar file.
MAX_CHECKSUM_BYTES = 4096
#: Installed application bundle location.
APPLICATIONS_DIR = "/Applications"
APP_BUNDLE_NAME = "ATBCmder.app"

_USER_AGENT = "ATBCmderUpdater/1.0"
_SHA256_RE = re.compile(r"^\s*([0-9a-fA-F]{64})\b")


class UpgradeError(Exception):
    """Raised when an update cannot be downloaded, verified, or installed."""


def make_ssl_context() -> ssl.SSLContext:
    """Return a certificate-verifying TLS context (certifi bundle when available)."""
    try:
        import certifi

        return ssl.create_default_context(cafile=certifi.where())
    except (ImportError, OSError):
        return ssl.create_default_context()


def _require_https(url: str) -> None:
    if urllib.parse.urlparse(url).scheme.lower() != "https":
        raise UpgradeError(safe_tr("Refusing to download update over an insecure connection: %s", url))


def sanitize_dmg_filename(name: str) -> str | None:
    """Return the basename of *name* if it is a well-formed installer name, else ``None``."""
    base = name.replace("\\", "/").rsplit("/", 1)[-1]
    if not _DMG_NAME_RE.fullmatch(base):
        return None
    return base


def _alist_raw_url(origin: str, share_path: str, item: dict, name: str) -> str:
    raw_url = item.get("raw_url")
    if raw_url:
        return raw_url
    share_sub = share_path[3:] if share_path.startswith("/@s") else share_path
    return f"{origin}/sd{share_sub.rstrip('/')}/{urllib.parse.quote(name)}"


def _pick_latest(candidates: list[VersionInfo]) -> VersionInfo | None:
    latest: VersionInfo | None = None
    for info in candidates:
        if latest is None or compare_versions(info.version, latest.version) > 0:
            latest = info
    return latest


def _fetch_alist(origin: str, path: str, timeout: int, ctx: ssl.SSLContext) -> VersionInfo | None:
    payload = {"path": path, "password": "", "page": 1, "per_page": 0, "refresh": True}
    req = urllib.request.Request(
        f"{origin}/api/fs/list",
        data=json.dumps(payload).encode("utf-8"),
        headers={"User-Agent": _USER_AGENT, "Content-Type": "application/json"},
    )
    with urllib.request.urlopen(req, timeout=timeout, context=ctx) as resp:
        data = json.loads(resp.read().decode("utf-8"))
    if data.get("code") != 200 or not isinstance(data.get("data"), dict):
        return None
    items = [i for i in data["data"].get("content") or [] if isinstance(i, dict) and not i.get("is_dir")]
    sums = {
        i.get("name", "")[: -len(".sha256")]: _alist_raw_url(origin, path, i, i.get("name", ""))
        for i in items
        if str(i.get("name", "")).lower().endswith(".sha256")
    }
    candidates = []
    for item in items:
        name = sanitize_dmg_filename(str(item.get("name", "")))
        ver = parse_version_from_filename(name) if name else None
        if name and ver:
            candidates.append(VersionInfo(ver, _alist_raw_url(origin, path, item, name), name, sums.get(name)))
    return _pick_latest(candidates)


def fetch_latest_version(url: str, timeout: int = 10) -> "VersionInfo | None":
    """Fetch the latest ATBCmder release by querying AList API or scraping HTML for `.dmg` links.

    TLS certificates are always verified.

    Args:
        url:     Page or API URL to check (e.g. AList share URL, GitHub releases page).
        timeout: HTTP request timeout in seconds.

    Returns:
        A :class:`VersionInfo` for the highest-versioned `.dmg` found, or
        ``None`` if no parseable DMG link is present on the page.

    Raises:
        Exception: Propagated on any network or I/O error so callers can handle.
    """
    ctx = make_ssl_context()
    parsed = urllib.parse.urlparse(url)
    origin = f"{parsed.scheme}://{parsed.netloc}" if parsed.netloc else ""
    path = parsed.path or "/"

    # 1. AList/OpenList share URL (e.g. /@s/...): try the fs/list API first.
    if origin and ("/@s/" in path or path.startswith("/@s")):
        try:
            info = _fetch_alist(origin, path, timeout, ctx)
            if info:
                return info
        except (urllib.error.URLError, OSError, ValueError):
            pass  # Fall back to HTML scraping.

    # 2. Standard HTML scraping (GitHub Releases page, Nginx directory listing).
    req = urllib.request.Request(url, headers={"User-Agent": _USER_AGENT})
    with urllib.request.urlopen(req, timeout=timeout, context=ctx) as response:
        html = response.read().decode("utf-8", errors="replace")

    hrefs = re.findall(r'href="([^"]+)"', html)
    sums: dict[str, str] = {}
    for link in hrefs:
        if link.lower().endswith(".dmg.sha256"):
            base = urllib.parse.unquote(link.split("?", 1)[0]).rsplit("/", 1)[-1]
            sums[base[: -len(".sha256")]] = urllib.parse.urljoin(url, link)
    candidates = []
    for link in hrefs:
        if not link.lower().endswith(".dmg"):
            continue
        name = sanitize_dmg_filename(urllib.parse.unquote(link))
        ver = parse_version_from_filename(name) if name else None
        if name and ver:
            candidates.append(VersionInfo(ver, urllib.parse.urljoin(url, link), name, sums.get(name)))
    return _pick_latest(candidates)


def fetch_expected_sha256(url: str, timeout: int = 30) -> str:
    """Download a ``.sha256`` sidecar over verified TLS and return the lowercase digest."""
    _require_https(url)
    req = urllib.request.Request(url, headers={"User-Agent": _USER_AGENT})
    with urllib.request.urlopen(req, timeout=timeout, context=make_ssl_context()) as resp:
        text = resp.read(MAX_CHECKSUM_BYTES + 1)
    if len(text) > MAX_CHECKSUM_BYTES:
        raise UpgradeError(tr("The update checksum file is invalid."))
    match = _SHA256_RE.match(text.decode("ascii", errors="replace"))
    if not match:
        raise UpgradeError(tr("The update checksum file is invalid."))
    return match.group(1).lower()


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
    """Background thread that downloads and integrity-checks an installer image.

    Data is streamed to ``<dest>.part`` and moved into place only after the size
    and (when published) SHA-256 checks pass.

    Signals:
        progress: ``(downloaded_bytes, total_bytes)`` emitted after each chunk.
                  *total_bytes* is 0 when the server omits Content-Length.
        finished: Emitted with *dest_path* when the download completes.
        error:    Emitted with a human-readable message on failure.
    """

    progress = Signal(object, object)  # downloaded, total (object avoids int32 overflow)
    finished = Signal(str)  # dest_path
    error = Signal(str)

    def __init__(self, url: str, dest_path: str, sha256_url: str | None = None) -> None:
        super().__init__()
        self.url = url
        self.dest_path = dest_path
        self.sha256_url = sha256_url
        self._is_cancelled = False

    def cancel(self) -> None:
        """Request cancellation.  The download loop checks this flag per chunk."""
        self._is_cancelled = True

    def _download(self, part_path: str) -> str | None:
        """Stream the file to *part_path*; return its SHA-256, or ``None`` if cancelled."""
        _require_https(self.url)
        req = urllib.request.Request(self.url, headers={"User-Agent": _USER_AGENT})
        digest = hashlib.sha256()
        with urllib.request.urlopen(req, timeout=30, context=make_ssl_context()) as response:
            try:
                total_size = int(response.info().get("Content-Length") or 0)
            except ValueError:
                total_size = 0
            if total_size > MAX_DOWNLOAD_BYTES:
                raise UpgradeError(tr("The update is larger than the allowed maximum size."))
            downloaded = 0
            with open(part_path, "wb") as fh:
                while True:
                    if self._is_cancelled:
                        return None
                    chunk = response.read(64 * 1024)
                    if not chunk:
                        break
                    downloaded += len(chunk)
                    if downloaded > MAX_DOWNLOAD_BYTES or (total_size and downloaded > total_size):
                        raise UpgradeError(tr("The update is larger than the allowed maximum size."))
                    fh.write(chunk)
                    digest.update(chunk)
                    self.progress.emit(downloaded, total_size)
        if total_size and downloaded != total_size:
            raise UpgradeError(tr("The download was incomplete. Please try again."))
        if downloaded == 0:
            raise UpgradeError(tr("The download was incomplete. Please try again."))
        return digest.hexdigest()

    def run(self) -> None:  # noqa: D102
        part_path = self.dest_path + ".part"
        try:
            actual = self._download(part_path)
            if actual is None:
                # Cancelled: do NOT emit finished — caller interprets absence as cancellation.
                _remove_quietly(part_path)
                return
            if self.sha256_url:
                expected = fetch_expected_sha256(self.sha256_url)
                if actual != expected:
                    raise UpgradeError(
                        tr("The downloaded update is corrupted or has been tampered with (checksum mismatch).")
                    )
            os.replace(part_path, self.dest_path)
            self.finished.emit(self.dest_path)
        except Exception as exc:  # noqa: BLE001
            _remove_quietly(part_path)
            self.error.emit(str(exc))


class InstallWorker(QThread):
    """Run :func:`install_dmg` off the UI thread.

    Signals:
        installed: Emitted with ``True`` when installed, ``False`` when the image
                   was only handed to the system for manual installation.
        error:     Emitted with a human-readable message on failure.
    """

    installed = Signal(bool)
    error = Signal(str)

    def __init__(self, dmg_path: str) -> None:
        super().__init__()
        self.dmg_path = dmg_path

    def run(self) -> None:  # noqa: D102
        try:
            self.installed.emit(install_dmg(self.dmg_path))
        except Exception as exc:  # noqa: BLE001
            self.error.emit(str(exc))


# ── DMG installation helper ───────────────────────────────────────────────────


def _remove_quietly(path: str) -> None:
    try:
        if os.path.isdir(path) and not os.path.islink(path):
            shutil.rmtree(path)
        elif os.path.lexists(path):
            os.remove(path)
    except OSError:
        pass


def _run(cmd: list[str]) -> subprocess.CompletedProcess:
    return subprocess.run(cmd, capture_output=True, text=True, timeout=600)


def _expected_team_id() -> str:
    try:
        from atbcmder.core.config import Config

        value = Config().get("upgrade", "team_id", default="")
    except Exception:  # noqa: BLE001 - config is optional here
        value = ""
    return str(value or RELEASE_TEAM_ID).strip()


def verify_app_bundle(app_path: str, team_id: str | None = None) -> None:
    """Verify the code signature, Gatekeeper assessment and Team ID of *app_path*.

    Raises:
        UpgradeError: if any check fails.
    """
    expected = team_id or _expected_team_id()
    sig = _run(["codesign", "--verify", "--deep", "--strict", app_path])
    if sig.returncode != 0:
        raise UpgradeError(
            tr("The update is not correctly signed and was not installed.") + f"\n{sig.stderr.strip()}"
        )
    gate = _run(["spctl", "--assess", "--type", "execute", app_path])
    if gate.returncode != 0:
        raise UpgradeError(
            tr("The update was rejected by macOS Gatekeeper and was not installed.") + f"\n{gate.stderr.strip()}"
        )
    info = _run(["codesign", "-dv", "--verbose=2", app_path])
    found = ""
    for line in (info.stderr or "").splitlines() + (info.stdout or "").splitlines():
        if line.startswith("TeamIdentifier="):
            found = line.split("=", 1)[1].strip()
            break
    if found != expected:
        raise UpgradeError(
            safe_tr("The update is signed by an unexpected developer (%s) and was not installed.", found or "-")
        )


def _attach(dmg_path: str) -> str:
    res = _run(["hdiutil", "attach", "-readonly", "-nobrowse", "-noautoopen", "-plist", dmg_path])
    if res.returncode != 0:
        raise UpgradeError(tr("Could not open the update disk image.") + f"\n{res.stderr.strip()}")
    try:
        plist_data = plistlib.loads(res.stdout.encode("utf-8"))
    except (plistlib.InvalidFileException, ValueError) as exc:
        raise UpgradeError(tr("Could not open the update disk image.")) from exc
    for entity in plist_data.get("system-entities", []):
        if entity.get("mount-point"):
            return entity["mount-point"]
    raise UpgradeError(tr("Could not open the update disk image."))


def _detach(mount_point: str) -> None:
    if _run(["hdiutil", "detach", mount_point, "-quiet"]).returncode != 0:
        _run(["hdiutil", "detach", mount_point, "-force", "-quiet"])


def _swap_into_place(src_app: str, apps_dir: str) -> None:
    """Copy *src_app* next to the target, then atomically swap it in (rolling back on failure)."""
    target = os.path.join(apps_dir, APP_BUNDLE_NAME)
    staging = os.path.join(apps_dir, f".{APP_BUNDLE_NAME}.new-{os.getpid()}")
    backup = os.path.join(apps_dir, f".{APP_BUNDLE_NAME}.old-{os.getpid()}")
    _remove_quietly(staging)
    copy = _run(["ditto", src_app, staging])
    if copy.returncode != 0:
        _remove_quietly(staging)
        raise UpgradeError(
            safe_tr("Could not copy the update into %s.", apps_dir) + f"\n{copy.stderr.strip()}"
        )
    had_old = os.path.lexists(target)
    try:
        if had_old:
            _remove_quietly(backup)
            os.rename(target, backup)
        os.rename(staging, target)
    except OSError as exc:
        if had_old and not os.path.lexists(target) and os.path.lexists(backup):
            os.rename(backup, target)
        _remove_quietly(staging)
        raise UpgradeError(safe_tr("Could not replace the installed application: %s", exc.strerror)) from exc
    _remove_quietly(backup)


def install_dmg(dmg_path: str, apps_dir: str = APPLICATIONS_DIR) -> bool:
    """Install ATBCmder from a downloaded DMG.

    On macOS the image is attached read-only, the bundle's signature and Team ID
    are verified, the bundle is copied beside the installed app and swapped in
    atomically, the image is always detached, and the DMG is deleted on success.

    On other platforms the DMG is handed to the system default handler.

    Returns:
        ``True`` if the update was installed, ``False`` if it was only opened
        for manual installation.

    Raises:
        UpgradeError: if any step fails; the installed app is left untouched.
    """
    if sys.platform != "darwin":
        from PySide6.QtCore import QUrl
        from PySide6.QtGui import QDesktopServices

        QDesktopServices.openUrl(QUrl.fromLocalFile(dmg_path))
        return False

    if not os.path.isfile(dmg_path):
        raise UpgradeError(safe_tr("The downloaded update file is missing: %s", dmg_path))
    try:
        mount_point = _attach(dmg_path)
    except (OSError, subprocess.SubprocessError) as exc:
        raise UpgradeError(tr("Could not open the update disk image.") + f"\n{exc}") from exc
    try:
        app_path = os.path.join(mount_point, APP_BUNDLE_NAME)
        if not os.path.isdir(app_path):
            raise UpgradeError(tr("ATBCmder.app was not found in the update disk image."))
        verify_app_bundle(app_path)
        _swap_into_place(app_path, apps_dir)
    except (OSError, subprocess.SubprocessError) as exc:
        raise UpgradeError(safe_tr("Installing the update failed: %s", exc)) from exc
    finally:
        try:
            _detach(mount_point)
        except (OSError, subprocess.SubprocessError):
            pass
    _remove_quietly(dmg_path)
    return True
