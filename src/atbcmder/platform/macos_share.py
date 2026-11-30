"""
macOS sharing: the Share menu and AirDrop (DC ``TDarwinPanelUtil.showSharingService`` / ``showAirDrop``).

Both take local file paths. They return ``False`` when sharing is not possible here (no
AppKit, no window handle, or AirDrop unavailable) so the caller can tell the user.
"""

from __future__ import annotations

import logging
import sys

logger = logging.getLogger(__name__)


def _file_urls(paths: list[str]):  # -> NSArray
    from Foundation import NSURL  # type: ignore[import-not-found]

    return [NSURL.fileURLWithPath_(p) for p in paths]


def show_share_picker(paths: list[str], win_id: int, x: int, y: int) -> bool:
    """Show the system Share picker for *paths* next to point (*x*, *y*) of the native view *win_id*."""
    if sys.platform != "darwin" or not paths or not win_id:
        return False
    try:
        import objc  # type: ignore[import-not-found]
        from AppKit import NSMakeRect, NSMaxYEdge, NSSharingServicePicker  # type: ignore[import-not-found]

        view = objc.objc_object(c_void_p=win_id)
        picker = NSSharingServicePicker.alloc().initWithItems_(_file_urls(paths))
        # Qt counts y from the top; an unflipped Cocoa view counts it from the bottom.
        bounds = view.bounds()
        cocoa_y = y if view.isFlipped() else bounds.size.height - y
        picker.showRelativeToRect_ofView_preferredEdge_(NSMakeRect(x, cocoa_y, 1, 1), view, NSMaxYEdge)
        return True
    except Exception as exc:  # PyObjC raises objc.error and ValueError subclasses alike
        logger.warning("Share picker failed: %s", exc)
        return False


def send_via_airdrop(paths: list[str]) -> bool:
    """Open the AirDrop sheet for *paths*; ``False`` when AirDrop cannot send them."""
    if sys.platform != "darwin" or not paths:
        return False
    try:
        from AppKit import NSSharingService, NSSharingServiceNameSendViaAirDrop  # type: ignore[import-not-found]

        service = NSSharingService.sharingServiceNamed_(NSSharingServiceNameSendViaAirDrop)
        items = _file_urls(paths)
        if service is None or not service.canPerformWithItems_(items):
            return False
        service.performWithItems_(items)
        return True
    except Exception as exc:  # PyObjC raises objc.error and ValueError subclasses alike
        logger.warning("AirDrop failed: %s", exc)
        return False
