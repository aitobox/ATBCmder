"""Regression tests (xfail) for confirmed P0 security and VFS findings (2026-11-23)."""
from __future__ import annotations

import os
import tempfile
from pathlib import Path
from unittest.mock import MagicMock

import pytest

from atbcmder.core.config import Config
from atbcmder.core.file_associations import substitute_tokens
from atbcmder.core.llm_config import LlmConfig, redacted_llm_xml
from atbcmder.vfs.base_network import RemoteEntry
from atbcmder.vfs.network_transfer import NetworkTransferWorker
from atbcmder.vfs.sevenzip_fs import SevenZipFileSystem


def test_p0_01_substitute_tokens_composite_double_quotes() -> None:
    cmd = substitute_tokens('sh -c "open %f"', "/tmp/$(id).txt")
    # Wrapping with single quotes inside outer double quotes still executes $(id) in sh.
    assert "'" not in cmd.split('"')[1] or "\\$" in cmd


def test_p0_04_redacted_llm_xml_strips_value_attribute(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    cfg_dir = tmp_path / "cfg"
    cfg_dir.mkdir()
    monkeypatch.setenv("ATBCMDER_CONFIG_PATH", str(cfg_dir))
    monkeypatch.setattr("atbcmder.core.config._CONFIG_DIR", cfg_dir)
    monkeypatch.setattr("atbcmder.core.llm_config._store_secrets", lambda *a, **kw: False)
    monkeypatch.setattr("atbcmder.core.llm_config._load_secrets", lambda *a, **kw: None)

    LlmConfig._instance = None
    try:
        llm = LlmConfig()
        llm.set("gemini_api_key", "AIzaSySecretKey12345")
        llm.save()
        xml_path = cfg_dir / "atbllm.xml"
        assert "AIzaSySecretKey12345" in xml_path.read_text(encoding="utf-8")

        redacted = redacted_llm_xml(xml_path)
        assert redacted is not None
        assert b"AIzaSySecretKey12345" not in redacted
    finally:
        LlmConfig._instance = None


def test_p0_11_vfs_to_local_broken_symlink_triggers_conflict(tmp_path: Path) -> None:
    src_file = tmp_path / "remote_src.txt"
    src_file.write_bytes(b"new-content")
    dest_dir = tmp_path / "dest"
    dest_dir.mkdir()
    broken_link = dest_dir / "target.txt"
    broken_link.symlink_to(tmp_path / "nonexistent_target.txt")
    assert os.path.islink(broken_link) and not os.path.exists(broken_link)

    vfs = MagicMock()
    vfs.stat.return_value = RemoteEntry(name="target.txt", path="/target.txt", is_dir=False, size=11)
    vfs.download.side_effect = lambda rp, lp, **kw: (Path(lp).write_bytes(b"new-content") or True)

    worker = NetworkTransferWorker([], str(dest_dir))
    conflicts: list[tuple[str, str]] = []
    worker._handle_conflict = lambda s, d, **kw: (conflicts.append((s, d)) or ("skip", d))
    worker._copy_or_move_vfs_to_local_recursive(vfs, "/target.txt", str(broken_link), is_move=False)
    assert len(conflicts) == 1


def test_p0_12_transfer_vfs_to_local_rejects_dotdot_top_level(tmp_path: Path) -> None:
    dest_dir = tmp_path / "dest"
    dest_dir.mkdir()
    escaped_file = tmp_path / "pwned.txt"

    vfs = MagicMock()
    vfs.stat.side_effect = lambda p: (
        RemoteEntry(name="..", path="/..", is_dir=True, size=0) if p == "/.."
        else RemoteEntry(name="pwned.txt", path="/../pwned.txt", is_dir=False, size=4)
    )
    vfs.listdir.return_value = [RemoteEntry(name="pwned.txt", path="/../pwned.txt", is_dir=False, size=4)]
    vfs.download.side_effect = lambda rp, lp, **kw: (Path(lp).write_bytes(b"evil") or True)

    worker = NetworkTransferWorker([], str(dest_dir))
    worker._transfer_vfs_to_local(vfs, "/..", str(dest_dir))
    assert not escaped_file.exists()


@pytest.mark.xfail(strict=True, reason="P0-13: SevenZipFileSystem._open calls removed py7zr.SevenZipFile.read() and close() calls missing super().close()")
def test_p0_13_sevenzip_fs_open_and_close_work(tmp_path: Path) -> None:
    import py7zr

    archive_path = tmp_path / "sample.7z"
    with py7zr.SevenZipFile(archive_path, "w") as sz:
        sz.writestr(b"hello 7z", "hello.txt")

    fs = SevenZipFileSystem(str(archive_path))
    try:
        with fs._open("/hello.txt", "rb") as stream:
            assert stream.read() == b"hello 7z"
    finally:
        fs.close()
    assert isinstance(Config, type) and tempfile.gettempdir()
