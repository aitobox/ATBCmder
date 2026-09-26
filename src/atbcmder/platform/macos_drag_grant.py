"""macOS drag-to-grant authorization helper.

Implements a Cocoa NSDraggingSession that lets the user drag the ATBCmder
.app bundle icon directly into the System Settings privacy permission list
(Full Disk Access, Screen Recording, etc.).

This is the *nicer* UX path: instead of navigating to System Settings and
clicking [+], the user simply drags the floating panel's icon onto the list.

Architecture
------------
Qt widgets cannot initiate a Cocoa drag session natively; they use their own
cross-platform drag mechanism which System Settings does not recognise.  We
therefore:

  1. Obtain the underlying NSView from the Qt widget's window handle.
  2. Build an NSPasteboardItem carrying the .app bundle path as
     "public.file-url" (the UTType System Settings expects).
  3. Call [NSView beginDraggingSessionWithItems:event:source:] to hand off
     to Cocoa's drag machinery.

The dragging source object (``_DragSource``) is a minimal ObjC class created
at runtime via PyObjC to satisfy the NSDraggingSource protocol.

Compatibility
-------------
``beginDraggingSessionWithItems:event:source:`` is available since OS X 10.7;
the technique works on macOS 12 and later without any API stubs.

Availability guard
------------------
``is_drag_grant_available()`` checks that:
  - we are on macOS (sys.platform == "darwin")
  - PyObjC (AppKit) is importable
  - the app bundle path looks like a real .app directory

If any check fails, callers should fall back to the existing
``open_full_disk_access_settings()`` approach.
"""
from __future__ import annotations

import sys
from pathlib import Path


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
    """Return the .app bundle path for the running ATBCmder process.

    Returns None when the process is not running inside a .app bundle
    (e.g. during development without packaging).
    """
    try:
        import AppKit
        bundle = AppKit.NSBundle.mainBundle()
        bundle_path = bundle.bundlePath()
        if bundle_path and bundle_path.endswith(".app"):
            return Path(bundle_path)
    except Exception:  # pragma: no cover
        pass

    # Fallback: walk up from the executable looking for *.app
    exe = Path(sys.executable).resolve()
    for parent in exe.parents:
        if parent.suffix == ".app":
            return parent
    return None


# ---------------------------------------------------------------------------
# NSDraggingSource protocol implementation
# ---------------------------------------------------------------------------

def _make_drag_source_class() -> type:  # type: ignore[return]
    """Lazily create and cache a minimal ObjC class that satisfies
    NSDraggingSource (required by beginDraggingSessionWithItems:event:source:).
    """
    import objc
    import AppKit

    # Build the class only once per interpreter session
    if hasattr(_make_drag_source_class, "_cls"):
        return _make_drag_source_class._cls  # type: ignore[attr-defined]

    class ATBDragSource(AppKit.NSObject):  # type: ignore[misc]
        """Minimal NSDraggingSource for a one-shot app-icon drag."""

        # Required: return the allowed drag operations
        @objc.python_method
        def draggingSession_sourceOperationMaskForDraggingContext_(
            self, session: object, context: int
        ) -> int:
            # NSDragOperationCopy = 1
            return 1  # NSDragOperationCopy

        # Called when the drag session ends
        @objc.python_method
        def draggingSession_endedAtPoint_operation_(
            self, session: object, point: object, operation: int
        ) -> None:
            pass  # nothing to clean up

    _make_drag_source_class._cls = ATBDragSource  # type: ignore[attr-defined]
    return ATBDragSource


# ---------------------------------------------------------------------------
# Public: begin the drag session
# ---------------------------------------------------------------------------

