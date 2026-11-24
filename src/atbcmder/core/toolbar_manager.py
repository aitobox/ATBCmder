"""
Toolbar manager — model for toolbar definitions, save/load config.

A toolbar consists of a list of items (buttons, separators, spacers).
Multiple toolbars are supported (main, middle, top, bottom).
"""

from __future__ import annotations

from copy import deepcopy
from dataclasses import dataclass, field, asdict
import threading
from typing import Any, Optional

from atbcmder.core.config import Config


CONF_SECTION = "toolbars"

_NULLABLE_STR_FIELDS = ("command_id", "icon_path", "icon_name", "label_override", "tooltip")


def _strip_none(value: Any) -> Any:
    """Recursively omit None values from nested dicts and lists before XML serialization."""
    if isinstance(value, dict):
        return {k: _strip_none(v) for k, v in value.items() if v is not None}
    if isinstance(value, list):
        return [_strip_none(v) for v in value]
    return value


@dataclass
class ToolbarItem:
    """A single item in a toolbar."""
    item_type: str = "button"
    command_id: Optional[str] = None   # None for separator/spacer
    icon_path: Optional[str] = None
    icon_name: Optional[str] = None    # named icon (e.g. "edit-copy")
    label_override: Optional[str] = None
    show_mode: str = "both"
    tooltip: Optional[str] = None
    command_args: str = ""
    children: list['ToolbarItem'] = field(default_factory=list)

    def __post_init__(self) -> None:
        for field_name in _NULLABLE_STR_FIELDS:
            if getattr(self, field_name) == "None":
                setattr(self, field_name, None)
        if not isinstance(self.children, list):
            self.children = []
        else:
            self.children = [
                c if isinstance(c, ToolbarItem) else ToolbarItem(**{
                    k: v for k, v in c.items() if k in ToolbarItem.__dataclass_fields__
                })
                for c in self.children
                if isinstance(c, (ToolbarItem, dict))
            ]


@dataclass
class ToolbarDef:
    """Definition of a toolbar."""
    name: str = "main"
    visible: bool = True
    items: list[ToolbarItem] = field(default_factory=list)


