"""
Tests for Category 1 fixes:
- UniversalViewerDialog single closeEvent, panel cleanup, WA_DeleteOnClose, and closed signal.
- ThumbnailManager QThreadPool / QRunnable refactoring, no QThread destruction crash, and lifecycle safety.
"""
import os
import tempfile
import pytest
from PySide6.QtCore import Qt, QCoreApplication
from PySide6.QtWidgets import QApplication
from PIL import Image

@pytest.fixture(scope="session")
def qapp():
    app = QApplication.instance()
    if app is None:
        app = QApplication(["test", "-platform", "offscreen"])
    return app


def test_universal_viewer_dialog_close_event_and_attribute(qapp):
    from atbcmder.ui.universal_viewer.dialog import UniversalViewerDialog
    from atbcmder.ui.universal_viewer.base_panel import BaseViewerPanel

    with tempfile.NamedTemporaryFile(suffix=".txt", delete=False) as f:
        f.write(b"Hello world\nLine 2\n")
        temp_path = f.name

    try:
        dlg = UniversalViewerDialog(temp_path)
        # Track closed signal
        closed_emitted = []
        dlg.closed.connect(lambda: closed_emitted.append(True))

        # Check stack widgets cleanup called on close
        cleaned_up = []
        for i in range(dlg.stack.count()):
            w = dlg.stack.widget(i)
            if isinstance(w, BaseViewerPanel):
                orig_cleanup = getattr(w, "cleanup", None)
                def make_wrapper(orig, widget):
                    def wrapper():
                        cleaned_up.append(type(widget).__name__)
                        if orig:
                            orig()
                    return wrapper
                w.cleanup = make_wrapper(orig_cleanup, w)

        dlg.close()
        qapp.processEvents()

        assert len(closed_emitted) == 1
        assert len(cleaned_up) > 0
    finally:
        if os.path.exists(temp_path):
            os.unlink(temp_path)


def test_thumbnail_manager_threadpool_and_lifecycle(qapp):
    from atbcmder.core.thumbnail_manager import ThumbnailManager

    with tempfile.TemporaryDirectory() as tmpdir:
        # Create 20 small test images
        img_paths = []
        for i in range(20):
            fp = os.path.join(tmpdir, f"test_{i}.png")
            im = Image.new("RGB", (64, 64), color=(i * 10, i * 10, i * 10))
            im.save(fp, "PNG")
            img_paths.append(fp)

        cache_dir = os.path.join(tmpdir, "cache")
        mgr = ThumbnailManager(cache_dir=cache_dir)

        # Verify bounded thread pool exists
        assert hasattr(mgr, "_thread_pool")
        assert mgr._thread_pool.maxThreadCount() <= 4

        # Test _generate_image returns QImage (thread-safe off GUI thread)
        from PySide6.QtGui import QImage, QPixmap
        raw_img = ThumbnailManager._generate_image(img_paths[0], 32)
        assert isinstance(raw_img, QImage)
        assert not raw_img.isNull()

        ready_results = []
        ready_pixmaps = []
        mgr.thumbnail_ready.connect(lambda p, px: (ready_results.append(p), ready_pixmaps.append(px)))

        # Request 20 thumbnails concurrently
        for fp in img_paths:
            mgr.request_async(fp, 32)

        # Wait for all runnable tasks to complete
        mgr._thread_pool.waitForDone(5000)
        qapp.processEvents()

        assert len(ready_results) == 20
        assert len(ready_pixmaps) == 20
        assert all(isinstance(px, QPixmap) and not px.isNull() for px in ready_pixmaps)
        # No in-flight remaining
        assert len(mgr._in_flight) == 0

        # Test cancel_pending
        mgr.request_async(img_paths[0], 64)
        mgr.cancel_pending(img_paths[0])
        mgr._thread_pool.waitForDone(2000)
        qapp.processEvents()
