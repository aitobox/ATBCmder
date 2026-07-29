import pytest
from atbcmder.core.fav_tab_config import FavTabConfig
from atbcmder.core.favorite_tabs import FavoriteTabEntry, FavoriteTabSet, FavoriteTabsManager

def test_favorite_tabs_manager():
    fav_cfg = FavTabConfig()
    # Ensure starting clean
    fav_cfg.set_sets([])
    
    manager = FavoriteTabsManager()
    
    # Test Add
    set1 = FavoriteTabSet("Set1", [FavoriteTabEntry("/tmp")], [FavoriteTabEntry("/var")])
    manager.add_set(set1)
    sets = manager.list_sets()
    assert len(sets) == 1
    assert sets[0].name == "Set1"
    
    # Test Get
    retrieved = manager.get_set("Set1")
    assert retrieved is not None
    assert retrieved.name == "Set1"
    assert retrieved.left_tabs[0].path == "/tmp"
    assert retrieved.right_tabs[0].path == "/var"
    
    # Test Rename
    assert manager.rename_set("Set1", "Set2") is True
    assert manager.get_set("Set1") is None
    assert manager.get_set("Set2") is not None
    
    # Test Delete
    assert manager.remove_set("Set2") is True
    assert len(manager.list_sets()) == 0
