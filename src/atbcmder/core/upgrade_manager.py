"""Upgrade manager core functionality for ATBCmder.

Provides version parsing and comparison utilities, as well as data structures
for application updates.
"""

import re
from dataclasses import dataclass

#: Anchored installer filename pattern (basename only, no path separators).
_DMG_NAME_RE = re.compile(r"ATBCmder[-_]?(\d+\.\d+\.\d+)[A-Za-z0-9._-]*\.dmg", re.IGNORECASE)


@dataclass
class VersionInfo:
    """Dataclass storing details about an available application version."""

    version: str
    download_url: str
    filename: str
    sha256_url: str | None = None
    sig_url: str | None = None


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
    parts1 = [int(x) for x in v1.split(".") if x.isdecimal()]
    parts2 = [int(x) for x in v2.split(".") if x.isdecimal()]

    length = max(len(parts1), len(parts2))
    parts1.extend([0] * (length - len(parts1)))
    parts2.extend([0] * (length - len(parts2)))

    for p1, p2 in zip(parts1, parts2, strict=True):
        if p1 > p2:
            return 1
        if p1 < p2:
            return -1
    return 0


# ── Network helpers ──────────────────────────────────────────────────────────

import hashlib
import json
import os
from pathlib import Path
import platform
import plistlib
import posixpath
import shutil
import ssl
import subprocess
import sys
import tarfile
import tempfile
from typing import Callable, Mapping
import urllib.error
import urllib.parse
import urllib.request

from PySide6.QtCore import QThread, Signal

from atbcmder.core import update_signing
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

# ── Linux release artifacts ───────────────────────────────────────────────────

#: How a Linux copy was installed, read from the ``install_source`` file the packages ship.
LINUX_INSTALL_SOURCES = ("appimage", "tarball", "deb", "rpm", "aur", "unknown")
#: Install sources whose files ATBCmder may replace itself; the rest are updated by the system.
LINUX_SELF_UPDATE_SOURCES = ("appimage", "tarball")
INSTALL_SOURCE_FILE = "install_source"
#: The bundle's executable (see scripts/linux/build_nuitka_linux.sh).
LINUX_EXECUTABLE_NAME = "ATBCmder"
#: Release artifacts per Linux CPU architecture. x86_64 and arm64 tarballs share one download
#: directory, so each architecture must only ever match its own files; arm64 ships a tarball only.
_LINUX_ARTIFACT_RES_BY_ARCH: dict[str, dict[str, re.Pattern[str]]] = {
    "x86_64": {
        "appimage": re.compile(r"ATBCmder-(\d+\.\d+\.\d+)-x86_64\.AppImage"),
        "tarball": re.compile(r"ATBCmder-(\d+\.\d+\.\d+)-linux-x86_64\.tar\.gz"),
        "deb": re.compile(r"atbcmder_(\d+\.\d+\.\d+)_amd64\.deb"),
        "rpm": re.compile(r"atbcmder-(\d+\.\d+\.\d+)-\d+\.x86_64\.rpm"),
    },
    "arm64": {
        "tarball": re.compile(r"ATBCmder-(\d+\.\d+\.\d+)-linux-arm64\.tar\.gz"),
    },
}
_LINUX_ARCH_ALIASES = {"x86_64": "x86_64", "amd64": "x86_64", "aarch64": "arm64", "arm64": "arm64"}
# Which artifacts announce a new version to each install source. AUR packages are built from the
# tarball; an unknown install hears about any Linux release.
_LINUX_SOURCE_ARTIFACTS = {
    "appimage": ("appimage",),
    "tarball": ("tarball",),
    "deb": ("deb",),
    "rpm": ("rpm",),
    "aur": ("tarball",),
    "unknown": ("appimage", "tarball", "deb", "rpm"),
}
_SHA256_RE = re.compile(r"^\s*([0-9a-fA-F]{64})\b")


class UpgradeError(Exception):
    """Raised when an update cannot be downloaded, verified, or installed."""


