"""Cross-platform data collection for the Finder-style sidebar."""
from __future__ import annotations

import logging
import os
import re
import sys
from dataclasses import dataclass
from typing import Any

from ..core.hotlist_config import HotlistConfig
from ..core.i18n import tr
from ..utils.drive_utils import (
    get_cloud_drives,
    get_volume_info,
    is_network_fstype,
    should_include_linux_mount,
)
from ..utils.path_utils import expand_user, real_home

logger = logging.getLogger(__name__)

_XDG_LINE_RE = re.compile(r'^\s*XDG_([A-Z]+)_DIR\s*=\s*"([^"]*)"\s*$')
_XDG_KEYS = ("DESKTOP", "DOCUMENTS", "DOWNLOAD", "PICTURES", "MUSIC", "VIDEOS")
_MAC_IGNORE_FS = frozenset({"devfs", "autofs", "nullfs", "synthfs", "devicefs"})
_MAC_IGNORE_PREFIXES = (
    "/System/Volumes/",
    "/Library/Developer/CoreSimulator/",
    "/private/var/folders/",
)
_LINUX_EJECTABLE_PREFIXES = ("/media/", "/run/media/", "/mnt/")
_URL_RE = re.compile(r"^[A-Za-z][A-Za-z0-9+.-]*://")


@dataclass(frozen=True, slots=True)
class SidebarItem:
    """One clickable entry in the sidebar places pane."""

    section: str
    label: str
    path: str
    icon_name: str
    ejectable: bool = False
    is_cloud: bool = False
    is_network: bool = False
    is_bookmark: bool = False
    raw_bookmark_path: str = ""
    tooltip: str = ""
    accessible: bool = True
    connection_label: str = ""  # of the saved connection it opens


@dataclass(frozen=True, slots=True)
class SidebarSection:
    """A titled group of sidebar entries."""

    key: str
    title: str
    items: tuple[SidebarItem, ...]


def parse_xdg_user_dirs(home: str, config_path: str | None = None) -> dict[str, str]:
    """Parse ``user-dirs.dirs`` on Linux into ``{XDG_KEY: absolute_path}``."""
    if config_path is None:
        config_home = os.environ.get("XDG_CONFIG_HOME") or os.path.join(home, ".config")
        config_path = os.path.join(config_home, "user-dirs.dirs")
    if not os.path.isfile(config_path):
        return {}
    result: dict[str, str] = {}
    norm_home = os.path.normpath(home)
    try:
        with open(config_path, encoding="utf-8", errors="replace") as fh:
            for line in fh:
                stripped = line.strip()
                if not stripped or stripped.startswith("#"):
                    continue
                match = _XDG_LINE_RE.match(line)
                if not match:
                    continue
                key, raw_value = match.groups()
                if key not in _XDG_KEYS or not raw_value:
                    continue
                expanded = raw_value.replace("$HOME", home).replace("${HOME}", home)
                if not os.path.isabs(expanded):
                    continue
                norm = os.path.normpath(expanded)
                if norm == norm_home:
                    continue
                result[key] = norm
    except OSError as exc:  # XDG user-dirs.dirs is optional; fall back to standard defaults.
        logger.debug("Failed to read XDG user dirs from %s: %s", config_path, exc)
    return result


def collect_favorites(
    *,
    platform_name: str | None = None,
    home: str | None = None,
    xdg_config_path: str | None = None,
) -> list[SidebarItem]:
    """Collect platform-appropriate favorite folders that exist on disk."""
    plat = sys.platform if platform_name is None else platform_name
    user_home = home if home is not None else real_home()
    items: list[SidebarItem] = []
    seen: set[str] = set()

    def _add(path: str, label: str, icon_name: str) -> None:
        if not path or not os.path.isdir(path):
            return
        real = os.path.realpath(path)
        if real in seen:
            return
        seen.add(real)
        items.append(
            SidebarItem(
                section="favorites",
                label=label,
                path=os.path.normpath(path),
                icon_name=icon_name,
                tooltip=os.path.normpath(path),
            )
        )

    _add(user_home, tr("Home"), "home")

    if plat == "darwin":
        candidates = (
            (os.path.join(user_home, "Desktop"), tr("Desktop"), "desktop"),
            (os.path.join(user_home, "Documents"), tr("Documents"), "document"),
            (os.path.join(user_home, "Downloads"), tr("Downloads"), "downloads"),
            ("/Applications", tr("Applications"), "applications"),
            (os.path.join(user_home, "Pictures"), tr("Pictures"), "pictures"),
            (os.path.join(user_home, "Music"), tr("Music"), "music"),
            (os.path.join(user_home, "Movies"), tr("Movies"), "movies"),
        )
        for path, label, icon in candidates:
            _add(path, label, icon)
    elif plat.startswith("linux"):
        xdg = parse_xdg_user_dirs(user_home, config_path=xdg_config_path)
        specs = (
            ("DESKTOP", "Desktop", tr("Desktop"), "desktop"),
            ("DOCUMENTS", "Documents", tr("Documents"), "document"),
            ("DOWNLOAD", "Downloads", tr("Downloads"), "downloads"),
            ("PICTURES", "Pictures", tr("Pictures"), "pictures"),
            ("MUSIC", "Music", tr("Music"), "music"),
            ("VIDEOS", "Videos", tr("Videos"), "videos"),
        )
        for key, fallback_name, translated, icon in specs:
            target = xdg.get(key) or os.path.join(user_home, fallback_name)
            base = os.path.basename(target.rstrip(os.sep))
            label = base if (key in xdg and base and base != fallback_name) else translated
            _add(target, label, icon)
    else:
        for folder, label, icon in (
            ("Desktop", tr("Desktop"), "desktop"),
            ("Documents", tr("Documents"), "document"),
            ("Downloads", tr("Downloads"), "downloads"),
        ):
            _add(os.path.join(user_home, folder), label, icon)

    return items


