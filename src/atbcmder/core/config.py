"""
Application configuration management.
Stores and retrieves settings from an XML config file compatible with atbcmder.xml.
"""
import os
import re
import sys
from datetime import datetime
from pathlib import Path
from typing import Any
import xml.etree.ElementTree as ET
from xml.dom import minidom

if sys.platform == "darwin":
    _CONFIG_DIR = Path.home() / "Library" / "Application Support" / "atbcmder"
else:
    _CONFIG_DIR = Path.home() / ".config" / "atbcmder"

_CONFIG_FILE = _CONFIG_DIR / "atbcmder.xml"

_DEFAULTS: dict[str, Any] = {
    "window": {
        "width": 1200,
        "height": 800,
        "x": -1,
        "y": -1,
        "maximized": False,
        "splitter_ratio": 0.5,
    },
    "panels": {
        "left_path": str(Path.home()),
        "right_path": str(Path.home()),
        "left_tabs": [],
        "right_tabs": [],
        "active_panel": "left",
    },
    "view": {
        "show_hidden": False,
        "sort_column": "name",
        "sort_reverse": False,
        "show_icons": True,
        "icon_size": 16,
        "date_format": "%Y-%m-%d %H:%M",
        "columns_left": ["name", "size", "modified", "permissions"],
        "columns_right": ["name", "size", "modified", "permissions"],
        "column_widths_left": {},
        "column_widths_right": {},
        "auto_fit_columns": True,
        "auto_fit_padding": 1.5,
        "sort_case_sensitive": False,
        "sort_natural": False,
        "sort_special": False,
        "sort_folder_mode": "folders_first",
        "new_files_position": "sorted",
        "updated_files_position": "no_change",
        "datetime_format_long": "%Y-%m-%d %H:%M:%S",
        "datetime_format_sync": "%Y.%m.%d %H:%M:%S",
    },
    "operations": {
        "confirm_delete": True,
        "confirm_overwrite": True,
        "use_trash": True,
        "copy_buffer_size": 524288,
        "conflict_file": "ask",
        "conflict_dir": "ask",
        "conflict_attr": "ask",
        "check_free_space": True,
        "reserve_space": True,
        "follow_links": True,
        "correct_links": False,
        "copy_attributes": True,
        "drop_readonly": False,
        "copy_date_time": True,
        "copy_ownership": False,
        "exclude_empty_dirs": True,
        "verify": False,
        "verify_algorithm": "sha256",
    },
    "ui": {
        "theme": "auto",  # auto, light, dark
        "font_size": 13,
        "toolbar_visible": True,
        "statusbar_visible": True,
        "cmdline_visible": True,
        "function_keys_visible": True,
        "drive_bar_visible": True,
        "tabs_position": "top",
    },
    "hotkeys": {
        "Main": {
            "F1": "cm_Help",
            "F2": "cm_Rename",
            "F3": "cm_View",
            "F4": "cm_Edit",
            "F5": "cm_Copy",
            "F6": "cm_Move",
            "F7": "cm_MakeDir",
            "F8": "cm_Delete",
            "Ctrl+J": "cm_RunTerm",
            "F10": "cm_Exit",
            "Ctrl+B": "cm_FlatView",
            "Ctrl+D": "cm_DirHotList",
            "Ctrl+F": "cm_QuickSearch",
            "Ctrl+H": "cm_DirHistory",
            "Ctrl+L": "cm_CalculateSpace",
            "Ctrl+M": "cm_MultiRename",
            "Ctrl+O": "cm_ToggleFullscreenConsole",
            "Ctrl+P": "cm_AddPathToCmdLine",
            "Ctrl+Q": "cm_QuickView",
            "Ctrl+R": "cm_Refresh",
            "Ctrl+S": "cm_QuickSearch",
            "Ctrl+T": "cm_NewTab",
            "Ctrl+U": "cm_Exchange",
            "Ctrl+W": "cm_CloseTab",
            "Ctrl+F1": "cm_BriefView",
            "Ctrl+F2": "cm_ColumnsView",
            "Ctrl+F3": "cm_SortByName",
            "Ctrl+F4": "cm_SortByExt",
            "Ctrl+F5": "cm_SortByDate",
            "Ctrl+F6": "cm_SortBySize",
            "Ctrl+Tab": "cm_NextTab",
            "Ctrl+Shift+Tab": "cm_PrevTab",
            "Ctrl+Left": "cm_TargetEqualSource",
            "Ctrl+Right": "cm_TargetEqualSource",
            "Ctrl+Up": "cm_OpenDirInNewTab",
            "Ctrl+\\": "cm_ChangeDirToRoot",
            "Ctrl+Shift+A": "cm_ShowTabsList",
            "Ctrl+Shift+B": "cm_FlatViewSel",
            "Ctrl+Shift+C": "cm_CopyFullNamesToClip",
            "Ctrl+Shift+D": "cm_ConfigDirHotList",
            "Ctrl+Shift+H": "cm_HorizontalFilePanels",
            "Ctrl+Shift+X": "cm_CopyNamesToClip",
            "Ctrl+Shift+F1": "cm_ThumbnailsView",
            "Ctrl+Shift+F8": "cm_TreeView",
            "Alt+F1": "cm_LeftOpenDrives",
            "Alt+F2": "cm_RightOpenDrives",
            "Alt+F4": "cm_Exit",
            "Alt+F5": "cm_PackFiles",
            "Alt+F7": "cm_Search",
            "Alt+F9": "cm_ExtractFiles",
            "Alt+Down": "cm_DirHistory",
            "Alt+Left": "cm_ViewHistoryPrev",
            "Alt+Right": "cm_ViewHistoryNext",
            "Alt+V": "cm_OperationsViewer",
            "Alt+X": "cm_Exit",
            "Alt+Z": "cm_TargetEqualSource",
            "Alt+Enter": "cm_Properties",
            "Alt+Return": "cm_Properties",
            "Alt+Shift+Enter": "cm_CountDirContent",
            "Shift+F2": "cm_FocusCmdLine",
            "Shift+F3": "cm_CompareContents",
            "Shift+F4": "cm_EditNew",
            "Shift+F5": "cm_CopySamePanel",
            "Shift+F6": "cm_Rename",
            "Shift+F10": "cm_ContextMenu",
            "Shift+F12": "cm_DoAnyCmCommand",
            "Cmd+,": "cm_Options",
            "Cmd+[": "cm_ViewHistoryPrev",
            "Cmd+]": "cm_ViewHistoryNext",
            "Cmd+W": "cm_CloseTab",
            "Cmd+T": "cm_NewTab",
            "Cmd+Up": "cm_ChangeDirToParent",
            "Cmd+Down": "cm_Open",
            "Alt+F8": "cm_ShowCmdLineHistory",
            "Ctrl+Down": "cm_ShowCmdLineHistory",
            "Ctrl+Enter": "cm_AddFilenameToCmdLine",
            "Ctrl+PgDn": "cm_OpenArchive",
            "Ctrl+PgUp": "cm_ChangeDirToParent",
            "Ctrl+Alt+Enter": "cm_ShellExecute",
            "Ctrl+Shift+Enter": "cm_AddPathAndFilenameToCmdLine",
            "Ctrl+Shift+F7": "cm_AddNewSearch",
            "Ctrl+.": "cm_ShowSysFiles",
            "Shift+Tab": "cm_FocusTreeView",
            "Alt+Shift+F9": "cm_TestArchive",
        },
        "FilePanel": {
            "Delete": "cm_Delete",
            "Shift+Delete": "cm_Wipe",
            "Alt+Delete": "cm_Wipe",
            "Backspace": "cm_ChangeDirToParent",
            "Enter": "cm_Open",
            "Tab": "cm_SwitchPanel",
            "Space": "cm_SelectOrDeselectFile",
            "Insert": "cm_SelectOrDeselectFile",
            "Ctrl+A": "cm_MarkMarkAll",
            "Ctrl+I": "cm_MarkInvert",
            "Ctrl+Z": "cm_EditComment",
            "Ctrl+Num-": "cm_MarkUnmarkAll",
            "Ctrl+Shift+Home": "cm_ChangeDirToHome",
            "Num+": "cm_MarkPlus",
            "Num-": "cm_MarkMinus",
            "Num*": "cm_MarkInvert",
            "Shift+Num+": "cm_MarkCurrentExtension",
            "Shift+Num-": "cm_UnmarkCurrentExtension",
            "Alt+Num+": "cm_MarkCurrentExtension",
            "Alt+Num-": "cm_UnmarkCurrentExtension",
            "Ctrl+Left": "cm_TransferLeft",
            "Ctrl+Right": "cm_TransferRight",
            "Ctrl+C": "cm_CopyToClipboard",
            "Ctrl+V": "cm_PasteFromClipboard",
            "Ctrl+X": "cm_CutToClipboard",
        },
        "Viewer": {
            "1": "cm_ShowAsText",
            "2": "cm_ShowAsBin",
            "3": "cm_ShowAsHex",
            "4": "cm_ShowAsDec",
            "5": "cm_ShowAsBook",
            "6": "cm_ShowGraphics",
            "7": "cm_ShowPlugins",
            "8": "cm_ShowOffice",
            "9": "cm_ShowCode",
            "C": "cm_ImageCenter",
            "F": "cm_StretchImage",
            "L": "cm_StretchOnlyLarge",
            "W": "cm_WrapText",
            "Q": "cm_ExitViewer",
            "Escape": "cm_ExitViewer",
            "F3": "cm_FindNext",
            "Shift+F3": "cm_FindPrev",
            "F6": "cm_ShowCaret",
            "F7": "cm_Find",
            "Num+": "cm_ZoomIn",
            "Num-": "cm_ZoomOut",
            "Alt+Enter": "cm_Fullscreen",
            "Ctrl+A": "cm_SelectAll",
            "Ctrl+C": "cm_CopyToClipboard",
        },
        "Editor": {
            "F7": "cm_EditFind",
            "F2": "cm_FileSave",
            "F3": "cm_EditFindNext",
            "Shift+F3": "cm_EditFindPrevious",
            "Ctrl+X": "cm_EditCut",
            "Ctrl+C": "cm_EditCopy",
            "Ctrl+Z": "cm_EditUndo",
            "Ctrl+V": "cm_EditPaste",
            "Ctrl+A": "cm_EditSelectAll",
            "Ctrl+Shift+Z": "cm_EditRedo",
            "Esc": "cm_FileExit",
            "Alt+X": "cm_FileExit",
        },
        "Differ": {
            "F7": "cm_Find",
            "F3": "cm_FindNext",
            "Shift+F3": "cm_FindPrev",
            "Alt+Down": "cm_NextDifference",
            "Alt+Up": "cm_PrevDifference",
            "Alt+Home": "cm_FirstDifference",
            "Alt+End": "cm_LastDifference",
            "Alt+Left": "cm_CopyRightToLeft",
            "Alt+Right": "cm_CopyLeftToRight",
            "Alt+X": "cm_Exit",
            "Ctrl+R": "cm_Reload",
        },
        "FindFiles": {
            "F3": "cm_View",
            "F4": "cm_Edit",
            "F9": "cm_Start",
            "Esc": "cm_CancelClose",
            "Ctrl+N": "cm_NewSearch",
            "Ctrl+Shift+N": "cm_NewSearchClearFilters",
            "Ctrl+L": "cm_LastSearch",
        },
        "MultiRename": {
            "Ctrl+R": "cm_ResetAll",
            "Ctrl+I": "cm_InvokeEditor",
            "F3": "cm_LoadNamesFromFile",
        },
    },
    "tools": {
        "viewer": "",
        "viewer_enabled": False,
        "viewer_params": "",
        "viewer_run_in_terminal": False,
        "editor": "",
        "editor_enabled": False,
        "editor_params": "",
        "editor_run_in_terminal": False,
        "differ": "",
        "differ_enabled": False,
        "differ_params": "",
        "differ_run_in_terminal": False,
        "terminal": "",
    },
    "language": {
        "po_file": "en",
        "help_lang": "en",
    },
    "toolbar": {
        "bar_size": 24,
        "icon_size": 24,
        "flat_buttons": True,
        "show_captions": False,
    },
    "packer": {
        "default_format": "zip",
        "seven_zip_path": "7z",
        "tar_path": "tar",
        "gzip_path": "gzip",
        "bzip2_path": "bzip2",
        "xz_path": "xz",
        "zip_path": "zip",
        "compression_level": 5,
        "default_archive_dir": "",
        "encrypt_header": False,
        "repeat_password": True,
        "extract_overwrite": False,
    },
    "viewer": {
        "wrap_text": False,
        "tab_size": 8,
        "max_text_width": 1024,
        "max_code_size": 128,
        "left_margin": 4,
        "line_spacing": 0,
        "show_caret": False,
        "auto_copy": True,
        "font_name": "Menlo",
        "font_size": 14,
        "image_stretch": False,
        "image_exif_rotate": True,
        "image_stretch_only_large": True,
        "image_show_transparency": False,
        "image_center": True,
        "preview_visible": False,
        "jpeg_quality": 80,
    },
    "editor": {
        "tab_width": 8,
        "right_edge": 80,
        "block_indent": 2,
        "find_word_at_cursor": True,
        "word_wrap": False,
        "font_name": "Menlo",
        "font_size": 14,
        "wait_time_ms": 2000,
        "auto_indent": True,
    },
    "hotlist": {
        "items": [],
        "add_target": False,
        "full_expand": False,
        "show_path_in_popup": False,
        "show_only_valid_env": True,
        "insert_position": "smart",
        "filename_style": "absolute",
        "path_relative_to": "%COMMANDER_PATH%",
    },
    "quick_search": {
        "match_beginning": True,
        "match_ending": True,
        "case_sensitive": False,
        "items": "files_and_directories",
        "diacritics": True,
    },
    "quick_filter": {
        "auto_hide": True,
        "save_session": False,
    },
    "plugins": {
        "filename_style": "absolute",
        "path_relative_to": "%COMMANDER_PATH%",
        "auto_tweak": False,
        "wcx_config_view_mode": "by_plugin",
        "dsx_list": [],
        "wcx_list": [],
        "wdx_list": [],
        "wfx_list": [],
        "wlx_list": [],
    },
    "tabs": {
        "always_visible": True,
        "confirm_close_all": True,
        "confirm_close_locked": True,
        "activate_panel_on_click": True,
        "close_on_doubleclick": True,
        "reuse_tab_when_possible": True,
        "show_asterisk_for_locked": True,
        "limit": 32,
        "position": "top",
        "action_on_double_click": "favorite_tabs",
    },
    "flat_view": {
        "exclude_dirs": [],
        "soft_cap": 50000,
        "batch_size": 400,
    },
    "history_size": 50,
}


