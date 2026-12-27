import os
import stat
from pathlib import Path
import pytest

from atbcmder.core.session_manager import (
    SessionManager,
    SessionState,
    PanelState,
    TabState,
)


def test_session_serialization(tmp_path: Path) -> None:
    test_file = tmp_path / "test_session.xml"
    SessionManager.SESSION_FILE = test_file

    state = SessionState(
        window_x=10,
        window_y=20,
        window_width=800,
        window_height=600,
        maximized=False,
        splitter_ratio=0.5,
        left=PanelState(tabs=[TabState("/tmp", "brief", 0, "asc")], active_tab=0),
        right=PanelState(tabs=[TabState("/var", "normal", 1, "desc")], active_tab=0),
    )
    SessionManager.save(state)

    assert test_file.exists()

    loaded = SessionManager.load()
    assert loaded is not None
    assert loaded.window_x == 10
    assert loaded.window_y == 20
    assert loaded.window_width == 800
    assert loaded.window_height == 600
    assert loaded.maximized is False
    assert loaded.splitter_ratio == 0.5
    assert len(loaded.left.tabs) == 1
    assert loaded.left.tabs[0].path == "/tmp"
    assert loaded.left.tabs[0].view_mode == "brief"
    assert loaded.left.tabs[0].sort_col == 0
    assert loaded.left.tabs[0].sort_order == "asc"
    assert loaded.left.active_tab == 0

    assert len(loaded.right.tabs) == 1
    assert loaded.right.tabs[0].path == "/var"
    assert loaded.right.tabs[0].view_mode == "normal"
    assert loaded.right.tabs[0].sort_col == 1
    assert loaded.right.tabs[0].sort_order == "desc"
    assert loaded.right.active_tab == 0


def test_load_missing_file(tmp_path: Path) -> None:
    SessionManager.SESSION_FILE = tmp_path / "missing.xml"
    assert SessionManager.load() is None


def test_none_window_coordinates(tmp_path: Path) -> None:
    test_file = tmp_path / "none_coords.xml"
    SessionManager.SESSION_FILE = test_file

    state = SessionState(
        window_x=None,
        window_y=None,
        window_width=1024,
        window_height=768,
        maximized=True,
        splitter_ratio=0.6,
        left=PanelState(tabs=[TabState("/tmp", "normal", 0, "asc")], active_tab=0),
        right=PanelState(tabs=[TabState("/var", "normal", 0, "asc")], active_tab=0),
    )
    SessionManager.save(state)
    assert test_file.exists()

    loaded = SessionManager.load()
    assert loaded is not None
    assert loaded.window_x is None
    assert loaded.window_y is None
    assert loaded.window_width == 1024
    assert loaded.window_height == 768
    assert loaded.maximized is True
    assert loaded.splitter_ratio == 0.6


def test_vfs_path_and_nonexistent_path_fallback(tmp_path: Path) -> None:
    test_file = tmp_path / "fallback_paths.xml"
    SessionManager.SESSION_FILE = test_file

    non_existent = "/path/that/does/not/exist/at/all/123456"
    vfs_path = "vfs://archive/subpath"

    state = SessionState(
        window_x=0,
        window_y=0,
        window_width=800,
        window_height=600,
        maximized=False,
        splitter_ratio=0.5,
        left=PanelState(tabs=[TabState(non_existent, "normal", 0, "asc")], active_tab=0),
        right=PanelState(tabs=[TabState(vfs_path, "brief", 2, "desc")], active_tab=0),
    )
    SessionManager.save(state)

    loaded = SessionManager.load()
    assert loaded is not None
    # Non-existent non-VFS path should fall back to home directory
    assert loaded.left.tabs[0].path == str(Path.home())
    # VFS path should be preserved even though it doesn't exist on local disk
    assert loaded.right.tabs[0].path == vfs_path
    assert loaded.right.tabs[0].view_mode == "brief"
    assert loaded.right.tabs[0].sort_col == 2
    assert loaded.right.tabs[0].sort_order == "desc"


def test_invalid_active_tab_and_empty_tabs_fallback(tmp_path: Path) -> None:
    test_file = tmp_path / "tab_bounds.xml"
    SessionManager.SESSION_FILE = test_file

    xml_content = """<?xml version='1.0' encoding='utf-8'?>
<SESSION app_version="1.0.0">
  <window>
    <width>1200</width>
    <height>800</height>
    <maximized>false</maximized>
    <splitter_ratio>0.5</splitter_ratio>
  </window>
  <left active_tab="99">
    <tab>
      <path>/tmp</path>
      <view_mode>normal</view_mode>
      <sort_col>0</sort_col>
      <sort_order>asc</sort_order>
    </tab>
  </left>
  <right active_tab="-1">
  </right>
</SESSION>
"""
    test_file.write_text(xml_content, encoding="utf-8")

    loaded = SessionManager.load()
    assert loaded is not None
    # Left panel active_tab 99 out of bounds -> clamped to 0
    assert loaded.left.active_tab == 0
    assert len(loaded.left.tabs) == 1
    assert loaded.left.tabs[0].path == "/tmp"

    # Right panel had no tabs -> defaults to 1 tab at Path.home() and active_tab 0
    assert loaded.right.active_tab == 0
    assert len(loaded.right.tabs) == 1
    assert loaded.right.tabs[0].path == str(Path.home())