def collect_bookmarks(*, hotlist_items: list[dict[str, object]] | None = None) -> list[SidebarItem]:
    """Collect user directory bookmarks from ``HotlistConfig``."""
    raw_items = (
        HotlistConfig().get("items", default=[])
        if hotlist_items is None
        else hotlist_items
    )
    if not isinstance(raw_items, list):
        return []
    items: list[SidebarItem] = []
    seen: set[str] = set()
    for entry in raw_items:
        if not isinstance(entry, dict):
            continue
        raw_path = str(entry.get("path") or "").strip()
        if not raw_path:
            continue
        is_net = bool(_URL_RE.match(raw_path))
        nav_path = raw_path if is_net else os.path.normpath(expand_user(raw_path))
        dedup_key = nav_path.rstrip("/") or "/"
        if dedup_key in seen:
            continue
        seen.add(dedup_key)
        name = str(entry.get("name") or "").strip()
        label = name or os.path.basename(nav_path.rstrip("/")) or nav_path
        items.append(
            SidebarItem(
                section="bookmarks",
                label=label,
                path=nav_path,
                icon_name="network" if is_net else "star",
                is_network=is_net,
                is_bookmark=True,
                raw_bookmark_path=raw_path,
                tooltip=nav_path,
            )
        )
    return items


def remove_bookmark_path(raw_path: str) -> bool:
    """Remove a bookmark matching *raw_path* from ``HotlistConfig`` and persist."""
    if not raw_path:
        return False
    cfg = HotlistConfig()
    items = cfg.get("items", default=[])
    if not isinstance(items, list):
        return False
    kept = [
        entry for entry in items
        if not (isinstance(entry, dict) and str(entry.get("path") or "").strip() == raw_path.strip())
    ]
    if len(kept) == len(items):
        return False
    cfg.set("items", kept)
    cfg.save()
    return True


def collect_cloud_items(*, cloud_drives: list[Any] | None = None) -> list[SidebarItem]:
    """Collect locally synced cloud storage folders across macOS and Linux."""
    try:
        drives = get_cloud_drives() if cloud_drives is None else cloud_drives
    except Exception as exc:
        logger.debug("Failed to collect cloud drives for sidebar: %s", exc)
        return []
    items: list[SidebarItem] = []
    for drive in drives:
        tooltip = (
            drive.detail_name
            if drive.accessible
            else tr("Select to grant ATBCmder access to this cloud drive.")
        )
        items.append(
            SidebarItem(
                section="cloud",
                label=drive.short_name,
                path=drive.mountpoint,
                icon_name="cloud",
                is_cloud=True,
                accessible=bool(drive.accessible),
                tooltip=tooltip,
            )
        )
    return items


def _is_mount_ejectable(mountpoint: str, is_net: bool, plat: str) -> bool:
    norm = os.path.normpath(mountpoint)
    if plat.startswith("linux"):
        return is_net or any(norm.startswith(prefix) for prefix in _LINUX_EJECTABLE_PREFIXES)
    if plat == "darwin":
        return os.path.dirname(norm) == "/Volumes"
    return False


