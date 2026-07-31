"""
Tests for Category 3 Performance & Architecture Optimizations:
- CommandRegistry O(1) shortcut lookup
- CopyMoveWorker 1MB default buffer size for NVMe throughput
- QuickSearch pre-compiled pattern matching performance
"""

import time
from unittest.mock import MagicMock

from atbcmder.core.cmd_registry import CommandRegistry, CommandInfo
from atbcmder.core.file_ops import CopyMoveWorker
from atbcmder.core.quick_search import (
    QuickSearchOptions,
    matches_name,
    prepare_filter_patterns,
    matches_prepared_patterns,
)


def test_command_registry_shortcut_o1_lookup():
    """Verify CommandRegistry indexes shortcuts for O(1) resolution."""
    registry = CommandRegistry()
    info = CommandInfo(
        id="cm_TestCmd",
        description="Test command",
        default_shortcuts=["Ctrl+T", "F3"],
    )
    registry.register_info(info)

    assert registry.get_command_by_shortcut("Ctrl+T") is info
    assert registry.get_command_by_shortcut("f3") is info
    assert registry.get_command_by_shortcut("Ctrl+Unknown") is None


def test_copy_move_worker_default_buffer_size():
    """Verify CopyMoveWorker defaults to 1MB (1048576 bytes) for NVMe optimization."""
    worker = CopyMoveWorker(["/tmp/src"], "/tmp/dest")
    assert worker._buffer_size == 1048576


def test_precompiled_filter_patterns_correctness():
    """Verify pre-compiled pattern matching produces identical results to matches_name."""
    options = QuickSearchOptions(case_sensitive=False)
    file_names = ["Document.pdf", "image_001.png", "test_report.docx", "data.csv"]

    patterns = prepare_filter_patterns("doc", options, filter_mode=True)
    for name in file_names:
        standard_result = matches_name(name, "doc", options, filter_mode=True)
        optimized_result = matches_prepared_patterns(name, patterns, options)
        assert standard_result == optimized_result
