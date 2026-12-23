"""
UI utility functions, including icon loaders and formatters.

Icon loading strategy (priority order):
  1. Lucide SVG icons from resources/icons/lucide/ — adaptive currentColor tinting
  2. Qt theme icons (for Linux/system theme compatibility)
  3. Legacy icons from resources/icons/ (fallback): the original theme's
     scalable SVG when it ships one, else the 24px PNG plus its larger raster
"""
from __future__ import annotations

import logging
import os
import re
import sys
from pathlib import Path
from functools import lru_cache

from PySide6.QtCore import Qt, QByteArray, QRectF, QSize
from PySide6.QtGui import QGuiApplication, QIcon, QPainter, QPixmap, QColor, QBrush, QPen, QFont
from PySide6.QtSvg import QSvgRenderer

# Mac displays top out at DPR 2.0, so a 3x raster would never be shown there.
_ICON_RENDER_SCALES: tuple[int, ...] = (1, 2) if sys.platform == "darwin" else (1, 2, 3)

# (id of the QGuiApplication it was built for, decoded app icon).
_app_icon_cache: tuple[int, QIcon] | None = None

logger = logging.getLogger(__name__)


# ---------------------------------------------------------------------------
# Dark-mode detection
# ---------------------------------------------------------------------------

def _is_dark_mode() -> bool:
    """Return True when the application palette is using a dark background."""
    app = QGuiApplication.instance()
    if app is None:
        return False
    bg = app.palette().window().color()
    return bg.lightness() < 128


# ---------------------------------------------------------------------------
# Lucide SVG → tinted QIcon
# ---------------------------------------------------------------------------

_LUCIDE_DIR = Path(__file__).parent.parent / "resources" / "icons" / "lucide"

# Cache tinted QIcons keyed by (svg_path, dark, size) to avoid repeated
# rendering — SVG render is moderately expensive.
# maxsize=128 comfortably covers all 81 project SVGs × 2 dark-mode states
# with headroom; 512 was wildly over-provisioned (~25 MB of dead QIcon slots).
@lru_cache(maxsize=128)
def _render_svg_icon(svg_path: str, dark: bool, size: int, color: str | None = None) -> QIcon:
    """Render a Lucide SVG at *size*×*size*, tinting currentColor appropriately.

    Stroke colour follows Apple HIG toolbar icon appearance:
      • Light mode: #1C1C1E  (near-black, matches system label colour)
      • Dark mode:  #EBEBF0  (near-white, matches dark label colour)
    """
    hex_color = color or ("#EBEBF0" if dark else "#1C1C1E")

    svg_bytes = Path(svg_path).read_bytes()
    # Replace currentColor with the resolved hex colour
    svg_str = svg_bytes.decode("utf-8")
    svg_str = re.sub(r"currentColor", hex_color, svg_str)
    data = QByteArray(svg_str.encode("utf-8"))

    renderer = QSvgRenderer(data)
    icon = QIcon()
    render_sizes = {size, 16} if size != 16 else {16}
    for s in render_sizes:
        target_rect = QRectF(0, 0, s, s)
        for scale in _ICON_RENDER_SCALES:
            px = s * scale
            pixmap = QPixmap(px, px)
            pixmap.setDevicePixelRatio(scale)
            pixmap.fill(Qt.GlobalColor.transparent)
            painter = QPainter(pixmap)
            renderer.render(painter, target_rect)
            painter.end()
            icon.addPixmap(pixmap)

    return icon


def lucide_icon(name: str, size: int = 24, color: str | None = None) -> QIcon | None:
    """
    Return a tinted QIcon for the Lucide SVG named *name* (without extension).
    Returns None if the SVG file does not exist in the lucide/ directory.
    The icon adapts to the current light/dark mode unless *color* pins the
    stroke (e.g. for always-dark overlays).
    """
    svg_path = _LUCIDE_DIR / f"{name}.svg"
    if not svg_path.exists():
        return None
    dark = _is_dark_mode()
    return _render_svg_icon(str(svg_path), dark, size, color)


# ---------------------------------------------------------------------------
# Icon-name mappings
# ---------------------------------------------------------------------------

