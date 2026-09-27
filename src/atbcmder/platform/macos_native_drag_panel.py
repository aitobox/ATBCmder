"""Pure Cocoa (PyObjC) floating drag-to-grant panel for macOS.

WHY NOT QT:
    Qt intercepts all NSEvents through QNSView. By the time a QMouseEvent
    reaches Python, the original NSEvent has been consumed. Calling
    beginDraggingSessionWithItems:event:source: with a stale/synthesised
    event does not start a real drag session.

    A native NSView receives NSEvents directly from Cocoa, so calling
    beginDraggingSessionWithItems inside mouseDragged: works correctly.

WINDOW STRATEGY:
    - NSWindowLevelFloating (3): stays above System Settings (level 0)
    - setHidesOnDeactivate_(False): visible while System Settings is active
    - canBecomeKeyWindow → True: required for reliable mouse event delivery

PUBLIC API:
    show_native_panel(bundle_path, on_drag_started, on_dismissed) -> bool
    hide_native_panel() -> None
    is_native_panel_showing() -> bool
"""
from __future__ import annotations

import sys
from typing import Callable

_panel: object | None = None
_on_dismissed_cb: Callable[[], None] | None = None
_on_drag_started_cb: Callable[[], None] | None = None


# ---------------------------------------------------------------------------
# Public API
# ---------------------------------------------------------------------------

def show_native_panel(
    bundle_path: str,
    on_drag_started: Callable[[], None] | None = None,
    on_dismissed: Callable[[], None] | None = None,
) -> bool:
    """Show the floating Cocoa drag panel. Returns False if unavailable."""
    global _panel, _on_dismissed_cb, _on_drag_started_cb

    if sys.platform != "darwin":
        return False
    try:
        import objc  # noqa: F401
        from AppKit import NSWindow  # noqa: F401
    except ImportError:
        return False

    _on_drag_started_cb = on_drag_started
    _on_dismissed_cb = on_dismissed

    if _panel is not None:
        try:
            _panel.orderFrontRegardless()
            return True
        except Exception:
            _panel = None

    try:
        _panel = _create_panel(bundle_path)
        if _panel is not None:
            _panel.orderFrontRegardless()
            return True
    except Exception as exc:
        import logging
        logging.getLogger(__name__).warning(
            "native drag panel failed: %s", exc, exc_info=True
        )
    return False


def hide_native_panel() -> None:
    global _panel
    if _panel is not None:
        try:
            _panel.orderOut_(None)
        except Exception:
            pass
        _panel = None


def is_native_panel_showing() -> bool:
    return _panel is not None


# ---------------------------------------------------------------------------
# Internal: create the NSWindow
# ---------------------------------------------------------------------------

def _create_panel(bundle_path: str) -> object:
    from AppKit import (
        NSColor, NSMakeRect, NSScreen,
        NSWindowStyleMaskBorderless, NSBackingStoreBuffered,
    )

    DragView = _drag_view_class()
    PanelWindow = _panel_window_class()

    W, H = 280, 130

    # NSWindowStyleMaskNonactivatingPanel = 1 << 7 = 128
    # This is the critical bit: clicking the panel does NOT activate the app.
    # Only valid for NSPanel subclasses.
    NSWindowStyleMaskNonactivatingPanel = 128
    style_mask = NSWindowStyleMaskBorderless | NSWindowStyleMaskNonactivatingPanel

    screen = NSScreen.mainScreen()
    sf = screen.frame()
    win_frame = NSMakeRect(
        sf.origin.x + (sf.size.width - W) / 2.0,
        sf.origin.y + 120.0,
        W, H,
    )

    win = PanelWindow.alloc().initWithContentRect_styleMask_backing_defer_(
        win_frame,
        style_mask,
        NSBackingStoreBuffered,
        False,
    )
    win.setOpaque_(False)
    win.setBackgroundColor_(NSColor.clearColor())
    win.setHasShadow_(True)
    win.setLevel_(3)                    # NSWindowLevelFloating
    win.setHidesOnDeactivate_(False)
    win.setReleasedWhenClosed_(False)
    # CanJoinAllSpaces(1) | Stationary(16)
    win.setCollectionBehavior_(1 | 16)

    view = DragView.alloc().initWithFrame_(NSMakeRect(0, 0, W, H))
    view.setup_(bundle_path)
    win.setContentView_(view)
    return win


# ---------------------------------------------------------------------------
# Dismiss (called from close-button hit-test or externally)
# ---------------------------------------------------------------------------