def collect_locations_and_network(
    *,
    platform_name: str | None = None,
    partitions: list[Any] | None = None,
    connections: list[Any] | None = None,
) -> tuple[list[SidebarItem], list[SidebarItem]]:
    """Collect local mounted volumes (Locations) and mounted/saved shares (Network)."""
    plat = sys.platform if platform_name is None else platform_name
    is_linux = plat.startswith("linux")
    locations: list[SidebarItem] = []
    network: list[SidebarItem] = []
    seen_mounts: set[str] = set()

    if partitions is None:
        try:
            import psutil
            partitions = list(psutil.disk_partitions(all=True))
        except (ImportError, OSError):
            partitions = []

    if not partitions and not is_linux:
        root_info = get_volume_info("/")
        locations.append(
            SidebarItem(
                section="locations",
                label=root_info.short_name,
                path="/",
                icon_name="computer",
                tooltip=root_info.detail_name,
            )
        )
        if os.path.isdir("/Volumes"):
            try:
                for vol in sorted(os.listdir("/Volumes")):
                    if vol.startswith("."):
                        continue
                    vol_path = os.path.join("/Volumes", vol)
                    if os.path.isdir(vol_path):
                        vol_info = get_volume_info(vol_path)
                        locations.append(
                            SidebarItem(
                                section="locations",
                                label=vol_info.short_name,
                                path=vol_path,
                                icon_name="drive",
                                ejectable=True,
                                tooltip=vol_info.detail_name,
                            )
                        )
            except OSError:  # /Volumes may be unreadable in sandboxed or restricted environments.
                pass
    else:
        for p in partitions:
            mp = p.mountpoint
            fstype = getattr(p, "fstype", "") or ""
            device = getattr(p, "device", "") or ""
            opts = getattr(p, "opts", "") or ""
            if is_linux:
                if not should_include_linux_mount(mp, fstype, device, opts):
                    continue
            else:
                if fstype in _MAC_IGNORE_FS:
                    continue
                if any(mp.startswith(pfx) for pfx in _MAC_IGNORE_PREFIXES):
                    continue
            if mp in seen_mounts:
                continue
            seen_mounts.add(mp)

            vol_info = get_volume_info(mp, device=device, fstype=fstype)
            is_net = (
                is_network_fstype(fstype)
                if is_linux
                else fstype.lower() in ("smbfs", "nfs", "cifs", "afp")
            )
            ejectable = _is_mount_ejectable(mp, is_net, plat)
            if is_net:
                network.append(
                    SidebarItem(
                        section="network",
                        label=vol_info.short_name,
                        path=mp,
                        icon_name="network",
                        ejectable=ejectable,
                        is_network=True,
                        tooltip=vol_info.detail_name,
                    )
                )
            else:
                icon = "computer" if os.path.normpath(mp) == "/" else "drive"
                locations.append(
                    SidebarItem(
                        section="locations",
                        label=vol_info.short_name,
                        path=mp,
                        icon_name=icon,
                        ejectable=ejectable,
                        tooltip=vol_info.detail_name,
                    )
                )

    if connections is None:
        try:
            from ..vfs.connection_manager import ConnectionManager
            connections = list(ConnectionManager().list_connections())
        except Exception as exc:
            logger.debug("Failed to load saved connections for sidebar: %s", exc)
            connections = []

    for conn in connections:
        scheme_upper = conn.scheme.upper()
        label = conn.label or conn.host
        network.append(
            SidebarItem(
                section="network",
                label=f"{label} ({scheme_upper})",
                path=conn.uri,
                icon_name="network",
                is_network=True,
                tooltip=f"[{scheme_upper}] {label} ({conn.uri})",
                connection_label=conn.label,
            )
        )

    return locations, network


def collect_sidebar_sections(
    *,
    platform_name: str | None = None,
    home: str | None = None,
    xdg_config_path: str | None = None,
    hotlist_items: list[dict[str, object]] | None = None,
    cloud_drives: list[Any] | None = None,
    partitions: list[Any] | None = None,
    connections: list[Any] | None = None,
) -> tuple[SidebarSection, ...]:
    """Assemble all non-empty Finder sidebar sections in canonical order."""
    favs = collect_favorites(platform_name=platform_name, home=home, xdg_config_path=xdg_config_path)
    bookmarks = collect_bookmarks(hotlist_items=hotlist_items)
    clouds = collect_cloud_items(cloud_drives=cloud_drives)
    locations, network = collect_locations_and_network(
        platform_name=platform_name,
        partitions=partitions,
        connections=connections,
    )
    raw = (
        ("favorites", tr("Favorites"), favs),
        ("bookmarks", tr("Bookmarks"), bookmarks),
        ("cloud", tr("Cloud"), clouds),
        ("locations", tr("Locations"), locations),
        ("network", tr("Network"), network),
    )
    return tuple(
        SidebarSection(key=key, title=title, items=tuple(entries))
        for key, title, entries in raw
        if entries
    )