class UpdateVerificationError(UpgradeError):
    """A Linux update's signature or checksum did not verify; it may have been tampered with."""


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


def detect_linux_install_source(*, env: Mapping[str, str] | None = None, exe_path: Path | None = None) -> str:
    """Return how this Linux copy was installed: one of :data:`LINUX_INSTALL_SOURCES`.

    Reads the ``install_source`` file next to the executable; falls back to ``"appimage"`` when
    running from an AppImage (``$APPIMAGE`` is set) and to ``"unknown"`` otherwise.
    """
    env = os.environ if env is None else env
    exe = exe_path or Path(sys.executable)
    try:
        value = (exe.resolve().parent / INSTALL_SOURCE_FILE).read_text(encoding="utf-8").strip().lower()
    except (OSError, UnicodeDecodeError):
        value = ""
    if value in LINUX_INSTALL_SOURCES and value != "unknown":
        return value
    if env.get("APPIMAGE"):
        return "appimage"
    return "unknown"


def linux_update_target(
    install_source: str, *, env: Mapping[str, str] | None = None, exe_path: Path | None = None
) -> str | None:
    """Return the AppImage file or install directory a self-update would replace, if any."""
    env = os.environ if env is None else env
    if install_source == "appimage":
        appimage = env.get("APPIMAGE", "")
        return appimage if appimage and os.path.isfile(appimage) else None
    if install_source == "tarball":
        return str((exe_path or Path(sys.executable)).resolve().parent)
    return None


def can_self_update_linux(
    install_source: str,
    *,
    env: Mapping[str, str] | None = None,
    exe_path: Path | None = None,
    public_key_hex: str | None = None,
) -> bool:
    """Return whether this copy can download and install an update by itself.

    Needs an AppImage or tarball install whose location is writable and a configured release
    signing key; package-manager installs (deb, rpm, aur) are only told about new versions.
    """
    if install_source not in LINUX_SELF_UPDATE_SOURCES:
        return False
    key = update_signing.LINUX_UPDATE_PUBLIC_KEY_HEX if public_key_hex is None else public_key_hex
    if not update_signing.signing_configured(key):
        return False
    target = linux_update_target(install_source, env=env, exe_path=exe_path)
    if not target:
        return False
    return os.access(os.path.dirname(os.path.abspath(target)), os.W_OK)


def can_auto_install_linux(
    info: VersionInfo,
    install_source: str,
    *,
    env: Mapping[str, str] | None = None,
    exe_path: Path | None = None,
    public_key_hex: str | None = None,
) -> bool:
    """Return whether the release *info* can be downloaded and installed by this Linux copy.

    The release must publish a ``.sig`` sidecar and :func:`can_self_update_linux` must hold;
    otherwise the update dialog only tells the user about the new version.
    """
    return bool(info.sig_url) and can_self_update_linux(
        install_source, env=env, exe_path=exe_path, public_key_hex=public_key_hex
    )


def normalize_linux_arch(machine: str | None = None) -> str:
    """Return ``"x86_64"`` or ``"arm64"`` for a CPU name, detecting this machine's when omitted.

    ``amd64`` maps to ``x86_64`` and ``aarch64`` to ``arm64``; any other name comes back
    lowercased, which matches no release artifact.
    """
    raw = (platform.machine() if machine is None else machine).strip().lower()
    return _LINUX_ARCH_ALIASES.get(raw, raw)


def sanitize_linux_artifact_filename(name: str) -> str | None:
    """Return the bare file name if it is a Linux release artifact of any architecture, else ``None``."""
    base = (name or "").replace("\\", "/").rsplit("/", 1)[-1]
    for patterns in _LINUX_ARTIFACT_RES_BY_ARCH.values():
        if any(pattern.fullmatch(base) for pattern in patterns.values()):
            return base
    return None