def _dismiss() -> None:
    global _panel
    if _panel is not None:
        try:
            _panel.orderOut_(None)
        except Exception:
            pass
        _panel = None
    cb = _on_dismissed_cb
    if cb is not None:
        cb()


# ---------------------------------------------------------------------------
# ObjC class: ATBGrantDragView
# ---------------------------------------------------------------------------

def _drag_view_class() -> type:
    if hasattr(_drag_view_class, "_cls"):
        return _drag_view_class._cls

    import objc
    from AppKit import (
        NSView, NSColor, NSBezierPath, NSFont, NSString,
        NSWorkspace, NSDraggingItem, NSURL, NSMakeRect,
        NSFontAttributeName, NSForegroundColorAttributeName,
        NSParagraphStyleAttributeName, NSMutableParagraphStyle,
    )

    NSDragOperationCopy = 1
    NSCompositingOperationSourceOver = 2

    class ATBGrantDragView(NSView):  # type: ignore[misc]

        _bundle_path = objc.ivar("_bundle_path")
        _dragging    = objc.ivar("_dragging")
        _down_in_close = objc.ivar("_down_in_close")   # bool: press started in ✕ area

        @objc.python_method
        def setup_(self, path: str) -> None:
            self._bundle_path = path
            self._dragging = False
            self._down_in_close = False

        def isFlipped(self) -> bool:
            return True

        def acceptsFirstMouse_(self, event: object) -> bool:
            return True

        # Show open-hand cursor over the whole card (except ✕ area)
        def resetCursorRects(self) -> None:
            from AppKit import NSCursor
            b = self.bounds()
            # Full area: open hand
            self.addCursorRect_cursor_(b, NSCursor.openHandCursor())

        # ----------------------------------------------------------------
        # Drawing
        # ----------------------------------------------------------------

        def drawRect_(self, rect: object) -> None:
            b = self.bounds()
            W = b.size.width
            H = b.size.height

            # Background card
            NSColor.colorWithCalibratedRed_green_blue_alpha_(
                0.965, 0.965, 0.970, 1.0
            ).setFill()
            path = NSBezierPath.bezierPathWithRoundedRect_xRadius_yRadius_(
                b, 14.0, 14.0
            )
            path.fill()

            # Border
            NSColor.colorWithCalibratedRed_green_blue_alpha_(
                0.82, 0.82, 0.84, 1.0
            ).setStroke()
            path.setLineWidth_(0.5)
            path.stroke()

            # Blue arrow ⬆
            NSString.stringWithString_("\u2B06").drawAtPoint_withAttributes_(
                (14.0, 9.0),
                {
                    NSFontAttributeName: NSFont.systemFontOfSize_(15.0),
                    NSForegroundColorAttributeName:
                        NSColor.colorWithCalibratedRed_green_blue_alpha_(
                            0.1, 0.45, 0.9, 1.0
                        ),
                },
            )

            # Instruction text
            para = NSMutableParagraphStyle.alloc().init()
            NSString.stringWithString_(
                "Drag \u201cATBCmder\u201d into the list\nabove to complete authorization"
            ).drawInRect_withAttributes_(
                NSMakeRect(36.0, 6.0, W - 60.0, 36.0),
                {
                    NSFontAttributeName: NSFont.systemFontOfSize_(11.0),
                    NSForegroundColorAttributeName:
                        NSColor.colorWithCalibratedRed_green_blue_alpha_(
                            0.12, 0.12, 0.12, 1.0
                        ),
                    NSParagraphStyleAttributeName: para,
                },
            )

            # Close button ✕
            NSString.stringWithString_("\u2715").drawAtPoint_withAttributes_(
                (W - 24.0, 9.0),
                {
                    NSFontAttributeName: NSFont.systemFontOfSize_(11.0),
                    NSForegroundColorAttributeName:
                        NSColor.colorWithCalibratedRed_green_blue_alpha_(
                            0.56, 0.56, 0.58, 1.0
                        ),
                },
            )

            # Divider
            NSColor.colorWithCalibratedRed_green_blue_alpha_(
                0.82, 0.82, 0.84, 1.0
            ).setStroke()
            div = NSBezierPath.bezierPath()
            div.moveToPoint_((14.0, 44.0))
            div.lineToPoint_((W - 14.0, 44.0))
            div.setLineWidth_(0.5)
            div.stroke()

            # App icon 48×48
            if self._bundle_path:
                icon = NSWorkspace.sharedWorkspace().iconForFile_(self._bundle_path)
                icon.drawInRect_fromRect_operation_fraction_(
                    NSMakeRect(16.0, 52.0, 48.0, 48.0),
                    NSMakeRect(0.0, 0.0, 0.0, 0.0),
                    NSCompositingOperationSourceOver,
                    1.0,
                )

            # App name
            NSString.stringWithString_("ATBCmder").drawAtPoint_withAttributes_(
                (74.0, 58.0),
                {
                    NSFontAttributeName: NSFont.boldSystemFontOfSize_(13.0),
                    NSForegroundColorAttributeName:
                        NSColor.colorWithCalibratedRed_green_blue_alpha_(
                            0.12, 0.12, 0.12, 1.0
                        ),
                },
            )

            NSString.stringWithString_("Drag anywhere to authorize").drawAtPoint_withAttributes_(
                (74.0, 76.0),
                {
                    NSFontAttributeName: NSFont.systemFontOfSize_(10.5),
                    NSForegroundColorAttributeName:
                        NSColor.colorWithCalibratedRed_green_blue_alpha_(
                            0.44, 0.44, 0.48, 1.0
                        ),
                },
            )

        # ----------------------------------------------------------------
        # Mouse events
        # ----------------------------------------------------------------

        def mouseDown_(self, event: object) -> None:
            self._dragging = False
            # Determine if the press started in the close-button area
            # (top-right 32×32 region in flipped coords: x near right, y near top=0)
            loc = self.convertPoint_fromView_(event.locationInWindow(), None)
            b = self.bounds()
            self._down_in_close = bool(
                loc.x >= b.size.width - 32.0 and loc.y <= 32.0
            )
            if not self._down_in_close:
                from AppKit import NSCursor
                NSCursor.closedHandCursor().set()

        def mouseDragged_(self, event: object) -> None:
            # Skip if drag originated in the close button
            if self._down_in_close or self._dragging or not self._bundle_path:
                return
            self._dragging = True

            url = NSURL.fileURLWithPath_(self._bundle_path)
            item = NSDraggingItem.alloc().initWithPasteboardWriter_(url)
            icon = NSWorkspace.sharedWorkspace().iconForFile_(self._bundle_path)
            item.setDraggingFrame_contents_(
                NSMakeRect(-24.0, -24.0, 48.0, 48.0), icon
            )

            session = self.beginDraggingSessionWithItems_event_source_(
                [item], event, self
            )
            if session is not None:
                cb = _on_drag_started_cb
                if cb is not None:
                    cb()

        def mouseUp_(self, event: object) -> None:
            from AppKit import NSCursor
            NSCursor.openHandCursor().set()
            self._dragging = False

            # Close-button hit test (top-right 32×32, flipped coords)
            if self._down_in_close:
                loc = self.convertPoint_fromView_(event.locationInWindow(), None)
                b = self.bounds()
                if loc.x >= b.size.width - 32.0 and loc.y <= 32.0:
                    _dismiss()
            self._down_in_close = False

        # ----------------------------------------------------------------
        # NSDraggingSource protocol
        # ----------------------------------------------------------------

        def draggingSession_sourceOperationMaskForDraggingContext_(
            self, session: object, context: int
        ) -> int:
            return NSDragOperationCopy

        def draggingSession_endedAtPoint_operation_(
            self, session: object, point: object, operation: int
        ) -> None:
            self._dragging = False

    _drag_view_class._cls = ATBGrantDragView
    return ATBGrantDragView


# ---------------------------------------------------------------------------
# ObjC class: ATBGrantWindow
# ---------------------------------------------------------------------------

def _panel_window_class() -> type:
    if hasattr(_panel_window_class, "_cls"):
        return _panel_window_class._cls

    from AppKit import NSPanel

    class ATBGrantPanel(NSPanel):  # type: ignore[misc]
        """NSPanel with NonactivatingPanel mask: clicking this window does NOT
        activate the owning application, so ATBCmder's permission dialog stays
        in whatever z-order it was in before.  Mouse events still arrive normally
        so mouseDragged_ / beginDraggingSessionWithItems works correctly."""

        def canBecomeKeyWindow(self) -> bool:
            return False   # don't steal key from System Settings

        def canBecomeMainWindow(self) -> bool:
            return False

    _panel_window_class._cls = ATBGrantPanel
    return ATBGrantPanel
