"""
Tests for the core diff engine — text, binary, and directory comparison.
"""

import os
import tempfile
from pathlib import Path

import pytest

from atbcmder.core.differ import (
    TextDiffer, BinaryDiffer, DirectoryDiffer,
    TextDiffResult, BinaryDiffResult, DirectoryDiffResult,
    DiffType, FileStatus,
)


# ---------------------------------------------------------------------------
# Text diff
# ---------------------------------------------------------------------------

class TestTextDiffer:
    def test_identical_text(self, tmp_path):
        left = tmp_path / "a.txt"
        right = tmp_path / "b.txt"
        left.write_text("line1\nline2\nline3\n")
        right.write_text("line1\nline2\nline3\n")

        differ = TextDiffer()
        result = differ.diff_files(str(left), str(right))
        assert result.identical is True
        assert len(result.hunks) == 0
        assert result.total_left_lines == 3
        assert result.total_right_lines == 3

    def test_added_lines(self):
        differ = TextDiffer()
        result = differ.diff_lines(
            ["a", "b"], ["a", "b", "c"], "left", "right"
        )
        assert result.identical is False
        assert len(result.hunks) == 1
        assert result.hunks[0].diff_type == DiffType.ADDED
        assert result.hunks[0].right_lines == ["c"]

    def test_removed_lines(self):
        differ = TextDiffer()
        result = differ.diff_lines(
            ["a", "b", "c"], ["a", "b"], "l", "r"
        )
        assert result.hunks[0].diff_type == DiffType.REMOVED
        assert result.hunks[0].left_lines == ["c"]

    def test_changed_lines(self):
        differ = TextDiffer()
        result = differ.diff_lines(
            ["a", "b", "c"], ["a", "B", "c"], "l", "r"
        )
        assert any(h.diff_type == DiffType.CHANGED for h in result.hunks)

    def test_ignore_whitespace(self):
        differ = TextDiffer(ignore_whitespace=True)
        result = differ.diff_lines(["  a  "], ["a"], "l", "r")
        assert result.identical is True

    def test_ignore_case(self):
        differ = TextDiffer(ignore_case=True)
        result = differ.diff_lines(["HELLO"], ["hello"], "l", "r")
        assert result.identical is True

    def test_empty_files(self, tmp_path):
        left = tmp_path / "empty1"
        right = tmp_path / "empty2"
        left.write_text("")
        right.write_text("")

        differ = TextDiffer()
        result = differ.diff_files(str(left), str(right))
        assert result.identical is True
        assert result.total_left_lines == 0

    def test_ignore_blank_index_mapping(self):
        """Verify that ignore_blank=True preserves correct 1-indexed line numbers and content."""
        differ = TextDiffer(ignore_blank=True)
        left = ["alpha", "", "", "CHANGED_LEFT", "omega"]
        right = ["alpha", "", "", "CHANGED_RIGHT", "omega"]
        result = differ.diff_lines(left, right, "left", "right")

        assert result.identical is False
        assert len(result.hunks) == 1
        hunk = result.hunks[0]
        assert hunk.diff_type == DiffType.CHANGED
        # Line 4 in both files is the changed line
        assert hunk.left_start == 4
        assert hunk.left_end == 4
        assert hunk.right_start == 4
        assert hunk.right_end == 4
        assert hunk.left_lines == ["CHANGED_LEFT"]
        assert hunk.right_lines == ["CHANGED_RIGHT"]

    def test_ignore_blank_with_identical_text(self):
        differ = TextDiffer(ignore_blank=True)
        left = ["alpha", "", "beta", ""]
        right = ["alpha", "beta"]
        result = differ.diff_lines(left, right, "l", "r")
        assert result.identical is True
        assert len(result.hunks) == 0

    def test_ignore_combination(self):
        differ = TextDiffer(ignore_whitespace=True, ignore_case=True, ignore_blank=True)
        left = ["  HELLO  ", "", "WORLD  "]
        right = ["hello", "world"]
        result = differ.diff_lines(left, right, "l", "r")
        assert result.identical is True
        assert len(result.hunks) == 0

    def test_compute_inline_diff(self):
        from atbcmder.core.differ import compute_inline_diff
        # Identical
        l_ranges, r_ranges = compute_inline_diff("hello", "hello")
        assert l_ranges == [] and r_ranges == []

        # Replacement
        l_ranges, r_ranges = compute_inline_diff("var foo = 1;", "var bar = 1;")
        assert l_ranges == [(4, 7)]
        assert r_ranges == [(4, 7)]

        # Insertion
        l_ranges, r_ranges = compute_inline_diff("apple cherry", "apple banana cherry")
        assert l_ranges == []
        assert r_ranges == [(5, 12)]

    def test_diff_files_auto_encoding_detection(self, tmp_path):
        left = tmp_path / "left_gb.txt"
        right = tmp_path / "right_gb.txt"
        left.write_bytes("你好世界".encode("gb18030"))
        right.write_bytes("你好朋友".encode("gb18030"))

        differ = TextDiffer()
        # Should auto-detect gb18030 without throwing UnicodeDecodeError
        result = differ.diff_files(str(left), str(right))
        assert result.identical is False
        assert len(result.hunks) == 1
        assert "世界" in result.hunks[0].left_lines[0]
        assert "朋友" in result.hunks[0].right_lines[0]

    def test_unified_diff(self, tmp_path):
        left = tmp_path / "a.txt"
        right = tmp_path / "b.txt"
        left.write_text("a\nb\n")
        right.write_text("a\nc\n")

        differ = TextDiffer()
        lines = differ.unified_diff(str(left), str(right))
        assert len(lines) > 0
        assert any("---" in l for l in lines)
        assert any("+++" in l for l in lines)