# icon_name (as used in ToolbarItem) -> Lucide SVG filename (in lucide/)
_LUCIDE_MAP: dict[str, str] = {
    # Toolbar defaults
    "view-refresh":            "view-refresh",
    "utilities-terminal":      "utilities-terminal",
    "preferences-system":      "preferences-system",
    "view-list-icons":         "view-list-icons",
    "view-list-details":       "view-list-details",
    "view-preview":            "view-preview",
    "view-list-tree":          "view-list-tree",
    "view-exchange":           "view-exchange",
    "go-top":                  "go-top",
    "go-up":                   "go-up",
    "package-x-generic":       "package-x-generic",
    "package-x-generic-unzip": "package-x-generic-unzip",
    "edit-find":               "edit-find",
    "edit-rename":             "edit-rename",
    "folder-sync":             "folder-sync",
    "edit-copy":               "edit-copy",
    "edit-cut":                "edit-cut",
    "edit-paste":              "edit-paste",
    "edit-delete":             "edit-delete",
    "folder-new":              "folder-new",
    "document-preview":        "document-preview",
    "document-open":           "viewer-system",
    "document-edit":           "document-edit",
    "document-properties":     "document-properties",
    # Aliases for legacy callers
    "system-search":           "edit-find",
    "folder-target-equal":     "folder-target-equal",
    "open-with":               "preferences-system",
    "reveal-finder":           "reveal-finder",
    "view-file":               "reveal-finder",
    "view-sort":               "view-list-details",
}

# command_id (lower) -> Lucide SVG name, for commands that don't specify icon_name
_CMD_LUCIDE_MAP: dict[str, str] = {
    "cm_refresh":        "view-refresh",
    "cm_runterm":        "utilities-terminal",
    "cm_options":        "preferences-system",
    "cm_briefview":      "view-list-icons",
    "cm_columnsview":    "view-list-details",
    "cm_thumbnailsview": "view-preview",
    "cm_flatview":       "view-list-tree",
    "cm_exchange":       "view-exchange",
    "cm_changedirisroot":"go-top",
    "cm_changedirtoroot":"go-top",
    "cm_changedirtoparent": "go-up",
    "cm_packfiles":      "package-x-generic",
    "cm_extractfiles":   "package-x-generic-unzip",
    "cm_filesearch":     "edit-find",
    "cm_multirename":    "edit-rename",
    "cm_syncdirs":       "folder-sync",
    "cm_copy":           "edit-copy",
    "cm_move":           "edit-cut",
    "cm_delete":         "edit-delete",
    "cm_rename":         "edit-rename",
    "cm_renameonly":     "edit-rename",
    "cm_mkdir":          "folder-new",
    "cm_makedir":        "folder-new",
    "cm_view":           "document-preview",
    "cm_execute":        "viewer-system",
    "cm_edit":           "document-edit",
    "cm_editnew":        "document-edit",
    "cm_cuttoclipboard": "edit-cut",
    "cm_copytoclipboard": "edit-copy",
    "cm_pastefromclipboard": "edit-paste",
    "cm_fileproperties": "document-properties",
    "cm_properties":     "document-properties",
    "cm_about":          "document-properties",
    "cm_search":         "edit-find",
    "cm_targetequalsource": "folder-target-equal",
    "cm_calculatespace": "document-properties",
}

# Qt theme icon names — used on Linux where native theme icons look best
_THEME_FALLBACKS: dict[str, str] = {
    "cm_makedir":      "folder-new",
    "folder-new":      "folder-new",
    "cm_rename":       "edit-rename",
    "edit-rename":     "edit-rename",
    "cm_view":         "document-preview",
    "document-preview":"document-preview",
    "cm_syncdirs":     "folder-sync",
    "folder-sync":     "folder-sync",
    "cm_copy":         "edit-copy",
    "cm_packfiles":    "archive-insert",
    "cm_unpackfiles":  "archive-extract",
    "cm_delete":       "edit-delete",
    "cm_search":       "system-search",
    "cm_refresh":      "view-refresh",
}

# Legacy PNG fallback names
_FALLBACKS: dict[str, str] = {
    "folder-new":          "cm_makedir.png",
    "edit-rename":         "cm_rename.png",
    "document-preview":    "cm_view.png",
    "folder-sync":         "cm_syncdirs.png",
    "cm_pastefromclipboard": "edit-paste.png",
    "cm_cuttoclipboard":   "edit-cut.png",
    "cm_copytoclipboard":  "edit-copy.png",
    "cm_renameonly":       "cm_rename.png",
    "cm_editnew":          "document-new.png",
    "cm_calculatespace":   "cm_calculatespace.png",
    "cm_execute":          "cm_view.png",
    "document-open":       "document-open.png",
    "document-new":        "document-new.png",
    "edit-paste":          "edit-paste.png",
    "view-file":           "view-file.png",
    "go-jump":             "go-jump.png",
    "view-sort-ascending": "view-sort-ascending.png",
    "view-sort-descending": "view-sort-descending.png",
    "editor-replace":      "edit-find-replace.png",
}


