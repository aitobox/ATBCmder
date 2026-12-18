"""Upgrade manager core functionality for ATBCmder.

Provides version parsing and comparison utilities, dual-source release discovery
(GitHub Releases ``latest.json`` primary with self-hosted CDN fallback),
download/integrity verification, and platform installers for macOS DMG and Linux.
"""

import logging
import re
from dataclasses import dataclass

logger = logging.getLogger(__name__)

#: Anchored installer filename pattern (basename only, no path separators).
_DMG_NAME_RE = re.compile(r"ATBCmder[-_]?(\d+\.\d+\.\d+)[A-Za-z0-9._-]*\.dmg", re.IGNORECASE)
_DMG_ARCH_TOKEN_RE = re.compile(
    r"(?<![a-z0-9])(arm64|aarch64|x86_64|x86-64|amd64|intel|universal)(?![a-z0-9])",
    re.IGNORECASE,
)


@dataclass
class VersionInfo:
    """Dataclass storing details about an available application version."""

    version: str
    download_url: str
    filename: str
    sha256_url: str | None = None
    sig_url: str | None = None
    expected_sha256: str | None = None
    release_notes: str = ""
    release_url: str | None = None
    source: str = ""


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
#: Release artifacts per Linux CPU architecture. x86_64 and arm64 packages share one download
#: directory, so each architecture must only ever match its own files; arm64 ships tarball, deb, and rpm.
_LINUX_ARTIFACT_RES_BY_ARCH: dict[str, dict[str, re.Pattern[str]]] = {
    "x86_64": {
        "appimage": re.compile(r"ATBCmder-(\d+\.\d+\.\d+)-(?:linux-)?x86_64\.AppImage"),
        "tarball": re.compile(r"ATBCmder-(\d+\.\d+\.\d+)-linux-x86_64\.tar\.gz"),
        "deb": re.compile(r"(?:ATBCmder-(\d+\.\d+\.\d+)-linux-(?:x86_64|amd64)|atbcmder_(\d+\.\d+\.\d+)_amd64)\.deb"),
        "rpm": re.compile(r"(?:ATBCmder-(\d+\.\d+\.\d+)-linux-x86_64|atbcmder-(\d+\.\d+\.\d+)-\d+\.x86_64)\.rpm"),
    },
    "arm64": {
        "tarball": re.compile(r"ATBCmder-(\d+\.\d+\.\d+)-linux-arm64\.tar\.gz"),
        "deb": re.compile(r"(?:ATBCmder-(\d+\.\d+\.\d+)-linux-arm64|atbcmder_(\d+\.\d+\.\d+)_arm64)\.deb"),
        "rpm": re.compile(r"(?:ATBCmder-(\d+\.\d+\.\d+)-linux-(?:arm64|aarch64)|atbcmder-(\d+\.\d+\.\d+)-\d+\.aarch64)\.rpm"),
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
_SHA256_HEX_RE = re.compile(r"^[0-9a-fA-F]{64}$")
_MACOS_ARCH_ALIASES = {
    "arm64": "arm64",
    "aarch64": "arm64",
    "x86_64": "x86_64",
    "x86-64": "x86_64",
    "amd64": "x86_64",
    "x64": "x86_64",
    "intel": "x86_64",
}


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

    Needs an AppImage or tarball install whose location is writable; package-manager installs
    (deb, rpm, aur) are only told about new versions. ``public_key_hex`` is retained for
    caller compatibility; when configured, :func:`can_auto_install_linux` additionally
    requires a detached ``.sig`` sidecar.
    """
    _ = public_key_hex
    if install_source not in LINUX_SELF_UPDATE_SOURCES:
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

    When an Ed25519 release public key is configured, the release must publish a ``.sig``
    sidecar. Otherwise (Scheme A) the release must provide a SHA-256 digest (inline in
    ``latest.json`` or via a ``.sha256`` sidecar).
    """
    if not can_self_update_linux(
        install_source, env=env, exe_path=exe_path, public_key_hex=public_key_hex
    ):
        return False
    key = update_signing.LINUX_UPDATE_PUBLIC_KEY_HEX if public_key_hex is None else public_key_hex
    if update_signing.signing_configured(key):
        return bool(info.sig_url)
    return bool(info.expected_sha256 or info.sha256_url)


def normalize_macos_arch(machine: str | None = None) -> str:
    """Return ``"arm64"`` or ``"x86_64"`` for a macOS CPU name."""
    raw = (platform.machine() if machine is None else machine).strip().lower()
    return _MACOS_ARCH_ALIASES.get(raw, raw)


def _dmg_filename_arch(filename: str) -> str | None:
    """Return ``"arm64"``, ``"x86_64"``, ``"universal"``, or ``None`` if untagged."""
    stem = filename[:-4] if filename.lower().endswith(".dmg") else filename
    match = _DMG_ARCH_TOKEN_RE.search(stem)
    if not match:
        return None
    token = match.group(1).lower()
    if token == "universal":
        return "universal"
    return _MACOS_ARCH_ALIASES.get(token)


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

    On macOS, enforces architecture filtering when ``arch`` is explicitly given or running on
    ``darwin`` (accepting matching arch, ``universal``, or untagged DMG filenames).
    On Linux only the artifacts of ``arch`` (this machine's architecture when omitted) count.
    """
    if not (platform_name or "").startswith("linux"):
        enforce_macos_arch = (
            arch is not None
            or platform_name == "darwin"
            or (platform_name is None and sys.platform == "darwin")
        )
        target_arch = normalize_macos_arch(arch) if enforce_macos_arch else None

        def match_dmg(name: str) -> str | None:
            base = sanitize_dmg_filename(name)
            if not base:
                return None
            if target_arch in ("arm64", "x86_64"):
                dmg_arch = _dmg_filename_arch(base)
                if dmg_arch in ("arm64", "x86_64") and dmg_arch != target_arch:
                    return None
            return parse_version_from_filename(base)

        return match_dmg
    arch_patterns = _LINUX_ARTIFACT_RES_BY_ARCH.get(normalize_linux_arch(arch), {})
    kinds = _LINUX_SOURCE_ARTIFACTS.get(install_source or "unknown", _LINUX_SOURCE_ARTIFACTS["unknown"])
    patterns = [arch_patterns[kind] for kind in kinds if kind in arch_patterns]

    def match_linux(name: str) -> str | None:
        base = name.replace("\\", "/").rsplit("/", 1)[-1]
        for pattern in patterns:
            found = pattern.fullmatch(base)
            if found:
                return next((g for g in found.groups() if g is not None), None)
        return None

    return match_linux


def _alist_raw_url(origin: str, share_path: str, item: dict, name: str) -> str:
    raw_url = item.get("raw_url")
    if raw_url:
        return raw_url
    share_sub = share_path[3:] if share_path.startswith("/@s") else share_path
    return f"{origin}/sd{share_sub.rstrip('/')}/{urllib.parse.quote(name)}"


def _pick_latest(
    candidates: list[VersionInfo],
    *,
    preferred_arch: str | None = None,
) -> VersionInfo | None:
    latest: VersionInfo | None = None
    for info in candidates:
        if latest is None:
            latest = info
            continue
        cmp = compare_versions(info.version, latest.version)
        if cmp > 0:
            latest = info
        elif cmp == 0 and preferred_arch:
            info_arch = _dmg_filename_arch(info.filename)
            latest_arch = _dmg_filename_arch(latest.filename)
            if info_arch == preferred_arch and latest_arch != preferred_arch:
                latest = info
    return latest


def _fetch_alist(
    origin: str,
    path: str,
    timeout: int,
    ctx: ssl.SSLContext,
    match: Callable[[str], str | None],
    *,
    page_url: str,
    preferred_arch: str | None = None,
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
                ver,
                _alist_raw_url(origin, path, item, name),
                name,
                sidecars[".sha256"].get(name),
                sidecars[".sig"].get(name),
                release_url=page_url,
                source="cdn",
            ))
    return _pick_latest(candidates, preferred_arch=preferred_arch)


def _manifest_platform_candidates(
    platform_name: str | None,
    install_source: str | None,
    arch: str | None = None,
) -> tuple[str, ...]:
    """Return ordered ``latest.json`` platform keys for the current OS, arch, and install source."""
    if not (platform_name or "").startswith("linux"):
        enforce_arch = (
            arch is not None
            or platform_name == "darwin"
            or (platform_name is None and sys.platform == "darwin")
        )
        if not enforce_arch:
            return ("darwin-aarch64", "darwin-x86_64", "darwin-universal")
        mac_arch = normalize_macos_arch(arch)
        if mac_arch == "arm64":
            return ("darwin-aarch64", "darwin-universal")
        if mac_arch == "x86_64":
            return ("darwin-x86_64", "darwin-universal")
        return ("darwin-universal",)

    linux_arch = normalize_linux_arch(arch)
    source = install_source or "unknown"
    if linux_arch == "x86_64":
        mapping = {
            "appimage": ("linux-x86_64",),
            "tarball": ("linux-x86_64-tarball",),
            "aur": ("linux-x86_64-tarball",),
            "deb": ("linux-x86_64-deb",),
            "rpm": ("linux-x86_64-rpm",),
            "unknown": ("linux-x86_64", "linux-x86_64-tarball", "linux-x86_64-deb", "linux-x86_64-rpm"),
        }
        return mapping.get(source, mapping["unknown"])
    if linux_arch == "arm64":
        mapping = {
            "appimage": (),
            "tarball": ("linux-aarch64-tarball", "linux-aarch64"),
            "aur": ("linux-aarch64-tarball", "linux-aarch64"),
            "deb": ("linux-aarch64-deb",),
            "rpm": ("linux-aarch64-rpm",),
            "unknown": (
                "linux-aarch64-tarball",
                "linux-aarch64",
                "linux-aarch64-deb",
                "linux-aarch64-rpm",
            ),
        }
        return mapping.get(source, mapping["unknown"])
    return ()


def _fetch_manifest_json(
    url: str,
    timeout: int,
    ctx: ssl.SSLContext,
    *,
    platform_name: str | None,
    install_source: str | None,
    arch: str | None,
) -> VersionInfo | None:
    """Fetch and parse a GitHub Releases ``latest.json`` manifest."""
    req = urllib.request.Request(url, headers={"User-Agent": _USER_AGENT, "Accept": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=timeout, context=ctx) as response:
            data = json.loads(response.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        raise UpgradeError(f"HTTP {exc.code} {exc.reason} — {url}") from exc

    if not isinstance(data, dict):
        raise ValueError("Update manifest must be a JSON object")
    remote_ver = str(data.get("version", "")).strip().lstrip("vV")
    if not remote_ver:
        raise ValueError("Update manifest is missing 'version'")

    platforms = data.get("platforms")
    if not isinstance(platforms, dict):
        return None

    is_linux = (platform_name or "").startswith("linux")
    candidates = _manifest_platform_candidates(platform_name, install_source, arch)
    parsed_host = urllib.parse.urlparse(url).netloc.lower()
    source_tag = "github" if "github" in parsed_host else "manifest"
    release_notes = str(data.get("notes") or "")
    release_url = str(data.get("release_url") or "").strip() or None

    for key in candidates:
        entry = platforms.get(key)
        if not isinstance(entry, dict):
            continue
        dl_url = str(entry.get("url") or "").strip()
        checksum = str(entry.get("checksum") or "").strip().lower()
        if not dl_url or not _SHA256_HEX_RE.fullmatch(checksum):
            continue
        raw_name = urllib.parse.unquote(urllib.parse.urlparse(dl_url).path).rsplit("/", 1)[-1]
        filename = (
            sanitize_linux_artifact_filename(raw_name)
            if is_linux
            else sanitize_dmg_filename(raw_name)
        )
        if not filename:
            continue
        sig_url = str(entry.get("sig_url") or "").strip() or None
        return VersionInfo(
            version=remote_ver,
            download_url=dl_url,
            filename=filename,
            sha256_url=None,
            sig_url=sig_url,
            expected_sha256=checksum,
            release_notes=release_notes,
            release_url=release_url,
            source=source_tag,
        )
    return None


def fetch_latest_version(
    url: str,
    timeout: int = 10,
    *,
    platform_name: str | None = None,
    install_source: str | None = None,
    arch: str | None = None,
) -> "VersionInfo | None":
    """Fetch the latest ATBCmder release from a ``latest.json`` manifest, AList API, or HTML listing.

    macOS and Linux releases share one download directory / manifest. Without ``platform_name``
    (and on macOS) only ``.dmg`` installers matching the running CPU architecture count. With a
    Linux ``platform_name`` only the Linux artifacts that suit ``install_source`` and ``arch``
    count. TLS certificates are always verified.
    """
    if (platform_name or "").startswith("linux") and install_source is None:
        install_source = detect_linux_install_source()
    match = _artifact_matcher(platform_name, install_source, arch)
    ctx = make_ssl_context()
    parsed = urllib.parse.urlparse(url)
    origin = f"{parsed.scheme}://{parsed.netloc}" if parsed.netloc else ""
    path = parsed.path or "/"

    preferred_mac_arch = None
    if not (platform_name or "").startswith("linux"):
        if arch is not None or platform_name == "darwin" or (platform_name is None and sys.platform == "darwin"):
            preferred_mac_arch = normalize_macos_arch(arch)

    # 0. Unified latest.json manifest (GitHub Releases primary channel).
    if path.lower().endswith(".json"):
        return _fetch_manifest_json(
            url,
            timeout,
            ctx,
            platform_name=platform_name,
            install_source=install_source,
            arch=arch,
        )

    # 1. AList/OpenList share URL (e.g. /@s/...): try the fs/list API first.
    if origin and ("/@s/" in path or path.startswith("/@s")):
        try:
            info = _fetch_alist(
                origin,
                path,
                timeout,
                ctx,
                match,
                page_url=url,
                preferred_arch=preferred_mac_arch,
            )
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
                ver,
                urllib.parse.urljoin(url, link),
                name,
                sidecars[".sha256"].get(name),
                sidecars[".sig"].get(name),
                release_url=url,
                source="cdn",
            ))
    return _pick_latest(candidates, preferred_arch=preferred_mac_arch)


def fetch_latest_version_with_fallback(
    primary_url: str,
    fallback_url: str | None = None,
    timeout: int = 10,
    *,
    platform_name: str | None = None,
    install_source: str | None = None,
    arch: str | None = None,
) -> "VersionInfo | None":
    """Query *primary_url* first, falling back to *fallback_url* on error or missing release."""
    urls: list[str] = []
    for candidate in (primary_url, fallback_url):
        cleaned = (candidate or "").strip()
        if cleaned and cleaned not in urls:
            urls.append(cleaned)
    if not urls:
        return None

    last_exc: Exception | None = None
    for idx, check_url in enumerate(urls):
        try:
            info = fetch_latest_version(
                check_url,
                timeout=timeout,
                platform_name=platform_name,
                install_source=install_source,
                arch=arch,
            )
            if info is not None:
                return info
            if idx + 1 < len(urls):
                logger.warning("Primary update source %s returned no matching release; trying fallback.", check_url)
        except Exception as exc:
            last_exc = exc
            if idx + 1 < len(urls):
                logger.warning("Update check failed at %s (%s); falling back to %s.", check_url, exc, urls[idx + 1])
                continue
            if idx == 0:
                raise
    if last_exc is not None and len(urls) > 1:
        raise last_exc
    return None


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

    def __init__(
        self,
        url: str,
        *,
        fallback_url: str | None = None,
        platform_name: str | None = None,
        install_source: str | None = None,
        arch: str | None = None,
    ) -> None:
        super().__init__()
        self.url = url
        self.fallback_url = fallback_url
        self.platform_name = sys.platform if platform_name is None else platform_name
        self.install_source = install_source
        self.arch = arch

    def run(self) -> None:
        try:
            if self.fallback_url:
                info = fetch_latest_version_with_fallback(
                    self.url,
                    self.fallback_url,
                    platform_name=self.platform_name,
                    install_source=self.install_source,
                    arch=self.arch,
                )
            else:
                info = fetch_latest_version(
                    self.url,
                    platform_name=self.platform_name,
                    install_source=self.install_source,
                    arch=self.arch,
                )
            self.result_ready.emit(info)
        except Exception as exc:
            self.error.emit(str(exc))


class DownloadWorker(QThread):
    """Background thread that downloads and integrity-checks an installer image.

    Data is streamed to ``<dest>.part`` and moved into place only after the size
    and SHA-256 checks pass. When *fallback_check_url* is configured and the primary
    download fails due to a transport/HTTP error, the worker queries the fallback
    source for a matching version and retries from there.

    Signals:
        progress: ``(downloaded_bytes, total_bytes)`` emitted after each chunk.
                  *total_bytes* is 0 when the server omits Content-Length.
        finished: Emitted with *dest_path* when the download completes.
        error:    Emitted with a human-readable message on failure.
    """

    progress = Signal(object, object)  # downloaded, total (object avoids int32 overflow)
    finished = Signal(str)  # dest_path
    error = Signal(str)

    def __init__(
        self,
        url: str,
        dest_path: str,
        sha256_url: str | None = None,
        sig_url: str | None = None,
        *,
        expected_sha256: str | None = None,
        fallback_check_url: str | None = None,
        version: str | None = None,
        platform_name: str | None = None,
        install_source: str | None = None,
        arch: str | None = None,
    ) -> None:
        super().__init__()
        self.url = url
        self.dest_path = dest_path
        self.sha256_url = sha256_url
        self.sig_url = sig_url
        self.expected_sha256 = expected_sha256.lower() if expected_sha256 else None
        self.fallback_check_url = fallback_check_url
        self.version = version
        self.platform_name = sys.platform if platform_name is None else platform_name
        self.install_source = install_source
        self.arch = arch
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

    def _download_and_verify(
        self,
        url: str,
        part_path: str,
        *,
        expected_sha256: str | None,
        sha256_url: str | None,
        sig_url: str | None,
    ) -> str | None:
        orig_url = self.url
        self.url = url
        try:
            actual = self._download(part_path)
        finally:
            self.url = orig_url
        if actual is None:
            return None
        expected = expected_sha256.lower() if expected_sha256 else None
        if expected is None and sha256_url:
            expected = fetch_expected_sha256(sha256_url)
        if expected is not None and actual != expected:
            raise UpdateVerificationError(
                tr("The downloaded update is corrupted or has been tampered with (checksum mismatch).")
            )
        if sig_url:
            signature = fetch_signature(sig_url)
            with open(self.dest_path + ".sig", "wb") as fh:
                fh.write(signature)
        if expected is not None and (self.install_source is not None or self.platform_name.startswith("linux")):
            with open(self.dest_path + ".sha256", "w", encoding="utf-8") as fh:
                fh.write(f"{expected}\n")
        return actual

    def _cleanup_partial(self, part_path: str) -> None:
        _remove_quietly(part_path)
        _remove_quietly(self.dest_path + ".sig")
        _remove_quietly(self.dest_path + ".sha256")

    def run(self) -> None:
        part_path = self.dest_path + ".part"
        try:
            actual = self._download_and_verify(
                self.url,
                part_path,
                expected_sha256=self.expected_sha256,
                sha256_url=self.sha256_url,
                sig_url=self.sig_url,
            )
            if actual is None:
                _remove_quietly(part_path)
                return
            os.replace(part_path, self.dest_path)
            self.finished.emit(self.dest_path)
        except UpdateVerificationError as exc:
            self._cleanup_partial(part_path)
            self.error.emit(str(exc))
        except Exception as primary_exc:
            self._cleanup_partial(part_path)
            if not self.fallback_check_url or self._is_cancelled:
                self.error.emit(str(primary_exc))
                return
            try:
                logger.warning(
                    "Primary update download %s failed (%s); checking fallback %s.",
                    self.url,
                    primary_exc,
                    self.fallback_check_url,
                )
                fb = fetch_latest_version(
                    self.fallback_check_url,
                    platform_name=self.platform_name,
                    install_source=self.install_source,
                    arch=self.arch,
                )
                if (
                    fb is None
                    or fb.download_url == self.url
                    or (self.version and compare_versions(fb.version, self.version) < 0)
                ):
                    self.error.emit(str(primary_exc))
                    return
                self.progress.emit(0, 0)
                fb_expected = fb.expected_sha256
                if (
                    fb_expected is None
                    and not fb.sha256_url
                    and self.expected_sha256
                    and self.version
                    and compare_versions(fb.version, self.version) == 0
                    and fb.filename == os.path.basename(self.dest_path)
                ):
                    fb_expected = self.expected_sha256
                actual = self._download_and_verify(
                    fb.download_url,
                    part_path,
                    expected_sha256=fb_expected,
                    sha256_url=fb.sha256_url,
                    sig_url=fb.sig_url,
                )
                if actual is None:
                    _remove_quietly(part_path)
                    return
                os.replace(part_path, self.dest_path)
                self.finished.emit(self.dest_path)
            except Exception as fb_exc:
                self._cleanup_partial(part_path)
                logger.warning("Fallback download also failed: %s", fb_exc)
                self.error.emit(str(primary_exc))


class InstallWorker(QThread):
    """Install a downloaded update off the UI thread.

    On macOS this runs :func:`install_dmg`. On Linux it runs :func:`install_linux_appimage` or
    :func:`install_linux_tarball` for the copy's install source, verifying the Ed25519 signature
    saved next to the download (``<path>.sig``) when configured, or the SHA-256 digest
    (``expected_sha256`` / ``<path>.sha256``) otherwise.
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
        expected_sha256: str | None = None,
    ) -> None:
        super().__init__()
        self.dmg_path = dmg_path
        self.platform_name = sys.platform if platform_name is None else platform_name
        self.install_source = install_source
        self.sig_data = sig_data
        self.expected_filename = expected_filename
        self.target = target
        self.expected_sha256 = expected_sha256.lower() if expected_sha256 else None

    def _install(self) -> bool:
        if not self.platform_name.startswith("linux"):
            if self.target:
                return install_dmg(self.dmg_path, self.target)
            return install_dmg(self.dmg_path)
        source = self.install_source or detect_linux_install_source()
        target = self.target or linux_update_target(source)
        if source not in LINUX_SELF_UPDATE_SOURCES or not target:
            raise UpgradeError(tr("This update cannot be installed automatically on this system."))
        filename = self.expected_filename or os.path.basename(self.dmg_path)
        sig_data = self.sig_data
        expected_sha = self.expected_sha256
        if update_signing.signing_configured(update_signing.LINUX_UPDATE_PUBLIC_KEY_HEX):
            if sig_data is None:
                try:
                    with open(self.dmg_path + ".sig", "rb") as fh:
                        sig_data = fh.read(MAX_CHECKSUM_BYTES + 1)
                except OSError as exc:
                    raise UpdateVerificationError(tr("The update's signature could not be verified.")) from exc
        else:
            if sig_data is None and os.path.isfile(self.dmg_path + ".sig"):
                try:
                    with open(self.dmg_path + ".sig", "rb") as fh:
                        sig_data = fh.read(MAX_CHECKSUM_BYTES + 1)
                except OSError:
                    sig_data = None
            if expected_sha is None:
                try:
                    sidecar = Path(self.dmg_path + ".sha256").read_text(encoding="ascii", errors="replace")
                except OSError as exc:
                    raise UpdateVerificationError(
                        tr("The downloaded update is corrupted or has been tampered with (checksum mismatch).")
                    ) from exc
                match = _SHA256_RE.match(sidecar)
                if not match:
                    raise UpdateVerificationError(
                        tr("The downloaded update is corrupted or has been tampered with (checksum mismatch).")
                    )
                expected_sha = match.group(1).lower()
        if source == "appimage":
            return install_linux_appimage(
                self.dmg_path, target, sig_data, filename, expected_sha256=expected_sha
            )
        return install_linux_tarball(
            self.dmg_path, target, sig_data, filename, expected_sha256=expected_sha
        )

    def run(self) -> None:
        try:
            self.installed.emit(self._install())
        except UpdateVerificationError as exc:
            self.verification_failed.emit(str(exc))
        except Exception as exc:
            self.error.emit(str(exc))


# ── Linux installation helpers ────────────────────────────────────────────────


def _verify_linux_download(
    downloaded: str,
    sig_data: bytes | None,
    expected_filename: str,
    public_key_hex: str | None,
    expected_sha256: str | None = None,
) -> str:
    """Verify Ed25519 signature (when key configured) or SHA-256 (Scheme A), returning SHA-256."""
    key = update_signing.LINUX_UPDATE_PUBLIC_KEY_HEX if public_key_hex is None else public_key_hex
    if update_signing.signing_configured(key):
        if sig_data is None:
            raise UpdateVerificationError(tr("The update's signature could not be verified."))
        try:
            return update_signing.verify_artifact_signature(
                downloaded, sig_data, expected_filename=expected_filename, public_key_hex=key
            )
        except (update_signing.SignatureVerificationError, ValueError, OSError) as exc:
            raise UpdateVerificationError(tr("The update's signature could not be verified.")) from exc
    if not expected_sha256 or not _SHA256_HEX_RE.fullmatch(expected_sha256.strip()):
        raise UpdateVerificationError(tr("The update's signature could not be verified."))
    try:
        actual = update_signing.compute_file_sha256(downloaded)
    except OSError as exc:
        raise UpdateVerificationError(tr("The update's signature could not be verified.")) from exc
    if actual != expected_sha256.strip().lower():
        raise UpdateVerificationError(
            tr("The downloaded update is corrupted or has been tampered with (checksum mismatch).")
        )
    return actual


def install_linux_appimage(
    downloaded: str,
    target: str,
    sig_data: bytes | None,
    expected_filename: str,
    *,
    public_key_hex: str | None = None,
    expected_sha256: str | None = None,
) -> bool:
    """Replace the running AppImage *target* with the verified *downloaded* AppImage.

    The new file is copied next to *target*, checked again, made executable and moved over
    *target* in one rename, so a failure leaves the old AppImage untouched.
    """
    expected_sha = _verify_linux_download(
        downloaded, sig_data, expected_filename, public_key_hex, expected_sha256=expected_sha256
    )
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
    sig_data: bytes | None,
    expected_filename: str,
    *,
    public_key_hex: str | None = None,
    expected_sha256: str | None = None,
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
        _verify_linux_download(
            verified, sig_data, expected_filename, public_key_hex, expected_sha256=expected_sha256
        )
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


def _is_dir_writable(directory: Path) -> bool:
    """Probe write access in *directory* by creating and deleting a temporary file."""
    if not directory.is_dir():
        return False
    probe = directory / f".atbcmder_write_probe_{os.getpid()}"
    try:
        probe.write_bytes(b"1")
        probe.unlink(missing_ok=True)
        return True
    except OSError:
        return False


def resolve_macos_target_app(exe_path: Path | None = None) -> Path:
    """Return the running ``.app`` bundle path on macOS, or ``/Applications/ATBCmder.app``."""
    exe = (exe_path or Path(sys.executable)).resolve()
    for parent in exe.parents:
        if parent.suffix == ".app":
            return parent
    return Path(APPLICATIONS_DIR) / APP_BUNDLE_NAME


def preflight_macos_dmg(*, exe_path: Path | None = None, target_app: Path | None = None) -> Path:
    """Verify before downloading that a macOS DMG update can replace the installed app.

    Raises :class:`UpgradeError` when running from App Translocation, a read-only ``/Volumes/``
    disk image, or a non-writable target directory. Returns the target parent directory.
    """
    target = target_app if target_app is not None else resolve_macos_target_app(exe_path)
    target_str = str(target)
    if "/AppTranslocation/" in target_str:
        raise UpgradeError(
            tr("ATBCmder is running under macOS App Translocation. Move it to /Applications first.")
        )
    if target_str.startswith("/Volumes/") and not _is_dir_writable(target.parent):
        raise UpgradeError(
            tr("ATBCmder is running from a read-only disk image. Move it to /Applications first.")
        )
    if not _is_dir_writable(target.parent) or (target.exists() and not os.access(target, os.W_OK)):
        raise UpgradeError(safe_tr("No write permission to update %s.", str(target.parent)))
    return target.parent


def install_dmg(dmg_path: str, apps_dir: str | None = None) -> bool:
    """Install ATBCmder from a downloaded DMG.

    On macOS the image is attached read-only, the bundle's signature and Team ID
    are verified, the bundle is copied beside the installed app and swapped in
    atomically, quarantine attributes are cleared, the image is always detached,
    and the DMG is deleted on success.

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
    resolved_apps_dir = apps_dir if apps_dir is not None else str(resolve_macos_target_app().parent)
    try:
        mount_point = _attach(dmg_path)
    except (OSError, subprocess.SubprocessError) as exc:
        raise UpgradeError(tr("Could not open the update disk image.") + f"\n{exc}") from exc
    try:
        app_path = os.path.join(mount_point, APP_BUNDLE_NAME)
        if not os.path.isdir(app_path):
            raise UpgradeError(tr("ATBCmder.app was not found in the update disk image."))
        verify_app_bundle(app_path)
        _swap_into_place(app_path, resolved_apps_dir)
        _run(["xattr", "-cr", os.path.join(resolved_apps_dir, APP_BUNDLE_NAME)])
    except (OSError, subprocess.SubprocessError) as exc:
        raise UpgradeError(safe_tr("Installing the update failed: %s", exc)) from exc
    finally:
        try:
            _detach(mount_point)
        except (OSError, subprocess.SubprocessError):
            pass
    _remove_quietly(dmg_path)
    return True