class ToolbarManager:
    """Manages toolbar definitions — load, save, CRUD."""

    _instance: Optional[ToolbarManager] = None
    _lock = threading.RLock()

    @classmethod
    def instance(cls) -> ToolbarManager:
        """Return singleton instance of ToolbarManager."""
        if cls._instance is None:
            with cls._lock:
                if cls._instance is None:
                    cls._instance = cls()
        return cls._instance

    @classmethod
    def reset_instance(cls) -> None:
        """Reset singleton instance (used in tests)."""
        with cls._lock:
            cls._instance = None

    def __init__(self) -> None:
        self._toolbars: dict[str, ToolbarDef] = {}
        self.load()

    # --- persistence ---

    def load(self) -> None:
        """Load toolbar definitions from config."""
        self._toolbars.clear()
        
        # Load defaults first so newly added toolbars (like middle) exist even if not in config
        self._load_defaults()

        cfg = Config()
        raw = cfg.get("ui", "toolbars", default=None)

        if raw is None:
            return

        if isinstance(raw, list):
            for tb_data in raw:
                if isinstance(tb_data, dict):
                    name = tb_data.get("name", "unknown")
                    items = []
                    for item_data in tb_data.get("items", []) or []:
                        if not isinstance(item_data, dict):
                            continue
                        valid_kwargs = {
                            k: v for k, v in item_data.items()
                            if k in ToolbarItem.__dataclass_fields__
                        }
                        if "children" in valid_kwargs and not isinstance(valid_kwargs["children"], list):
                            valid_kwargs["children"] = []
                        items.append(ToolbarItem(**valid_kwargs))
                    # Expand only the exact previous built-in layout. Any user
                    # changes to labels, icons, arguments or menus stay intact.
                    if name == "main" and (
                        items == self._legacy_compact_main_items
                        or items == self._legacy_compact_main_xml_items
                    ):
                        items = self._toolbars["main"].items
                    self._toolbars[name] = ToolbarDef(
                        name=name,
                        visible=tb_data.get("visible", True),
                        items=items,
                    )

    @staticmethod
    def _serialize_toolbar(tb: ToolbarDef) -> dict[str, Any]:
        return {
            "name": tb.name,
            "visible": tb.visible,
            "items": [_strip_none(asdict(item)) for item in tb.items],
        }

    def save(self, toolbar_name: Optional[str] = None) -> None:
        """Save toolbar definitions to config.

        If toolbar_name is specified, only that toolbar definition is updated
        or inserted into the configuration, avoiding overwriting other toolbars.
        If toolbar_name is None, all in-memory toolbars are saved.
        """
        cfg = Config()
        if toolbar_name is not None:
            tb = self._toolbars.get(toolbar_name)
            if tb is None:
                return

            raw = cfg.get("ui", "toolbars", default=[])
            current_list: list[dict[str, Any]] = [dict(x) for x in raw] if isinstance(raw, list) else []

            tb_dict = self._serialize_toolbar(tb)

            replaced = False
            for idx, existing in enumerate(current_list):
                if isinstance(existing, dict) and existing.get("name") == toolbar_name:
                    current_list[idx] = tb_dict
                    replaced = True
                    break
            if not replaced:
                current_list.append(tb_dict)

            cfg.set("ui", "toolbars", current_list)
        else:
            data = [self._serialize_toolbar(tb) for tb in self._toolbars.values()]
            cfg.set("ui", "toolbars", data)

    def _load_defaults(self) -> None:
        """Load default toolbar layout."""
        self._toolbars["main"] = ToolbarDef(
            name="main",
            visible=True,
            items=[
                ToolbarItem(item_type="button", command_id="cm_Refresh", icon_name="view-refresh"),
                ToolbarItem(item_type="button", command_id="cm_RunTerm", icon_name="utilities-terminal"),
                ToolbarItem(item_type="button", command_id="cm_Options", icon_name="preferences-system"),
                ToolbarItem(item_type="separator"),
                ToolbarItem(item_type="button", command_id="cm_BriefView", icon_name="view-list-icons"),
                ToolbarItem(item_type="button", command_id="cm_ColumnsView", icon_name="view-list-details"),
                ToolbarItem(item_type="button", command_id="cm_ThumbnailsView", icon_name="view-preview"),
                ToolbarItem(item_type="separator"),
                ToolbarItem(item_type="button", command_id="cm_FlatView", icon_name="view-list-tree"),
                ToolbarItem(item_type="button", command_id="cm_Exchange", icon_name="view-exchange"),
                ToolbarItem(item_type="separator"),
                ToolbarItem(item_type="button", command_id="cm_ChangeDirToRoot", icon_name="go-top"),
                ToolbarItem(item_type="button", command_id="cm_ChangeDirToParent", icon_name="go-up"),
                ToolbarItem(item_type="separator"),
                ToolbarItem(item_type="button", command_id="cm_PackFiles", icon_name="package-x-generic"),
                ToolbarItem(item_type="button", command_id="cm_ExtractFiles", icon_name="package-x-generic-unzip"),
                ToolbarItem(item_type="button", command_id="cm_FileSearch", icon_name="edit-find"),
                ToolbarItem(item_type="separator"),
                ToolbarItem(item_type="button", command_id="cm_MultiRename", icon_name="edit-rename"),
                ToolbarItem(item_type="button", command_id="cm_SyncDirs", icon_name="folder-sync"),
                ToolbarItem(item_type="separator"),
                ToolbarItem(item_type="button", command_id="cm_Copy", icon_name="edit-copy"),
                ToolbarItem(item_type="button", command_id="cm_Move", icon_name="edit-cut"),
                ToolbarItem(item_type="button", command_id="cm_Delete", icon_name="edit-delete"),
                ToolbarItem(item_type="button", command_id="cm_Rename", icon_name="edit-rename"),
                ToolbarItem(item_type="button", command_id="cm_MkDir", icon_name="folder-new"),
                ToolbarItem(item_type="button", command_id="cm_View", icon_name="document-preview"),
                ToolbarItem(item_type="button", command_id="cm_Edit", icon_name="document-edit"),
                ToolbarItem(item_type="button", command_id="cm_FileProperties", icon_name="document-properties"),
            ],
        )
        original = {item.command_id: item for item in self._toolbars["main"].items if item.command_id}
        self._legacy_compact_main_items = [
            *(original[c] for c in ("cm_Refresh", "cm_RunTerm", "cm_Exchange")),
            ToolbarItem(item_type="separator"),
            *(original[c] for c in ("cm_BriefView", "cm_ColumnsView", "cm_ThumbnailsView")),
            ToolbarItem(item_type="separator"),
            *(original[c] for c in ("cm_Copy", "cm_Move", "cm_MkDir", "cm_FileSearch")),
            ToolbarItem(item_type="menu", tooltip="More", icon_name="more", children=[
                original[c] for c in ("cm_PackFiles", "cm_ExtractFiles", "cm_Rename", "cm_MultiRename",
                                      "cm_SyncDirs", "cm_View", "cm_Edit", "cm_Delete", "cm_FileProperties",
                                      "cm_FlatView", "cm_ChangeDirToRoot", "cm_ChangeDirToParent")]),
        ]
        # Older saves omitted None only on top-level items. Nested defaults
        # became the literal XML value "None"; recognize that exact layout too.
        self._legacy_compact_main_xml_items = deepcopy(self._legacy_compact_main_items)
        for item in self._legacy_compact_main_xml_items:
            for child in item.children:
                child.icon_path = child.label_override = child.tooltip = "None"
        self._toolbars["middle"] = ToolbarDef(
            name="middle",
            visible=True,
            items=[
                ToolbarItem(item_type="button", command_id="cm_Copy", icon_name="edit-copy"),
                ToolbarItem(item_type="button", command_id="cm_Move", icon_name="edit-cut"),
                ToolbarItem(item_type="button", command_id="cm_Delete", icon_name="edit-delete"),
                ToolbarItem(item_type="separator"),
                ToolbarItem(item_type="button", command_id="cm_MkDir", icon_name="folder-new"),
                ToolbarItem(item_type="button", command_id="cm_Rename", icon_name="edit-rename"),
                ToolbarItem(item_type="separator"),
                ToolbarItem(item_type="button", command_id="cm_View", icon_name="document-preview"),
                ToolbarItem(item_type="button", command_id="cm_Edit", icon_name="document-edit"),
                ToolbarItem(item_type="separator"),
                ToolbarItem(item_type="button", command_id="cm_Exchange", icon_name="view-exchange"),
                ToolbarItem(item_type="button", command_id="cm_TargetEqualSource", icon_name="folder-target-equal"),
                ToolbarItem(item_type="button", command_id="cm_SyncDirs", icon_name="folder-sync"),
                ToolbarItem(item_type="button", command_id="cm_FileSearch", icon_name="edit-find"),
            ],
        )


    # --- CRUD ---

    def list_toolbars(self) -> list[ToolbarDef]:
        """Return all toolbar definitions."""
        return list(self._toolbars.values())

    def get_toolbar(self, name: str) -> Optional[ToolbarDef]:
        """Get a toolbar by name."""
        return self._toolbars.get(name)

    def add_toolbar(self, toolbar: ToolbarDef) -> bool:
        """Add a toolbar. Returns False if name exists."""
        if toolbar.name in self._toolbars:
            return False
        self._toolbars[toolbar.name] = toolbar
        self.save()
        return True

    def delete_toolbar(self, name: str) -> bool:
        """Delete a toolbar by name."""
        if name not in self._toolbars:
            return False
        del self._toolbars[name]
        self.save()
        return True

    def add_item(self, toolbar_name: str, item: ToolbarItem, index: Optional[int] = None) -> bool:
        """Add an item to a toolbar. If index is None, append."""
        tb = self._toolbars.get(toolbar_name)
        if tb is None:
            return False
        if index is None:
            tb.items.append(item)
        else:
            tb.items.insert(index, item)
        self.save()
        return True

    def remove_item(self, toolbar_name: str, index: int) -> bool:
        """Remove an item from a toolbar by index."""
        tb = self._toolbars.get(toolbar_name)
        if tb is None or index < 0 or index >= len(tb.items):
            return False
        del tb.items[index]
        self.save()
        return True

    def move_item(self, toolbar_name: str, old_index: int, new_index: int) -> bool:
        """Move an item within a toolbar."""
        tb = self._toolbars.get(toolbar_name)
        if tb is None or old_index < 0 or old_index >= len(tb.items):
            return False
        if new_index < 0 or new_index >= len(tb.items):
            return False
        item = tb.items.pop(old_index)
        tb.items.insert(new_index, item)
        self.save()
        return True

    def reset_to_defaults(self) -> None:
        """Reset all toolbars to default layout."""
        self._load_defaults()
        self.save()

    def __len__(self) -> int:
        return len(self._toolbars)