_ICONS_DIR = Path(__file__).parent.parent / "resources" / "icons"


def legacy_icon(stem: str) -> QIcon | None:
    """Return the legacy theme icon *stem* at the best resolution available.

    The 24x24 PNGs in resources/icons/ look soft on Retina screens, so the
    original theme's artwork is preferred: its scalable SVG (crisp at any
    device pixel ratio) when one exists, otherwise the 24px PNG together with
    the larger raster in hires/ so Qt scales down instead of up.
    Returns None when no PNG or SVG with that name exists.
    """
    svg = _ICONS_DIR / "scalable" / f"{stem}.svg"
    if svg.is_file():
        return QIcon(str(svg))
    png = _ICONS_DIR / f"{stem}.png"
    if not png.is_file():
        return None
    icon = QIcon(str(png))
    hires = _ICONS_DIR / "hires" / f"{stem}.png"
    if hires.is_file():
        icon.addFile(str(hires))
    return icon


# ---------------------------------------------------------------------------
# Public API
# ---------------------------------------------------------------------------

def get_action_icon(command_id: str | None, icon_name: str | None = None, size: int = 24) -> QIcon:
    """
    Load the best available icon for an action or UI component.

    Resolution order:
      1. Lucide SVG via *icon_name* mapping or direct name (Style B Squircle)
      2. Lucide SVG via *command_id* mapping
      3. Qt theme icon (Linux/system theme)
      4. Legacy icon (SVG or multi-resolution PNG) by icon_name
      5. Legacy icon (SVG or multi-resolution PNG) by command_id
      6. Empty QIcon()
    """
    if icon_name and (
        os.sep in icon_name
        or (os.altsep and os.altsep in icon_name)
        or Path(icon_name).is_absolute()
    ) and Path(icon_name).is_file():
        return QIcon(icon_name)
    from ..core.theme_manager import ThemeManager
    manager = ThemeManager.instance()

    # --- 1. Lucide via icon_name (direct or mapped) ---
    if icon_name:
        lucide_name = _LUCIDE_MAP.get(icon_name, icon_name)
        icon = lucide_icon(lucide_name, size)
        if icon is not None:
            return icon

    # --- 2. Lucide via command_id ---
    if command_id:
        lucide_name = _CMD_LUCIDE_MAP.get(command_id.lower())
        if lucide_name:
            icon = lucide_icon(lucide_name, size)
            if icon is not None:
                return icon

    # --- 3. Qt theme icon (Linux) ---
    theme_name = None
    if command_id and command_id.lower() in _THEME_FALLBACKS:
        theme_name = _THEME_FALLBACKS[command_id.lower()]
    elif icon_name and icon_name in _THEME_FALLBACKS:
        theme_name = _THEME_FALLBACKS[icon_name]

    if theme_name and QIcon.hasThemeIcon(theme_name):
        return QIcon.fromTheme(theme_name)

    # --- 4. Legacy icon by icon_name ---
    if icon_name:
        icon = legacy_icon(icon_name)
        if icon is not None:
            return icon
        mapped_name = _FALLBACKS.get(icon_name)
        if mapped_name:
            icon = legacy_icon(Path(mapped_name).stem)
            if icon is not None:
                return icon

    # --- 5. Legacy icon by command_id ---
    if command_id:
        icon = legacy_icon(command_id.lower())
        if icon is not None:
            return icon
        mapped_name = _FALLBACKS.get(command_id.lower())
        if mapped_name:
            icon = legacy_icon(Path(mapped_name).stem)
            if icon is not None:
                return icon

    # --- 6. Recognizable badge when a default-theme action has no asset ---
    if command_id and manager.get_theme() == "stylish":
        return generate_fallback_icon(command_id, size)

    # --- 7. Fallback squircle badge for internal registered command ---
    if command_id:
        try:
            from atbcmder.core.commands import get_registry
            reg = get_registry()
            if reg.is_registered(command_id):
                fallback = generate_fallback_icon(command_id, size)
                if not fallback.isNull():
                    return fallback
        except Exception as exc:  # Caller falls back to an empty icon.
            logger.debug("Fallback icon generation failed for %s: %s", command_id, exc)

    return QIcon()


