"""Session manager for saving and restoring ATBCmder tabs and window state."""
from __future__ import annotations

import logging
import os
import tempfile
from dataclasses import dataclass, field
from pathlib import Path
from typing import Optional
import xml.etree.ElementTree as ET

import defusedxml.ElementTree as defused_ET

from atbcmder.core.config import config_directory, to_xml_bytes
from atbcmder.core.tab_lock import LOCK_MODES
from atbcmder.core.version_manager import get_current_version
from atbcmder.utils.path_utils import real_home

logger = logging.getLogger(__name__)


@dataclass
class TabState:
    path: str
    view_mode: str
    sort_col: int
    sort_order: str
    flat_view: bool = False
    tree_mode: str = "none"
    lock_mode: str = "normal"
    base_path: str = ""
    column_widths: dict[str, int] = field(default_factory=dict)


@dataclass
class PanelState:
    tabs: list[TabState]
    active_tab: int


@dataclass
class SessionState:
    window_x: Optional[int]
    window_y: Optional[int]
    window_width: int
    window_height: int
    maximized: bool
    splitter_ratio: float
    left: PanelState
    right: PanelState


class SessionManager:
    SESSION_FILE: Path | None = None

    @classmethod
    def session_file(cls) -> Path:
        """Return the active session file path, resolving config_directory dynamically."""
        if cls.SESSION_FILE is not None:
            return cls.SESSION_FILE
        return config_directory() / "atbcmder_session.xml"

    @classmethod
    def save(cls, state: SessionState) -> None:
        session_path = cls.session_file()
        root = ET.Element("SESSION", app_version=get_current_version())

        win = ET.SubElement(root, "window")
        if state.window_x is not None:
            ET.SubElement(win, "x").text = str(state.window_x)
        if state.window_y is not None:
            ET.SubElement(win, "y").text = str(state.window_y)
        ET.SubElement(win, "width").text = str(state.window_width)
        ET.SubElement(win, "height").text = str(state.window_height)
        ET.SubElement(win, "maximized").text = str(state.maximized).lower()
        ET.SubElement(win, "splitter_ratio").text = str(state.splitter_ratio)

        for side, panel_state in [("left", state.left), ("right", state.right)]:
            panel_elem = ET.SubElement(root, side, active_tab=str(panel_state.active_tab))
            for tab in panel_state.tabs:
                tab_elem = ET.SubElement(panel_elem, "tab")
                ET.SubElement(tab_elem, "path").text = tab.path
                ET.SubElement(tab_elem, "view_mode").text = tab.view_mode
                ET.SubElement(tab_elem, "sort_col").text = str(tab.sort_col)
                ET.SubElement(tab_elem, "sort_order").text = tab.sort_order
                ET.SubElement(tab_elem, "flat_view").text = str(tab.flat_view).lower()
                ET.SubElement(tab_elem, "tree_mode").text = tab.tree_mode
                if tab.lock_mode != "normal":
                    ET.SubElement(tab_elem, "lock_mode").text = tab.lock_mode
                    ET.SubElement(tab_elem, "base_path").text = tab.base_path
                valid_widths = {
                    col_name: int(width)
                    for col_name, width in tab.column_widths.items()
                    if isinstance(col_name, str)
                    and col_name
                    and isinstance(width, (int, float))
                    and not isinstance(width, bool)
                    and int(width) > 0
                }
                if valid_widths:
                    widths_elem = ET.SubElement(tab_elem, "column_widths")
                    for col_name, width in valid_widths.items():
                        ET.SubElement(
                            widths_elem,
                            "col",
                            name=col_name,
                            width=str(width),
                        )

        ET.indent(root, space="  ")
        temp_path: str | None = None
        try:
            session_path.parent.mkdir(parents=True, exist_ok=True)
            with tempfile.NamedTemporaryFile(
                dir=session_path.parent,
                prefix=".atbcmder_session_",
                suffix=".tmp",
                delete=False,
            ) as f:
                temp_path = f.name
                if hasattr(os, "fchmod"):
                    os.fchmod(f.fileno(), 0o600)
                else:
                    os.chmod(temp_path, 0o600)
                f.write(to_xml_bytes(root))
                f.flush()
                os.fsync(f.fileno())
            os.replace(temp_path, session_path)
            temp_path = None
        except Exception as e:
            logger.warning("Failed to write session file: %s", e)
            if temp_path:
                try:
                    os.unlink(temp_path)
                except OSError:
                    pass

    @classmethod
    def load(cls) -> Optional[SessionState]:
        session_path = cls.session_file()
        if not session_path.exists():
            return None

        try:
            tree = defused_ET.parse(session_path)
            root = tree.getroot()

            win = root.find("window")
            if win is None:
                return None

            x_elem = win.find("x")
            y_elem = win.find("y")
            window_x = int(x_elem.text) if x_elem is not None and x_elem.text else None
            window_y = int(y_elem.text) if y_elem is not None and y_elem.text else None

            window_width = int(win.findtext("width", "1200"))
            window_height = int(win.findtext("height", "800"))
            maximized = win.findtext("maximized", "false").lower() == "true"
            splitter_ratio = float(win.findtext("splitter_ratio", "0.5"))

            panels: dict[str, PanelState] = {}
            for side in ["left", "right"]:
                panel_elem = root.find(side)
                if panel_elem is None:
                    return None

                active_tab = int(panel_elem.get("active_tab", "0"))
                tabs: list[TabState] = []
                for tab_elem in panel_elem.findall("tab"):
                    path = tab_elem.findtext("path", real_home())
                    if not path.startswith("vfs://") and not os.path.exists(path):
                        path = real_home()
                    view_mode = tab_elem.findtext("view_mode", "normal")
                    sort_col = int(tab_elem.findtext("sort_col", "0"))
                    sort_order = tab_elem.findtext("sort_order", "asc")
                    flat_view = tab_elem.findtext("flat_view", "false").lower() == "true"
                    if view_mode == "flat":
                        flat_view = True
                        view_mode = "normal"
                    tree_mode = tab_elem.findtext("tree_mode", "none")
                    lock_mode = tab_elem.findtext("lock_mode", "normal") or "normal"
                    if lock_mode not in LOCK_MODES:
                        lock_mode = "normal"
                    base_path = tab_elem.findtext("base_path", "") or ""
                    if lock_mode != "normal":
                        # A locked tab reopens on its lock path (DC restores ``LockPath``);
                        # if that vanished, re-lock on the restored path instead.
                        if base_path and (base_path.startswith("vfs://") or os.path.exists(base_path)):
                            path = base_path
                        else:
                            base_path = path
                    else:
                        base_path = ""
                    column_widths: dict[str, int] = {}
                    widths_elem = tab_elem.find("column_widths")
                    if widths_elem is not None:
                        for col_elem in widths_elem.findall("col"):
                            col_name = (col_elem.get("name") or "").strip()
                            raw_width = col_elem.get("width")
                            if not col_name or raw_width is None:
                                continue
                            try:
                                width = int(raw_width)
                            except ValueError:
                                continue
                            if width > 0:
                                column_widths[col_name] = width
                    tabs.append(TabState(path, view_mode, sort_col, sort_order, flat_view, tree_mode,
                                         lock_mode, base_path, column_widths=column_widths))

                if not tabs:
                    tabs.append(TabState(real_home(), "normal", 0, "asc"))
                if active_tab < 0 or active_tab >= len(tabs):
                    active_tab = 0

                panels[side] = PanelState(tabs, active_tab)

            return SessionState(
                window_x,
                window_y,
                window_width,
                window_height,
                maximized,
                splitter_ratio,
                panels["left"],
                panels["right"],
            )
        except Exception as e:
            logger.warning("Failed to load session file: %s", e)
            return None