def _artifact_matcher(
    platform_name: str | None, install_source: str | None, arch: str | None = None
) -> Callable[[str], str | None]:
    """Return a function mapping a file name to its release version for this platform, or None.

    On Linux only the artifacts of ``arch`` (this machine's architecture when omitted) count.
    """
    if not (platform_name or "").startswith("linux"):
        def match_dmg(name: str) -> str | None:
            base = sanitize_dmg_filename(name)
            return parse_version_from_filename(base) if base else None

        return match_dmg
    arch_patterns = _LINUX_ARTIFACT_RES_BY_ARCH.get(normalize_linux_arch(arch), {})
    kinds = _LINUX_SOURCE_ARTIFACTS.get(install_source or "unknown", _LINUX_SOURCE_ARTIFACTS["unknown"])
    patterns = [arch_patterns[kind] for kind in kinds if kind in arch_patterns]

    def match_linux(name: str) -> str | None:
        base = name.replace("\\", "/").rsplit("/", 1)[-1]
        for pattern in patterns:
            found = pattern.fullmatch(base)
            if found:
                return found.group(1)
        return None

    return match_linux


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


def _fetch_alist(
    origin: str, path: str, timeout: int, ctx: ssl.SSLContext, match: Callable[[str], str | None]
) -> VersionInfo | None:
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
    sidecars: dict[str, dict[str, str]] = {".sha256": {}, ".sig": {}}
    for item in items:
        name = str(item.get("name", ""))
        for suffix, found in sidecars.items():
            if name.lower().endswith(suffix):
                found[name[: -len(suffix)]] = _alist_raw_url(origin, path, item, name)
    candidates = []
    for item in items:
        name = str(item.get("name", "")).replace("\\", "/").rsplit("/", 1)[-1]
        ver = match(name)
        if ver:
            candidates.append(VersionInfo(
                ver, _alist_raw_url(origin, path, item, name), name,
                sidecars[".sha256"].get(name), sidecars[".sig"].get(name),
            ))
    return _pick_latest(candidates)


def fetch_latest_version(
    url: str,
    timeout: int = 10,
    *,
    platform_name: str | None = None,
    install_source: str | None = None,
    arch: str | None = None,
) -> "VersionInfo | None":
    """Fetch the latest ATBCmder release by querying AList API or scraping HTML for installer links.

    macOS and Linux releases share one download directory. Without ``platform_name`` (and on
    macOS) only ``.dmg`` installers count. With a Linux ``platform_name`` only the Linux artifacts
    that suit ``install_source`` count (see :func:`detect_linux_install_source`) and were built
    for ``arch`` (see :func:`normalize_linux_arch`), together with their ``.sha256`` and ``.sig``
    sidecars, so an arm64 copy never picks an x86_64 file and vice versa. TLS certificates are
    always verified.

    Args:
        url:            Page or API URL to check (e.g. AList share URL, GitHub releases page).
        timeout:        HTTP request timeout in seconds.
        platform_name:  ``sys.platform`` of the running copy; ``None`` means macOS.
        install_source: Linux install source; detected when omitted on Linux.
        arch:           Linux CPU architecture (``x86_64``, ``amd64``, ``aarch64`` or ``arm64``);
                        detected from :func:`platform.machine` when omitted on Linux.

    Returns:
        A :class:`VersionInfo` for the highest-versioned matching file, or ``None`` if the page
        lists none.

    Raises:
        Exception: Propagated on any network or I/O error so callers can handle.
    """
    if (platform_name or "").startswith("linux") and install_source is None:
        install_source = detect_linux_install_source()
    match = _artifact_matcher(platform_name, install_source, arch)
    ctx = make_ssl_context()
    parsed = urllib.parse.urlparse(url)
    origin = f"{parsed.scheme}://{parsed.netloc}" if parsed.netloc else ""
    path = parsed.path or "/"

    # 1. AList/OpenList share URL (e.g. /@s/...): try the fs/list API first.
    if origin and ("/@s/" in path or path.startswith("/@s")):
        try:
            info = _fetch_alist(origin, path, timeout, ctx, match)
            if info:
                return info
        except (urllib.error.URLError, OSError, ValueError):
            pass  # Fall back to HTML scraping.

    # 2. Standard HTML scraping (GitHub Releases page, Nginx directory listing).
    req = urllib.request.Request(url, headers={"User-Agent": _USER_AGENT})
    with urllib.request.urlopen(req, timeout=timeout, context=ctx) as response:
        html = response.read().decode("utf-8", errors="replace")

    hrefs = re.findall(r'href="([^"]+)"', html)
    sidecars: dict[str, dict[str, str]] = {".sha256": {}, ".sig": {}}
    for link in hrefs:
        base = urllib.parse.unquote(link.split("?", 1)[0]).rsplit("/", 1)[-1]
        for suffix, found in sidecars.items():
            if base.lower().endswith(suffix):
                found[base[: -len(suffix)]] = urllib.parse.urljoin(url, link)
    candidates = []
    for link in hrefs:
        name = urllib.parse.unquote(link).replace("\\", "/").rsplit("/", 1)[-1]
        ver = match(name)
        if ver:
            candidates.append(VersionInfo(
                ver, urllib.parse.urljoin(url, link), name,
                sidecars[".sha256"].get(name), sidecars[".sig"].get(name),
            ))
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