def _discover_list_tags(d: Any) -> set[str]:
    tags = set()
    if isinstance(d, dict):
        for k, v in d.items():
            if isinstance(v, list):
                tags.add(k)
            elif isinstance(v, dict):
                tags.update(_discover_list_tags(v))
    return tags


_LIST_TAGS = _discover_list_tags(_DEFAULTS)


def is_valid_tag(name: str) -> bool:
    return bool(re.match(r'^[a-zA-Z_][a-zA-Z0-9._-]*$', name))


def parse_value(val_str: str) -> Any:
    if val_str.lower() == "true":
        return True
    if val_str.lower() == "false":
        return False
    try:
        if "." in val_str:
            return float(val_str)
        return int(val_str)
    except ValueError:
        return val_str


def xml_to_dict(element: ET.Element) -> Any:
    tag = element.tag
    if len(element) == 0:
        if "Value" in element.attrib:
            return parse_value(element.attrib["Value"])
        if element.attrib:
            if "Key" in element.attrib and len(element.attrib) == 2 and "Value" in element.attrib:
                return parse_value(element.attrib["Value"])
            return {k: parse_value(v) for k, v in element.attrib.items()}
        if tag in _LIST_TAGS:
            return []
        return ""

    if all("Key" in child.attrib for child in element):
        d = {}
        for child in element:
            k = child.attrib["Key"]
            d[k] = xml_to_dict(child)
        return d

    is_list = False
    if all(child.tag == "Item" and "Key" not in child.attrib for child in element):
        is_list = True
    elif tag in _LIST_TAGS:
        is_list = True

    if is_list:
        lst = []
        for child in element:
            lst.append(xml_to_dict(child))
        return lst
    else:
        d = {}
        for child in element:
            d[child.tag] = xml_to_dict(child)
        return d


