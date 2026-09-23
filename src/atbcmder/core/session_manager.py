"""Session manager for saving and restoring ATBCmder tabs and window state."""
from __future__ import annotations

import logging
import os
from dataclasses import dataclass
from pathlib import Path
from typing import Optional
import xml.etree.ElementTree as ET

from atbcmder.core.config import config_directory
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
    SESSION_FILE = config_directory() / "atbcmder_session.xml"

    @classmethod
    def save(cls, state: SessionState) -> None:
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

        ET.indent(root, space="  ")
        temp_path = cls.SESSION_FILE.with_suffix(".tmp")
        try:
            cls.SESSION_FILE.parent.mkdir(parents=True, exist_ok=True)
            with open(temp_path, "wb") as f:
                os.chmod(temp_path, 0o600)
                ET.ElementTree(root).write(f, encoding="utf-8", xml_declaration=True)
                f.flush()
                os.fsync(f.fileno())
            os.replace(temp_path, cls.SESSION_FILE)
        except Exception as e:
            logger.warning("Failed to write session file: %s", e)

    @classmethod
    def load(cls) -> Optional[SessionState]:
        if not cls.SESSION_FILE.exists():
            return None

        try:
            tree = ET.parse(cls.SESSION_FILE)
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
                    tabs.append(TabState(path, view_mode, sort_col, sort_order, flat_view, tree_mode))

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