def fetch_signature(sig_url: str, timeout: int = 30) -> bytes:
    """Download a detached ``.sig`` sidecar over verified TLS and return its bytes."""
    _require_https(sig_url)
    req = urllib.request.Request(sig_url, headers={"User-Agent": _USER_AGENT})
    with urllib.request.urlopen(req, timeout=timeout, context=make_ssl_context()) as resp:
        data = resp.read(MAX_CHECKSUM_BYTES + 1)
    if not data or len(data) > MAX_CHECKSUM_BYTES:
        raise UpgradeError(tr("The update's signature could not be verified."))
    return data


# ── Qt workers ───────────────────────────────────────────────────────────────


class FetchWorker(QThread):
    """Background thread that checks for a newer ATBCmder release.

    Signals:
        result_ready: Emitted with a :class:`VersionInfo` (or ``None``) on success.
        error:        Emitted with a human-readable error message on failure.
    """

    result_ready = Signal(object)  # VersionInfo | None
    error = Signal(str)

    def __init__(self, url: str, *, platform_name: str | None = None, install_source: str | None = None) -> None:
        super().__init__()
        self.url = url
        self.platform_name = sys.platform if platform_name is None else platform_name
        self.install_source = install_source

    def run(self) -> None:
        try:
            info = fetch_latest_version(
                self.url, platform_name=self.platform_name, install_source=self.install_source
            )
            self.result_ready.emit(info)
        except Exception as exc:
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

    When *sig_url* is given (Linux releases), the detached Ed25519 signature is fetched as well
    and saved next to the download as ``<dest>.sig`` for :class:`InstallWorker` to verify.
    """

    progress = Signal(object, object)  # downloaded, total (object avoids int32 overflow)
    finished = Signal(str)  # dest_path
    error = Signal(str)

    def __init__(
        self, url: str, dest_path: str, sha256_url: str | None = None, sig_url: str | None = None
    ) -> None:
        super().__init__()
        self.url = url
        self.dest_path = dest_path
        self.sha256_url = sha256_url
        self.sig_url = sig_url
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

    def run(self) -> None:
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
            if self.sig_url:
                signature = fetch_signature(self.sig_url)
                with open(self.dest_path + ".sig", "wb") as fh:
                    fh.write(signature)
            os.replace(part_path, self.dest_path)
            self.finished.emit(self.dest_path)
        except Exception as exc:
            _remove_quietly(part_path)
            if self.sig_url:
                _remove_quietly(self.dest_path + ".sig")
            self.error.emit(str(exc))


class InstallWorker(QThread):
    """Install a downloaded update off the UI thread.

    On macOS this runs :func:`install_dmg`. On Linux it runs :func:`install_linux_appimage` or
    :func:`install_linux_tarball` for the copy's install source, verifying the Ed25519 signature
    saved next to the download (``<path>.sig``) unless *sig_data* is given.

    Signals:
        installed: Emitted with ``True`` when installed, ``False`` when the image
                   was only handed to the system for manual installation.
        error:     Emitted with a human-readable message on failure.
        verification_failed: Emitted instead of *error* when a Linux update's signature or
                   checksum does not verify, so the dialog can warn about tampering.
    """

    installed = Signal(bool)
    error = Signal(str)
    verification_failed = Signal(str)

    def __init__(
        self,
        dmg_path: str,
        *,
        platform_name: str | None = None,
        install_source: str | None = None,
        sig_data: bytes | None = None,
        expected_filename: str | None = None,
        target: str | None = None,
    ) -> None:
        super().__init__()
        self.dmg_path = dmg_path
        self.platform_name = sys.platform if platform_name is None else platform_name
        self.install_source = install_source
        self.sig_data = sig_data
        self.expected_filename = expected_filename
        self.target = target

    def _install(self) -> bool:
        if not self.platform_name.startswith("linux"):
            return install_dmg(self.dmg_path)
        source = self.install_source or detect_linux_install_source()
        target = self.target or linux_update_target(source)
        if source not in LINUX_SELF_UPDATE_SOURCES or not target:
            raise UpgradeError(tr("This update cannot be installed automatically on this system."))
        sig_data = self.sig_data
        if sig_data is None:
            try:
                with open(self.dmg_path + ".sig", "rb") as fh:
                    sig_data = fh.read(MAX_CHECKSUM_BYTES + 1)
            except OSError as exc:
                raise UpdateVerificationError(tr("The update's signature could not be verified.")) from exc
        filename = self.expected_filename or os.path.basename(self.dmg_path)
        if source == "appimage":
            return install_linux_appimage(self.dmg_path, target, sig_data, filename)
        return install_linux_tarball(self.dmg_path, target, sig_data, filename)

    def run(self) -> None:
        try:
            self.installed.emit(self._install())
        except UpdateVerificationError as exc:
            self.verification_failed.emit(str(exc))
        except Exception as exc:
            self.error.emit(str(exc))


# ── Linux installation helpers ────────────────────────────────────────────────


def _verify_linux_download(
    downloaded: str, sig_data: bytes, expected_filename: str, public_key_hex: str | None
) -> str:
    """Check the download's Ed25519 signature and return its SHA-256, or raise UpgradeError."""
    key = update_signing.LINUX_UPDATE_PUBLIC_KEY_HEX if public_key_hex is None else public_key_hex
    try:
        return update_signing.verify_artifact_signature(
            downloaded, sig_data, expected_filename=expected_filename, public_key_hex=key
        )
    except (update_signing.SignatureVerificationError, ValueError, OSError) as exc:
        raise UpdateVerificationError(tr("The update's signature could not be verified.")) from exc