def test_corrupt_xml_file(tmp_path: Path) -> None:
    test_file = tmp_path / "corrupt.xml"
    SessionManager.SESSION_FILE = test_file
    test_file.write_text("<invalid xml><<<<", encoding="utf-8")

    assert SessionManager.load() is None


def test_file_permissions(tmp_path: Path) -> None:
    test_file = tmp_path / "perm_session.xml"
    SessionManager.SESSION_FILE = test_file

    state = SessionState(
        window_x=100,
        window_y=100,
        window_width=800,
        window_height=600,
        maximized=False,
        splitter_ratio=0.5,
        left=PanelState(tabs=[TabState("/tmp", "normal", 0, "asc")], active_tab=0),
        right=PanelState(tabs=[TabState("/var", "normal", 0, "asc")], active_tab=0),
    )
    SessionManager.save(state)
    assert test_file.exists()

    mode = stat.S_IMODE(os.stat(test_file).st_mode)
    assert mode == 0o600


def test_flat_view_and_tree_mode_serialization(tmp_path: Path) -> None:
    test_file = tmp_path / "flat_tree_session.xml"
    SessionManager.SESSION_FILE = test_file

    state = SessionState(
        window_x=10,
        window_y=20,
        window_width=800,
        window_height=600,
        maximized=False,
        splitter_ratio=0.5,
        left=PanelState(tabs=[TabState("/tmp", "brief", 0, "asc", flat_view=True, tree_mode="split")], active_tab=0),
        right=PanelState(tabs=[TabState("/var", "thumbnail", 1, "desc", flat_view=False, tree_mode="tree_only")], active_tab=0),
    )
    SessionManager.save(state)

    loaded = SessionManager.load()
    assert loaded is not None
    assert loaded.left.tabs[0].flat_view is True
    assert loaded.left.tabs[0].tree_mode == "split"
    assert loaded.right.tabs[0].flat_view is False
    assert loaded.right.tabs[0].tree_mode == "tree_only"


def test_tab_column_widths_round_trip(tmp_path: Path) -> None:
    test_file = tmp_path / "col_widths_session.xml"
    SessionManager.SESSION_FILE = test_file

    state = SessionState(
        window_x=10,
        window_y=20,
        window_width=800,
        window_height=600,
        maximized=False,
        splitter_ratio=0.5,
        left=PanelState(
            tabs=[
                TabState("/tmp", "normal", 0, "asc", column_widths={"name": 345, "size": 110}),
                TabState("/var", "normal", 0, "asc", column_widths={}),
            ],
            active_tab=0,
        ),
        right=PanelState(
            tabs=[TabState("/tmp", "normal", 0, "asc", column_widths={"modified": 180})],
            active_tab=0,
        ),
    )
    SessionManager.save(state)

    loaded = SessionManager.load()
    assert loaded is not None
    assert loaded.left.tabs[0].column_widths == {"name": 345, "size": 110}
    assert loaded.left.tabs[1].column_widths == {}
    assert loaded.right.tabs[0].column_widths == {"modified": 180}

    xml_text = test_file.read_text(encoding="utf-8")
    assert xml_text.count("<column_widths>") == 2


def test_tab_column_widths_backward_compat_and_invalid_entries(tmp_path: Path) -> None:
    test_file = tmp_path / "legacy_and_bad_widths.xml"
    SessionManager.SESSION_FILE = test_file

    test_file.write_text(
        """<?xml version='1.0' encoding='utf-8'?>
<SESSION app_version="4.0.0">
  <window>
    <width>1200</width>
    <height>800</height>
    <maximized>false</maximized>
    <splitter_ratio>0.5</splitter_ratio>
  </window>
  <left active_tab="0">
    <tab>
      <path>/tmp</path>
      <view_mode>normal</view_mode>
      <sort_col>0</sort_col>
      <sort_order>asc</sort_order>
    </tab>
    <tab>
      <path>/tmp</path>
      <view_mode>normal</view_mode>
      <sort_col>0</sort_col>
      <sort_order>asc</sort_order>
      <column_widths>
        <col name="name" width="280"/>
        <col name="" width="100"/>
        <col name="ext" width="0"/>
        <col name="size" width="-50"/>
        <col name="modified" width="abc"/>
        <col name="owner"/>
      </column_widths>
    </tab>
  </left>
  <right active_tab="0">
    <tab>
      <path>/tmp</path>
      <view_mode>normal</view_mode>
      <sort_col>0</sort_col>
      <sort_order>asc</sort_order>
    </tab>
  </right>
</SESSION>
""",
        encoding="utf-8",
    )

    loaded = SessionManager.load()
    assert loaded is not None
    assert loaded.left.tabs[0].column_widths == {}
    assert loaded.left.tabs[1].column_widths == {"name": 280}
    assert loaded.right.tabs[0].column_widths == {}