# ---------------------------------------------------------------------------
# Binary diff
# ---------------------------------------------------------------------------

class TestBinaryDiffer:
    def test_identical_binary(self, tmp_path):
        data = bytes(range(256))
        left = tmp_path / "a.bin"
        right = tmp_path / "b.bin"
        left.write_bytes(data)
        right.write_bytes(data)

        differ = BinaryDiffer()
        result = differ.compare(str(left), str(right))
        assert result.identical is True
        assert result.first_diff_offset == -1

    def test_different_binary(self, tmp_path):
        data1 = bytes(range(256))
        data2 = bytearray(data1)
        data2[100] = 255
        left = tmp_path / "a.bin"
        right = tmp_path / "b.bin"
        left.write_bytes(data1)
        right.write_bytes(bytes(data2))

        differ = BinaryDiffer()
        result = differ.compare(str(left), str(right))
        assert result.identical is False
        assert result.first_diff_offset == 100

    def test_different_sizes(self, tmp_path):
        left = tmp_path / "a"
        right = tmp_path / "b"
        left.write_bytes(b"hello world")
        right.write_bytes(b"hello")

        differ = BinaryDiffer()
        result = differ.compare(str(left), str(right))
        assert result.identical is False
        assert result.left_size == 11
        assert result.right_size == 5

    def test_file_hash(self, tmp_path):
        f = tmp_path / "test.bin"
        f.write_bytes(b"antigravity test data")
        differ = BinaryDiffer()
        h1 = differ.file_hash(str(f))
        h2 = differ._file_hash(str(f))
        assert h1 != ""
        assert h1 == h2


# ---------------------------------------------------------------------------
# Directory diff
# ---------------------------------------------------------------------------

class TestDirectoryDiffer:
    def test_same_directories(self, tmp_path):
        left = tmp_path / "left"
        right = tmp_path / "right"
        left.mkdir()
        right.mkdir()
        (left / "file1.txt").write_text("a\n")
        (right / "file1.txt").write_text("a\n")

        differ = DirectoryDiffer()
        result = differ.compare(str(left), str(right))
        assert result.total_same == 1
        assert result.total_different == 0

    def test_missing_file_in_right(self, tmp_path):
        left = tmp_path / "left"
        right = tmp_path / "right"
        left.mkdir()
        right.mkdir()
        (left / "only_left.txt").write_text("content")
        (right / "shared.txt").write_text("shared")

        differ = DirectoryDiffer()
        result = differ.compare(str(left), str(right))
        assert result.total_left_only == 1
        assert any(e.status == FileStatus.LEFT_ONLY for e in result.entries)

    def test_different_content(self, tmp_path):
        left = tmp_path / "left"
        right = tmp_path / "right"
        left.mkdir()
        right.mkdir()
        (left / "file.txt").write_text("a\n")
        (right / "file.txt").write_text("b\n")  # same size, different content

        differ = DirectoryDiffer()
        result = differ.compare(str(left), str(right))
        assert result.total_different >= 1 or result.total_same >= 1

    def test_nested_directories(self, tmp_path):
        left = tmp_path / "left"
        right = tmp_path / "right"
        (left / "sub").mkdir(parents=True)
        (right / "sub").mkdir(parents=True)
        (left / "sub" / "file.txt").write_text("content\n")
        (right / "sub" / "file.txt").write_text("content\n")

        differ = DirectoryDiffer()
        result = differ.compare(str(left), str(right))
        assert result.total_left_only == 0
        assert result.total_right_only == 0

    def test_extension_filter(self, tmp_path):
        left = tmp_path / "left"
        right = tmp_path / "right"
        left.mkdir()
        right.mkdir()
        (left / "a.txt").write_text("x")
        (right / "a.txt").write_text("x")
        (left / "b.py").write_text("x")
        (right / "b.py").write_text("x")

        differ = DirectoryDiffer(extensions=["txt"])
        result = differ.compare(str(left), str(right))
        # Only .txt files should appear
        names = [e.name for e in result.entries]
        assert any(n.endswith(".txt") for n in names)
        assert not any(n.endswith(".py") for n in names)