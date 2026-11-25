"""macOS drag-to-grant authorization helper.

Implements a Cocoa NSDraggingSession that lets the user drag the ATBCmder
.app bundle icon directly into the System Settings privacy permission list
(Full Disk Access, Screen Recording, etc.).

Architecture
------------
Qt widgets cannot initiate a Cocoa drag session natively; they use their own
cross-platform drag mechanism which System Settings does not recognise.  We
therefore:

  1. Obtain the underlying NSView from the Qt widget's window handle.
  2. Build an NSDraggingItem backed by an NSURL (not an NSPasteboardItem)
     so that Cocoa synthesises the full set of pasteboard types the privacy
     list needs — ``public.file-url``, ``NSFilenamesPboardType``, and the
     legacy ``Apple URL pasteboard type`` — ensuring acceptance on both
     macOS 12 (which still uses the legacy NSTableView-based list) and
     macOS 13-15.
  3. Call [NSView beginDraggingSessionWithItems:event:source:] to hand off
     to Cocoa's drag machinery.

NSEvent retrieval strategy
--------------------------
PySide6's QMouseEvent does NOT expose a nativeEvent() method.  We instead:

  1. Try ``NSApp.currentEvent()`` — this is the event Cocoa is currently
     processing, and for a mouse-drag it will be a left-mouse-dragged event
     at exactly the right location.  This is the preferred path.
  2. Synthesise a ``NSEventTypeLeftMouseDragged`` event at the mouse's current
     screen position (converted to window coordinates) as a reliable fallback.

Bundle path detection
---------------------
In production the path comes from ``NSBundle.mainBundle().bundlePath()``.
In development (bare interpreter, no .app) we probe ``/Applications/ATBCmder.app``
so that developers can exercise the drag UI without packaging first.

Compatibility
-------------
``beginDraggingSessionWithItems:event:source:`` is available since OS X 10.7;
works unmodified on macOS 12 and later.

Availability guard
------------------
``is_drag_grant_available()`` checks that:
  - we are on macOS (sys.platform == "darwin")
  - PyObjC (AppKit) is importable
  - a valid .app bundle path can be found (packaged OR in /Applications)

If any check fails, callers should fall back to the existing
``open_full_disk_access_settings()`` approach.
"""
from __future__ import annotations

import logging
import sys
from pathlib import Path

logger = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# Known installation path for dev-mode probe
# ---------------------------------------------------------------------------
_DEV_PROBE_PATH = Path("/Applications/ATBCmder.app")


# ---------------------------------------------------------------------------
# Public availability check
# ---------------------------------------------------------------------------

def is_drag_grant_available() -> bool:
    """Return True if the drag-to-grant UX can be offered on this machine."""
    if sys.platform != "darwin":
        return False
    try:
        import AppKit  # noqa: F401
        import objc    # noqa: F401
    except ImportError:
        return False
    bundle = get_app_bundle_path()
    return bundle is not None and bundle.exists()


def get_app_bundle_path() -> Path | None:
    """Return the .app bundle path to use as the drag payload.

    Priority:
    1. NSBundle.mainBundle() when running inside a packaged .app.
    2. Walk up sys.executable parents looking for a .app suffix.
    3. Dev-mode probe: /Applications/ATBCmder.app (facilitates debugging).

    Returns None only when none of the above yield an existing path.
    """
    # --- 1. NSBundle (production / packaged app) ---
    try:
        import AppKit
        bundle = AppKit.NSBundle.mainBundle()
        bundle_path = bundle.bundlePath()
        if bundle_path and bundle_path.endswith(".app"):
            p = Path(bundle_path)
            if p.exists():
                return p
    except Exception as exc:  # pragma: no cover
        logger.debug("NSBundle.mainBundle lookup skipped: %s", exc)

    # --- 2. Walk up from the Python executable ---
    exe = Path(sys.executable).resolve()
    for parent in exe.parents:
        if parent.suffix == ".app" and parent.exists():
            return parent

    # --- 3. Dev-mode probe ---
    if _DEV_PROBE_PATH.exists():
        return _DEV_PROBE_PATH

    return None


# ---------------------------------------------------------------------------
# NSDraggingSource protocol implementation
# ---------------------------------------------------------------------------

def _make_drag_source_class() -> type:  # type: ignore[return]
    """Lazily create and cache a minimal ObjC class satisfying NSDraggingSource."""
    import objc
    import AppKit

    if hasattr(_make_drag_source_class, "_cls"):
        return _make_drag_source_class._cls  # type: ignore[attr-defined]

    class ATBDragSource(AppKit.NSObject):  # type: ignore[misc]
        """Minimal NSDraggingSource for a one-shot .app-icon drag."""

        @objc.python_method
        def draggingSession_sourceOperationMaskForDraggingContext_(
            self, session: object, context: int
        ) -> int:
            # NSDragOperationCopy = 1
            return 1

        @objc.python_method
        def draggingSession_endedAtPoint_operation_(
            self, session: object, point: object, operation: int
        ) -> None:
            pass

    _make_drag_source_class._cls = ATBDragSource  # type: ignore[attr-defined]
    return ATBDragSource


# ---------------------------------------------------------------------------
# Public: begin the drag session
# ---------------------------------------------------------------------------

