"""
Category 3 Verification Tests: Performance Optimizations.
Stored under timestamped directory tests/codereview/20260804_073500/ as required by audit workflow.
"""
import pytest
from atbcmder.core.differ import TextDiffer
from atbcmder.core.file_ops import CopyMoveWorker
from atbcmder.core.fs_model import FileSystemModel, FileEntry


def test_differ_max_lines_cap():
    differ = TextDiffer()
    assert differ.MAX_DIFF_LINES == 10000


def test_fs_model_batch_extend(qapp):
    model = FileSystemModel()
    model._is_navigation = True
    model._path = "/tmp"
    model._loader_token = 1
    entry1 = FileEntry.virtual("file1.txt", size=100, path="/file1.txt")
    entry2 = FileEntry.virtual("file2.txt", size=200, path="/file2.txt")
    
    initial_all_ref = model._all_entries
    initial_entries_ref = model._entries
    
    model._on_batch([entry1, entry2], "/tmp", 1)
    
    # Verify references are mutated in-place rather than creating new list allocations
    assert model._all_entries is initial_all_ref
    assert model._entries is initial_entries_ref
    assert len(model._entries) == 2