def dict_to_xml(d: Any, parent_tag: str) -> ET.Element:
    elem = ET.Element(parent_tag)
    if isinstance(d, dict):
        all_valid = all(isinstance(k, str) and is_valid_tag(k) for k in d.keys())
        if all_valid:
            for k, v in d.items():
                child = dict_to_xml(v, k)
                elem.append(child)
        else:
            for k, v in d.items():
                child = dict_to_xml(v, "Item")
                child.set("Key", str(k))
                elem.append(child)
    elif isinstance(d, list):
        for item in d:
            child = dict_to_xml(item, "Item")
            elem.append(child)
    else:
        if isinstance(d, bool):
            elem.set("Value", str(d).lower())
        else:
            elem.set("Value", str(d))
    return elem


def coerce_types(parsed: Any, default: Any) -> Any:
    if isinstance(default, dict) and isinstance(parsed, dict):
        coerced = {}
        for k, v in default.items():
            if k in parsed:
                coerced[k] = coerce_types(parsed[k], v)
            else:
                coerced[k] = _deep_copy(v)
        for k, v in parsed.items():
            if k not in coerced:
                coerced[k] = v
        return coerced
    elif isinstance(default, list):
        if parsed == "":
            return []
        if isinstance(parsed, list):
            return parsed
        return [parsed]
    elif isinstance(default, dict):
        if parsed == "":
            return {}
        return parsed
    else:
        if isinstance(default, bool) and not isinstance(parsed, bool):
            if isinstance(parsed, str):
                return parsed.lower() in ("true", "1", "yes")
            return bool(parsed)
        if isinstance(default, int) and not isinstance(parsed, int):
            try:
                return int(parsed)
            except (ValueError, TypeError):
                pass
        if isinstance(default, float) and not isinstance(parsed, float):
            try:
                return float(parsed)
            except (ValueError, TypeError):
                pass
        if isinstance(default, str) and not isinstance(parsed, str):
            return str(parsed)
        return parsed


