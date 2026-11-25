"""
Custom column manager — user-defined column presets for the file panel.

Column presets allow showing WDX plugin metadata, file attributes, and
computed values instead of the fixed Name/Size/Date/Ext columns.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Literal, Optional

from atbcmder.core.config import Config


CONF_SECTION = "column_profiles"


@dataclass
class ColumnDef:
    """Definition of a single column in a custom column preset."""
    column_type: str          # "name", "size", "modified", "ext", "owner", "attr", "path", "custom"
    title: str = ""          # column header text
    width: int = -1          # -1 = auto, >0 = fixed
    sort_direction: Literal["asc", "desc", "none"] = "none"
    custom_field: Optional[str] = None  # WDX plugin field name for "custom" type


@dataclass
class ColumnProfile:
    """A named column preset."""
    name: str
    columns: list[ColumnDef] = field(default_factory=list)
    auto_switch_dir: Optional[str] = None  # directory pattern for auto-switch

    @property
    def column_names(self) -> list[str]:
        return [c.title or c.column_type for c in self.columns]


class ColumnManager:
    """Manage column presets — load, save, CRUD."""

    def __init__(self) -> None:
        self._profiles: dict[str, ColumnProfile] = {}
        self._active: Optional[str] = None
        self.load()

    # --- persistence ---

    def load(self) -> None:
        """Load column profiles from config."""
        self._profiles.clear()
        self._load_defaults()

        cfg = Config()
        raw = cfg.get("view", "column_profiles", default=None)
        if isinstance(raw, list):
            for p in raw:
                if isinstance(p, dict):
                    cols = [ColumnDef(**{k: v for k, v in c.items() if k in ColumnDef.__dataclass_fields__})
                            for c in p.get("columns", [])]
                    raw_auto = p.get("auto_switch_dir") if "auto_switch_dir" in p else p.get("auto_switch")
                    auto_dir = None if raw_auto in (None, "", "None") else str(raw_auto)
                    self._profiles[p.get("name", "unknown")] = ColumnProfile(
                        name=p.get("name", "unknown"),
                        columns=cols,
                        auto_switch_dir=auto_dir,
                    )

    def save(self) -> None:
        """Save column profiles to config."""
        cfg = Config()
        data = []
        for p in self._profiles.values():
            entry: dict[str, Any] = {
                "name": p.name,
                "columns": [{k: v for k, v in c.__dict__.items() if v is not None} for c in p.columns],
            }
            if p.auto_switch_dir:
                entry["auto_switch_dir"] = p.auto_switch_dir
            data.append(entry)
        cfg.set("view", "column_profiles", data)

    def _load_defaults(self) -> None:
        """Load default column presets."""
        self._profiles["Default"] = ColumnProfile(
            name="Default",
            columns=[
                ColumnDef(column_type="name", title="Name", width=-1),
                ColumnDef(column_type="ext", title="Ext", width=60),
                ColumnDef(column_type="size", title="Size", width=80),
                ColumnDef(column_type="modified", title="Modified", width=120),
            ],
        )
        self._profiles["Brief"] = ColumnProfile(
            name="Brief",
            columns=[
                ColumnDef(column_type="name", title="Name", width=-1),
            ],
        )

    # --- CRUD ---

    def list_profiles(self) -> list[ColumnProfile]:
        """Return all column profiles."""
        return list(self._profiles.values())

    def get_profile(self, name: str) -> Optional[ColumnProfile]:
        """Get a profile by name."""
        return self._profiles.get(name)

    def add_profile(self, profile: ColumnProfile) -> bool:
        """Add a new profile. Returns False if name exists."""
        if profile.name in self._profiles:
            return False
        self._profiles[profile.name] = profile
        self.save()
        return True

    def delete_profile(self, name: str) -> bool:
        """Delete a profile by name."""
        if name not in self._profiles:
            return False
        del self._profiles[name]
        self.save()
        return True

    def set_active(self, name: str) -> bool:
        """Set the active profile."""
        if name not in self._profiles:
            return False
        self._active = name
        return True

    @property
    def active(self) -> Optional[ColumnProfile]:
        """Return the currently active profile, or the default."""
        if self._active and self._active in self._profiles:
            return self._profiles[self._active]
        return self._profiles.get("Default")

    def auto_switch(self, directory: str) -> Optional[ColumnProfile]:
        """Check if a profile should auto-switch based on directory match."""
        import fnmatch
        for profile in self._profiles.values():
            if profile.auto_switch_dir and fnmatch.fnmatch(directory, profile.auto_switch_dir):
                return profile
        return None