def generate_fallback_icon(text: str, size: int = 24) -> QIcon:
    """Generate an Apple HIG styled squircle badge icon for commands without icons.

    Extracts initials from command name or label (e.g. 'cm_Calculate' -> 'CA',
    'cm_About' -> 'AB') rendered inside a crisp rounded rect squircle.
    """
    app = QGuiApplication.instance()
    if app is None:
        return QIcon()

    clean_text = text.strip()
    if clean_text.lower().startswith("cm_"):
        clean_text = clean_text[3:]

    words = re.findall(r'[A-Z][a-z0-9]*|[a-z0-9]+', clean_text)
    if len(words) >= 2:
        initials = (words[0][0] + words[1][0]).upper()
    elif len(clean_text) >= 2:
        initials = clean_text[:2].upper()
    elif clean_text:
        initials = clean_text[:1].upper()
    else:
        initials = "CMD"

    dark = _is_dark_mode()
    bg_color = QColor("#3A3A3C") if dark else QColor("#E5E5EA")
    border_color = QColor("#545458") if dark else QColor("#C7C7CC")
    text_color = QColor("#FFFFFF") if dark else QColor("#1C1C1E")

    icon = QIcon()
    render_sizes = {size, 16} if size != 16 else {16}
    for s in render_sizes:
        for scale in _ICON_RENDER_SCALES:
            px = s * scale
            pixmap = QPixmap(px, px)
            pixmap.setDevicePixelRatio(scale)
            pixmap.fill(Qt.GlobalColor.transparent)

            painter = QPainter(pixmap)
            painter.setRenderHint(QPainter.RenderHint.Antialiasing)
            painter.setRenderHint(QPainter.RenderHint.TextAntialiasing)

            rect = QRectF(1.0, 1.0, float(s - 2.0), float(s - 2.0))
            radius = float(s) * 0.22

            painter.setBrush(QBrush(bg_color))
            painter.setPen(QPen(border_color, 1.0))
            painter.drawRoundedRect(rect, radius, radius)

            font = QFont("SF Pro Text", -1)
            font.setStyleHint(QFont.StyleHint.SansSerif)
            font.setBold(True)
            font_size = max(7, int(s * 0.36))
            font.setPixelSize(font_size)
            painter.setFont(font)
            painter.setPen(text_color)
            painter.drawText(rect, Qt.AlignmentFlag.AlignCenter, initials)

            painter.end()
            icon.addPixmap(pixmap)

    return icon


def get_app_icon_by_name(name: str, size: int = 24) -> QIcon:
    """Convenience helper to get any styled application icon by name."""
    icon = lucide_icon(name, size)
    if icon is not None:
        return icon
    return get_action_icon(None, name, size=size)


def invalidate_icon_cache() -> None:
    """Clear the SVG render cache (e.g. after theme/palette change)."""
    global _app_icon_cache
    _app_icon_cache = None
    _render_svg_icon.cache_clear()
    from .icons import clear_symbol_icon_cache
    clear_symbol_icon_cache()
    from ..core.fs_icons import clear_category_icon_cache
    clear_category_icon_cache()




# Largest application icon bitmap kept in memory on macOS. The Dock draws at most
# 128 pt (256 px on Retina) and the app itself at most 64 pt, so the 1024 px artwork
# only costs memory: 4 MB per decoded copy instead of 1 MB.
APP_ICON_MAX_PIXELS = 512


