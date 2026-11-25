"""
Category 3 Fixes Tests:
3.1 VFSConfig.load() caches parsed XML by file mtime_ns and path, avoiding redundant disk reads & XML parsing on every ConnectionManager.list_connections() call.
"""

from __future__ import annotations

import os
import time

import pytest

import atbcmder.vfs.vfs_config as vfs_config_mod
from atbcmder.vfs.vfs_config import VFSConfig


def test_vfs_config_load_caches_by_mtime_and_invalidates_on_save(monkeypatch, tmp_path):
    """Repeated VFSConfig.load() calls when atbvfs.xml is unchanged must not re-parse XML from disk."""
    cfg_file = tmp_path / "atbvfs.xml"
    monkeypatch.setattr(vfs_config_mod, "_VFS_CONFIG_FILE", cfg_file)

    vc = VFSConfig()
    vc.set_connections([{"label": "test1", "scheme": "sftp", "host": "h1"}])
    vc.save()

    parse_calls = {"count": 0}
    real_fromstring = vfs_config_mod.defused_ET.fromstring

    def counting_fromstring(data, *args, **kwargs):
        parse_calls["count"] += 1
        return real_fromstring(data, *args, **kwargs)

    monkeypatch.setattr(vfs_config_mod.defused_ET, "fromstring", counting_fromstring)

    # Force a fresh load first by resetting cached mtime
    vc._loaded_mtime_ns = None
    vc.load()
    assert parse_calls["count"] == 1
    assert vc.get_connections()[0]["label"] == "test1"

    # Subsequent load() calls with unchanged file mtime should NOT call ET.fromstring
    vc.load()
    vc.load()
    assert parse_calls["count"] == 1, "Unchanged atbvfs.xml should not be re-parsed on every load()"

    # Modifying and saving via VFSConfig updates the cache and file
    vc.set_connections([{"label": "test2", "scheme": "ftp", "host": "h2"}])
    vc.save()
    vc.load()
    assert vc.get_connections()[0]["label"] == "test2"

    # External file modification (updating mtime_ns) triggers a re-parse on load()
    from atbcmder.core.config import Config
    Config.write_xml(
        cfg_file,
        {"connections": [{"label": "ext3", "scheme": "webdavs", "host": "h3"}]},
        with_meta=False,
        root_tag="VFSCONFIG",
    )
    st = cfg_file.stat()
    os.utime(cfg_file, ns=(st.st_atime_ns, st.st_mtime_ns + 1_000_000))

    vc.load()
    assert parse_calls["count"] == 2
    assert vc.get_connections()[0]["label"] == "ext3"
