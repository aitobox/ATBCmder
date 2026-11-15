from dataclasses import dataclass, asdict, fields
from atbcmder.core.fav_tab_config import FavTabConfig

@dataclass
class FavoriteTabEntry:
    path: str
    lock_mode: str = "normal"

@dataclass
class FavoriteTabSet:
    name: str
    left_tabs: list[FavoriteTabEntry]
    right_tabs: list[FavoriteTabEntry]


_ENTRY_FIELDS = {f.name for f in fields(FavoriteTabEntry)}


def _make_entry(data: dict) -> FavoriteTabEntry:
    """Construct a FavoriteTabEntry, silently ignoring unknown keys."""
    known = {k: v for k, v in data.items() if k in _ENTRY_FIELDS}
    return FavoriteTabEntry(**known)


class FavoriteTabsManager:
    def __init__(self) -> None:
        self._fav_cfg = FavTabConfig()

    def list_sets(self) -> list[FavoriteTabSet]:
        sets_data = self._fav_cfg.get_sets()
        result = []
        for s in sets_data:
            left = [_make_entry(t) for t in s.get("left_tabs", []) if isinstance(t, dict)]
            right = [_make_entry(t) for t in s.get("right_tabs", []) if isinstance(t, dict)]
            result.append(FavoriteTabSet(name=str(s.get("name", "")), left_tabs=left, right_tabs=right))
        return result

    def get_set(self, name: str) -> FavoriteTabSet | None:
        for s in self.list_sets():
            if s.name == name:
                return s
        return None

    def add_set(self, fav: FavoriteTabSet) -> None:
        sets = self.list_sets()
        # Remove if exists
        sets = [s for s in sets if s.name != fav.name]
        sets.append(fav)
        self._save_sets(sets)

    def remove_set(self, name: str) -> bool:
        sets = self.list_sets()
        initial_len = len(sets)
        sets = [s for s in sets if s.name != name]
        if len(sets) != initial_len:
            self._save_sets(sets)
            return True
        return False

    def rename_set(self, old_name: str, new_name: str) -> bool:
        sets = self.list_sets()
        if any(s.name == new_name for s in sets):
            return False
        for s in sets:
            if s.name == old_name:
                s.name = new_name
                self._save_sets(sets)
                return True
        return False

    def update_set(self, fav: FavoriteTabSet) -> None:
        self.add_set(fav)

    def reorder_sets(self, names: list[str]) -> None:
        sets_map = {s.name: s for s in self.list_sets()}
        new_sets = []
        for name in names:
            if name in sets_map:
                new_sets.append(sets_map[name])
                del sets_map[name]
        new_sets.extend(sets_map.values())
        self._save_sets(new_sets)

    def save_sets(self, sets: list[FavoriteTabSet]) -> None:
        """Replace all stored sets with ``sets``, keeping their order."""
        self._save_sets(sets)

    def _save_sets(self, sets: list[FavoriteTabSet]) -> None:
        data = []
        for s in sets:
            data.append({
                "name": s.name,
                "left_tabs": [asdict(t) for t in s.left_tabs],
                "right_tabs": [asdict(t) for t in s.right_tabs]
            })
        self._fav_cfg.set_sets(data)
        self._fav_cfg.save()