def get_app_icon_path() -> Path | None:
    """Return the filesystem path to the preferred application icon."""
    import sys
    candidates = [
        # Packaged path
        Path(sys.executable).parent / "resource" / "AppIcon.icns",
        # .app bundle Resources (kept by the build; Nuitka copies the icns here)
        Path(sys.executable).parent.parent / "Resources" / "AppIcon.icns",
        # Source path
        Path(__file__).parent.parent.parent.parent / "resource" / "AppIcon.icns",
    ]

    for c in candidates:
        if c.exists():
            return c

    # Inside a packaged .app bundle, never substitute PNG artwork (a different
    # design) for the official icon; returning None lets the caller defer to
    # the bundle's native CFBundleIconFile (#184).
    if (Path(sys.executable).parent.parent / "Info.plist").exists():
        return None

    # Fallbacks (source / standalone runs only)
    fallback_pngs = [
        Path(sys.executable).parent / "resource" / "images" / "IconComposer-iOS-Default-1024x1024@1x.png",
        Path(__file__).parent.parent.parent.parent / "resource" / "images" / "IconComposer-iOS-Default-1024x1024@1x.png",
        Path(sys.executable).parent / "resource" / "images" / "logo.png",
        Path(__file__).parent.parent.parent.parent / "resource" / "images" / "logo.png",
    ]

    for p in fallback_pngs:
        if p.exists():
            return p

    return None


def get_app_icon() -> QIcon:
    """Return the main application icon using AppIcon.icns.

    Returns an empty QIcon immediately if no QGuiApplication exists (e.g.,
    during unit tests that mock QApplication) to prevent a Qt abort.
    On macOS, ensures a high-resolution bitmap (``APP_ICON_MAX_PIXELS``) is the
    primary pixmap so Qt 6.8/6.9's ``QCocoaIntegration::setApplicationIcon``
    never selects the 16x16 representation when ``availableSizes()[0]`` is queried.
    """
    global _app_icon_cache
    app = QGuiApplication.instance()
    if app is None:
        return QIcon()
    # Decoding the artwork is not free: build it once per QGuiApplication instance.
    cached = _app_icon_cache
    if cached is not None and cached[0] == id(app):
        return cached[1]
    icon = _load_app_icon()
    _app_icon_cache = (id(app), icon)
    return icon


def _load_app_icon() -> QIcon:
    """Decode the application icon (uncached helper for :func:`get_app_icon`)."""
    p = get_app_icon_path()
    if p is not None:
        raw_icon = QIcon(str(p))
        if sys.platform == "darwin" and p.suffix.lower() == ".icns" and not raw_icon.isNull():
            # An explicit ratio of 1.0 keeps Retina displays from doubling the size.
            hi_pm = raw_icon.pixmap(QSize(APP_ICON_MAX_PIXELS, APP_ICON_MAX_PIXELS), 1.0)
            if not hi_pm.isNull():
                return QIcon(hi_pm)
        return raw_icon

    return get_action_icon(None, "cm_restorefromtray")


def get_tray_icon() -> QIcon:
    """Return the dedicated monochrome tray icon.

    On macOS, sets isMask=True so the system automatically adapts to light and
    dark menu bars. On other platforms, adapts based on palette brightness.
    Returns an empty QIcon immediately if no QGuiApplication exists to prevent
    a Qt abort during tests.
    """
    import sys
    from PySide6.QtGui import QGuiApplication

    if QGuiApplication.instance() is None:
        return QIcon()

    # Determine if we should prefer a light/white icon (for dark taskbars on non-macOS)
    is_dark_theme = False
    if sys.platform != "darwin":
        try:
            palette = QGuiApplication.palette()
            if palette.windowText().color().lightness() > 128:
                is_dark_theme = True
        except Exception as exc:  # Assume light theme.
            logger.debug("Failed to read QGuiApplication palette: %s", exc)

    # Order candidates: prefer dedicated monochrome tray_icon SVG/PNG
    candidate_names = []
    if is_dark_theme:
        candidate_names.extend(["tray_icon_white.svg", "tray_icon_white.png"])
    candidate_names.extend(["tray_icon.svg", "tray_icon.png"])

    search_dirs = [
        Path(__file__).parent.parent / "resources" / "icons",
        Path(__file__).parent.parent.parent.parent / "resource" / "images",
        Path(sys.executable).parent / "resource" / "images",
    ]

    for name in candidate_names:
        for d in search_dirs:
            p = d / name
            if p.exists():
                icon = QIcon(str(p))
                if not icon.isNull():
                    if sys.platform == "darwin":
                        icon.setIsMask(True)
                    return icon

    # Fallback to legacy AppIcon or app_icon
    root_p = Path(__file__).parent.parent.parent.parent / "resource" / "AppIcon.icns"
    if root_p.exists():
        icon = QIcon(str(root_p))
    else:
        icon = get_app_icon()

    if sys.platform == "darwin":
        icon.setIsMask(True)

    return icon