def begin_drag_to_grant(qt_widget: object, qt_mouse_event: object) -> bool:
    """Initiate a Cocoa drag session carrying the ATBCmder .app bundle URL.

    ``qt_widget``     — the QWidget from which the drag originates (used to
                        obtain the underlying NSView).
    ``qt_mouse_event``— the QMouseEvent that triggered the drag (used to
                        extract the native NSEvent for Cocoa).

    Returns True if the session was successfully started, False on any error.
    The function is intentionally fire-and-forget; the actual drop outcome
    (whether System Settings accepted it) cannot be observed from this side.
    """
    if not is_drag_grant_available():
        return False

    try:
        return _begin_drag(qt_widget, qt_mouse_event)
    except Exception as exc:  # pragma: no cover
        import logging
        logging.getLogger(__name__).warning("drag-to-grant failed: %s", exc)
        return False


def _begin_drag(qt_widget: object, qt_mouse_event: object) -> bool:
    import objc
    import AppKit
    from PySide6.QtCore import QPoint

    # ------------------------------------------------------------------ #
    # 1. Resolve the .app bundle path and build the pasteboard item
    # ------------------------------------------------------------------ #
    bundle_path = get_app_bundle_path()
    if bundle_path is None:
        return False

    bundle_url = AppKit.NSURL.fileURLWithPath_(str(bundle_path))

    pasteboard_item = AppKit.NSPasteboardItem.alloc().init()
    pasteboard_item.setString_forType_(
        bundle_url.absoluteString(),
        "public.file-url",
    )

    # ------------------------------------------------------------------ #
    # 2. Build the NSDraggingItem with the .app's icon as the drag image
    # ------------------------------------------------------------------ #
    dragging_item = AppKit.NSDraggingItem.alloc().initWithPasteboardWriter_(
        pasteboard_item
    )

    # Use the app's icon as the drag image (64 × 64 pt)
    icon = AppKit.NSWorkspace.sharedWorkspace().iconForFile_(str(bundle_path))
    icon_size = AppKit.NSMakeSize(64, 64)

    # The item frame is relative to the source view; centre it on the cursor
    drag_frame = AppKit.NSMakeRect(-32, -32, 64, 64)
    dragging_item.setDraggingFrame_contents_(drag_frame, icon)

    # ------------------------------------------------------------------ #
    # 3. Obtain the underlying NSView from the Qt widget
    # ------------------------------------------------------------------ #
    # winId() returns a sip.voidptr on macOS; cast to NSView via objc
    win_id = qt_widget.winId()
    ns_view = objc.objc_object(c_void_p=int(win_id))

    # ------------------------------------------------------------------ #
    # 4. Obtain the native NSEvent from the Qt mouse event
    # ------------------------------------------------------------------ #
    # PySide6 wraps the native event; extract via nativeEvent or reconstruct
    # a synthetic one at the cursor position.
    ns_event = _get_nsevent_for_drag(ns_view, qt_mouse_event)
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
        # NSDragOperationCopy mask
        session.setDraggingFormation_(0)  # NSDraggingFormationDefault
    return session is not None


def _get_nsevent_for_drag(
    ns_view: object, qt_mouse_event: object
) -> object | None:
    """Return an NSEvent suitable for starting a drag session.

    We prefer the native event embedded in the Qt mouse event.  If we cannot
    extract it we synthesise a minimal left-mouse-dragged event at the current
    cursor position, which is sufficient for Cocoa to accept as the trigger.
    """
    import AppKit

    # Try to get the native NSEvent directly (works when Qt forwards it)
    try:
        native = qt_mouse_event.nativeEvent(b"")
        if native is not None and native[0]:
            return native[0]
    except Exception:
        pass

    # Synthesise: create a left-mouse-dragged event at the current mouse pos
    try:
        mouse_loc = AppKit.NSEvent.mouseLocation()
        ns_event = AppKit.NSEvent.mouseEventWithType_location_modifierFlags_timestamp_windowNumber_context_eventNumber_clickCount_pressure_(
            # NSEventTypeLeftMouseDragged = 7
            7,
            mouse_loc,
            0,
            0.0,
            0,
            None,
            0,
            1,
            1.0,
        )
        return ns_event
    except Exception:
        return None