def install_linux_appimage(
    downloaded: str,
    target: str,
    sig_data: bytes,
    expected_filename: str,
    *,
    public_key_hex: str | None = None,
) -> bool:
    """Replace the running AppImage *target* with the verified *downloaded* AppImage.

    The new file is copied next to *target*, checked again, made executable and moved over
    *target* in one rename, so a failure leaves the old AppImage untouched.
    """
    expected_sha = _verify_linux_download(downloaded, sig_data, expected_filename, public_key_hex)
    target_dir = os.path.dirname(os.path.abspath(target))
    if not os.access(target_dir, os.W_OK):
        raise UpgradeError(tr("The update location is not writable."))
    part = os.path.join(target_dir, f".{os.path.basename(target)}.update.part")
    try:
        shutil.copyfile(downloaded, part)
        if update_signing.compute_file_sha256(part) != expected_sha:
            raise UpdateVerificationError(
                tr("The downloaded update is corrupted or has been tampered with (checksum mismatch).")
            )
        os.chmod(part, 0o755)
        os.replace(part, target)
    except OSError as exc:
        _remove_quietly(part)
        raise UpgradeError(tr("The update location is not writable.")) from exc
    except BaseException:
        _remove_quietly(part)
        raise
    return True


def _tarball_root_name(expected_filename: str) -> str:
    suffix = ".tar.gz"
    if not expected_filename.endswith(suffix):
        raise UpgradeError(tr("The update archive is not valid."))
    return expected_filename[: -len(suffix)]


