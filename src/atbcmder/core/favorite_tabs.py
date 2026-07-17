from dataclasses import dataclass, asdict
from typing import Any
from atbcmder.core.config import Config

@dataclass
class FavoriteTabEntry:
    path: str
    lock_mode: str = "normal"

@dataclass
class FavoriteTabSet:
    name: str
    left_tabs: list[FavoriteTabEntry]
    right_tabs: list[FavoriteTabEntry]

class FavoriteTabsManager:
    def __init__(self) -> None:
        self._cfg = Config()

    def list_sets(self) -> list[FavoriteTabSet]:
        sets_data = self._cfg.get("favorite_tabs", "sets", default=[])
        result = []
        for s in sets_data:
            left = [FavoriteTabEntry(**t) for t in s.get("left_tabs", [])]
            right = [FavoriteTabEntry(**t) for t in s.get("right_tabs", [])]
            result.append(FavoriteTabSet(name=s.get("name", ""), left_tabs=left, right_tabs=right))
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

    def _save_sets(self, sets: list[FavoriteTabSet]) -> None:
        data = []
        for s in sets:
            data.append({
                "name": s.name,
                "left_tabs": [asdict(t) for t in s.left_tabs],
                "right_tabs": [asdict(t) for t in s.right_tabs]
            })
        self._cfg.set("favorite_tabs", "sets", data)
        self._cfg.save()