class Config:
    """Application configuration singleton."""

    _instance: "Config | None" = None

    def __new__(cls) -> "Config":
        if cls._instance is None:
            cls._instance = super().__new__(cls)
            cls._instance._data = {}
            cls._instance._load()
        return cls._instance

    def _load(self) -> None:
        """Load config from disk, merging with defaults."""
        self._data = _deep_copy(_DEFAULTS)
        if _CONFIG_FILE.exists():
            try:
                tree = ET.parse(_CONFIG_FILE)
                root = tree.getroot()
                saved = xml_to_dict(root)
                if isinstance(saved, dict):
                    coerced = coerce_types(saved, _DEFAULTS)
                    _deep_merge(self._data, coerced)
            except Exception:
                pass

            # Migration: bookmarks -> hotlist
            if "bookmarks" in self._data and isinstance(self._data["bookmarks"], list):
                old_bookmarks = self._data["bookmarks"]
                items = self._data.get("hotlist", {}).get("items", [])
                for p in old_bookmarks:
                    if isinstance(p, str) and p:
                        items.append({"name": os.path.basename(p), "path": p})
                
                if "hotlist" not in self._data:
                    self._data["hotlist"] = {}
                self._data["hotlist"]["items"] = items
                del self._data["bookmarks"]
                self.save()

    def load(self) -> None:
        """Load config from disk (alias for _load)."""
        self._load()

    def save(self) -> None:
        """Persist current config to disk in XML format."""
        _CONFIG_DIR.mkdir(parents=True, exist_ok=True)
        self._write_xml(_CONFIG_FILE, self._data, with_meta=False)

    def export_to(self, path: str | Path) -> None:
        """Export the full configuration to an XML file at *path*.

        A metadata comment recording the app version and export date is
        prepended so the backup is self-identifying. The on-disk config
        file is not touched.
        """
        self._write_xml(Path(path), self._data, with_meta=True)

    def import_from(self, path: str | Path) -> None:
        """Replace the current configuration with the contents of *path*.

        The file is parsed, type-coerced against the defaults, and then
        used to replace ``self._data``. The result is immediately
        persisted to the active config file.
        """
        p = Path(path)
        if not p.exists():
            raise FileNotFoundError(f"Config file not found: {p}")
        tree = ET.parse(p)
        saved = xml_to_dict(tree.getroot())
        if not isinstance(saved, dict):
            raise ValueError("Config file does not contain a valid config structure")
        coerced = coerce_types(saved, _DEFAULTS)
        self._data = _deep_copy(_DEFAULTS)
        _deep_merge(self._data, coerced)
        self.save()

    @staticmethod
    def _write_xml(path: Path, data: dict[str, Any], *, with_meta: bool) -> None:
        """Serialise *data* to *path* as pretty-printed XML."""
        path.parent.mkdir(parents=True, exist_ok=True)
        root_elem = dict_to_xml(data, "CONFIG")
        xml_str = ET.tostring(root_elem, encoding="utf-8")
        parsed = minidom.parseString(xml_str)
        pretty_xml = parsed.toprettyxml(indent="  ", encoding="utf-8")
        if with_meta:
            from atbcmder import __version__, __app_name__
            meta = (
                f"  <!-- {__app_name__} {__version__} "
                f"exported {datetime.now().isoformat(timespec='seconds')} -->\n"
            ).encode("utf-8")
            first_newline = pretty_xml.index(b"\n") + 1
            pretty_xml = pretty_xml[:first_newline] + meta + pretty_xml[first_newline:]
        with open(path, "wb") as f:
            f.write(pretty_xml)

    def get(self, *keys: str, default: Any = None) -> Any:
        node = self._data
        for k in keys:
            if not isinstance(node, dict):
                return default
            node = node.get(k, default)
        return node

    def set(self, *keys_and_value: Any) -> None:
        """set('section', 'key', value)"""
        *keys, value = keys_and_value
        node = self._data
        for k in keys[:-1]:
            node = node.setdefault(k, {})
        node[keys[-1]] = value

    def update(self, overrides: dict[str, Any]) -> None:
        """Recursively update configuration with a dictionary of changes."""
        _deep_merge(self._data, overrides)


def _deep_copy(obj: Any) -> Any:
    if isinstance(obj, dict):
        return {k: _deep_copy(v) for k, v in obj.items()}
    if isinstance(obj, list):
        return [_deep_copy(v) for v in obj]
    return obj


def _deep_merge(base: dict, override: dict) -> None:
    for key, val in override.items():
        if key in base and isinstance(base[key], dict) and isinstance(val, dict):
            _deep_merge(base[key], val)
        else:
            base[key] = val
