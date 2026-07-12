"""
Tests for the thumbnail manager.
"""

import os
import tempfile
from pathlib import Path

import pytest
from PySide6.QtGui import QPixmap

from atbcmder.core.thumbnail_manager import ThumbnailManager, ThumbnailRequest


class TestThumbnailManager:
    def test_creation(self, tmp_path):
        mgr = ThumbnailManager(cache_dir=str(tmp_path))
        assert mgr is not None

    def test_cache_key_deterministic(self, tmp_path):
        req1 = ThumbnailRequest(filepath="/test/img.jpg", size=128, mtime=1.0)
        req2 = ThumbnailRequest(filepath="/test/img.jpg", size=128, mtime=1.0)
        assert req1.cache_key() == req2.cache_key()

    def test_cache_key_different_size(self, tmp_path):
        req1 = ThumbnailRequest(filepath="/test/img.jpg", size=64, mtime=1.0)
        req2 = ThumbnailRequest(filepath="/test/img.jpg", size=128, mtime=1.0)
        assert req1.cache_key() != req2.cache_key()

    def test_get_thumbnail_nonexistent(self, tmp_path):
        mgr = ThumbnailManager(cache_dir=str(tmp_path))
        assert mgr.get_thumbnail("/nonexistent/file.jpg") is None

    def test_is_supported(self):
        assert ThumbnailManager.is_supported("file.jpg") is True
        assert ThumbnailManager.is_supported("file.png") is True
        assert ThumbnailManager.is_supported("file.txt") is False

    def test_clear_cache(self, tmp_path):
        mgr = ThumbnailManager(cache_dir=str(tmp_path))
        # Create a dummy file
        (tmp_path / "dummy.png").write_bytes(b"\x89PNG\r\n\x1a\n")
        mgr.clear_cache()
        assert len(mgr._memory_cache) == 0

    def test_set_max_memory_cache(self, tmp_path):
        mgr = ThumbnailManager(cache_dir=str(tmp_path))
        mgr.set_max_memory_cache(10)
        assert mgr._max_memory == 10

    def test_cancel_pending(self, tmp_path):
        mgr = ThumbnailManager(cache_dir=str(tmp_path))
        # Should not crash
        mgr.cancel_pending("/some/path/")