def begin_drag_to_grant(qt_widget: object, qt_mouse_event: object) -> bool:
    """Initiate a Cocoa drag session carrying the ATBCmder .app bundle URL.

    ``qt_widget``      — the QWidget from which the drag originates.
    ``qt_mouse_event`` — the QMouseEvent that triggered the drag (used to
                         obtain timing for the NSEvent lookup).

    Returns True if the session was successfully started, False on any error.
    Fire-and-forget: we cannot observe whether System Settings accepted the drop.
    """
    if not is_drag_grant_available():
        return False

    try:
        return _begin_drag(qt_widget, qt_mouse_event)
    except Exception as exc:  # pragma: no cover
        import logging
        logging.getLogger(__name__).warning("drag-to-grant failed: %s", exc, exc_info=True)
        return False


def _begin_drag(qt_widget: object, qt_mouse_event: object) -> bool:
    import objc
    import AppKit

    # ------------------------------------------------------------------ #
    # 1. Resolve the .app bundle path
    # ------------------------------------------------------------------ #
    bundle_path = get_app_bundle_path()
    if bundle_path is None:
        return False

    # ------------------------------------------------------------------ #
    # 2. Build the NSDraggingItem using NSURL as the pasteboardWriter.
    #
    #    Using NSURL directly (rather than a hand-crafted NSPasteboardItem)
    #    is critical for macOS 12 compatibility: Cocoa automatically adds
    #    NSFilenamesPboardType and other legacy types that the macOS 12
    #    System Settings privacy list (still using NSTableView) requires.
    # ------------------------------------------------------------------ #
    bundle_url = AppKit.NSURL.fileURLWithPath_(str(bundle_path))
    dragging_item = AppKit.NSDraggingItem.alloc().initWithPasteboardWriter_(bundle_url)

    # Set the drag image to the .app's icon at 64×64 pt.
    # draggingFrame origin is in the source NSView's coordinate space.
    # We centre the image on (0, 0) so it follows the cursor naturally.
    icon = AppKit.NSWorkspace.sharedWorkspace().iconForFile_(str(bundle_path))
    drag_frame = AppKit.NSMakeRect(-32.0, -32.0, 64.0, 64.0)
    dragging_item.setDraggingFrame_contents_(drag_frame, icon)

    # ------------------------------------------------------------------ #
    # 3. Obtain the underlying NSView from the Qt widget
    # ------------------------------------------------------------------ #
    win_id = int(qt_widget.winId())
    if win_id <= 4096:
        return False
    ns_view = objc.objc_object(c_void_p=win_id)

    # ------------------------------------------------------------------ #
    # 4. Obtain an NSEvent suitable for starting the drag session
    # ------------------------------------------------------------------ #
    ns_event = _get_nsevent_for_drag(ns_view)
    if ns_event is None:
        return False

    # ------------------------------------------------------------------ #
    # 5. Create the drag source and start the session
    # ------------------------------------------------------------------ #
    DragSource = _make_drag_source_class()
    source = DragSource.alloc().init()

    session = ns_view.beginDraggingSessionWithItems_event_source_(
        [dragging_item], ns_event, source
    )
    if session is not None:
        session.setDraggingFormation_(0)  # NSDraggingFormationDefault
    return session is not None


def _get_nsevent_for_drag(ns_view: object) -> object | None:
    """Return an NSEvent suitable for starting a drag session.

    Strategy:
    1. NSApp.currentEvent() — the event Cocoa is currently dispatching.
       When a Qt mouseMoveEvent fires inside a left-drag, this is exactly
       the NSEvent we want (type=LeftMouseDragged, correct location/window).
    2. Synthesise a LeftMouseDragged event at the current cursor screen
       position converted to the source window's coordinate space.
    """
    import AppKit

    # --- Strategy 1: use the event Cocoa is currently processing ---
    try:
        current = AppKit.NSApp.currentEvent()
        if current is not None:
            # Accept only mouse events; ignore keyboard/scroll etc.
            event_type = current.type()
            # NSEventTypeLeftMouseDown=1, Dragged=6, LeftMouseDragged=6 (old API =6)
            # NSEventType mouse range: 1..6 and 25..26 (tablet etc.)
            if 1 <= int(event_type) <= 6:
                return current
    except Exception as exc:
        logger.debug("NSApp.currentEvent lookup skipped: %s", exc)

    # --- Strategy 2: synthesise at current cursor position ---
    try:
        screen_loc = AppKit.NSEvent.mouseLocation()
        win = ns_view.window() if hasattr(ns_view, "window") else None
        if win is not None:
            # Convert from screen coordinates to window coordinates
            win_frame = win.frame()
            loc_in_win = AppKit.NSMakePoint(
                screen_loc.x - win_frame.origin.x,
                screen_loc.y - win_frame.origin.y,
            )
            window_number = win.windowNumber()
        else:
            loc_in_win = screen_loc
            window_number = 0

        # NSEventTypeLeftMouseDragged = 6 (both old and new API)
        return AppKit.NSEvent.mouseEventWithType_location_modifierFlags_timestamp_windowNumber_context_eventNumber_clickCount_pressure_(
            6,              # NSEventTypeLeftMouseDragged
            loc_in_win,
            0,              # modifierFlags
            0.0,            # timestamp
            window_number,
            None,           # graphicsContext (deprecated, pass nil)
            0,              # eventNumber
            1,              # clickCount
            1.0,            # pressure
        )
    except Exception:
        return None