def _check_tar_members(members: list[tarfile.TarInfo], root: str) -> None:
    """Reject archives that would write outside *root* or hold anything but files and folders."""
    if not members:
        raise UpgradeError(tr("The update archive is not valid."))
    for member in members:
        name = member.name
        parts = [part for part in name.split("/") if part not in ("", ".")]
        if name.startswith("/") or ".." in parts or not parts or parts[0] != root:
            raise UpgradeError(tr("The update archive is not valid."))
        if member.issym() or member.islnk():
            link = member.linkname
            joined = posixpath.join(posixpath.dirname(name), link) if member.issym() else link
            resolved = posixpath.normpath(joined).split("/")
            if link.startswith("/") or resolved[0] != root:
                raise UpgradeError(tr("The update archive is not valid."))
        elif not (member.isfile() or member.isdir()):
            raise UpgradeError(tr("The update archive is not valid."))


def install_linux_tarball(
    downloaded: str,
    install_dir: str,
    sig_data: bytes,
    expected_filename: str,
    *,
    public_key_hex: str | None = None,
) -> bool:
    """Replace the tarball install at *install_dir* with the verified *downloaded* tarball.

    The archive is checked member by member, unpacked into a staging folder next to
    *install_dir* and swapped in with renames; the old install is restored if the swap fails.
    """
    root = _tarball_root_name(expected_filename)
    install_dir = os.path.abspath(install_dir)
    parent = os.path.dirname(install_dir)
    if not os.access(parent, os.W_OK) or not os.access(install_dir, os.W_OK):
        raise UpgradeError(tr("The update location is not writable."))
    try:
        staging = tempfile.mkdtemp(prefix=".atbcmder-update-", dir=parent)
    except OSError as exc:
        raise UpgradeError(tr("The update location is not writable.")) from exc
    backup = f"{install_dir}.update-backup"
    try:
        # Verify a private copy and unpack that same copy, so the archive cannot change between
        # the signature check and extraction.
        verified = os.path.join(staging, ".download.tar.gz")
        try:
            shutil.copyfile(downloaded, verified)
        except OSError as exc:
            raise UpgradeError(tr("The update location is not writable.")) from exc
        _verify_linux_download(verified, sig_data, expected_filename, public_key_hex)
        try:
            with tarfile.open(verified, "r:gz") as archive:
                members = archive.getmembers()
                _check_tar_members(members, root)
                archive.extractall(staging, members=members, filter="data")
        except (tarfile.TarError, OSError, EOFError) as exc:
            raise UpgradeError(tr("The update archive is not valid.")) from exc
        new_root = os.path.join(staging, root)
        executable = os.path.join(new_root, LINUX_EXECUTABLE_NAME)
        if not os.path.isfile(executable) or not os.access(executable, os.X_OK):
            raise UpgradeError(tr("The update archive is not valid."))
        marker = os.path.join(install_dir, INSTALL_SOURCE_FILE)
        if os.path.isfile(marker) and not os.path.exists(os.path.join(new_root, INSTALL_SOURCE_FILE)):
            shutil.copy2(marker, os.path.join(new_root, INSTALL_SOURCE_FILE))
        _remove_quietly(backup)
        try:
            os.rename(install_dir, backup)
        except OSError as exc:
            raise UpgradeError(tr("The update location is not writable.")) from exc
        try:
            os.rename(new_root, install_dir)
        except OSError as exc:
            os.rename(backup, install_dir)
            raise UpgradeError(tr("The update location is not writable.")) from exc
        _remove_quietly(backup)
    finally:
        _remove_quietly(staging)
    return True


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
    except Exception:  # config is optional here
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
