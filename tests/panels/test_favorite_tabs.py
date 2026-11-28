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


def test_favorites_menu_survives_repeated_rebuilds(qapp, monkeypatch):
    """Saving or loading Favorite Tabs rebuilds the Favorites menu; the fixed entries must survive.

    ``_init_menu`` reparents the fixed actions to the menu, so ``QMenu.clear()`` used to delete
    them and the next rebuild raised ``RuntimeError: Internal C++ object already deleted``.
    """
    from unittest.mock import patch

    from PySide6.QtCore import QCoreApplication, QEvent

    from atbcmder.ui.main_window import MainWindow

    FavTabConfig().set_sets([])
    with patch("atbcmder.core.config.Config.save"):
        win = MainWindow()
    try:
        fixed = [win._act_fav_save, win._act_fav_resave, win._act_fav_reload, win._act_conf_favtabs]
        FavoriteTabsManager().add_set(FavoriteTabSet("Work", [FavoriteTabEntry("/tmp")], []))
        for _ in range(3):
            win._build_favorites_menu()
            QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)

        texts = [a.text() for a in win._fav_menu.actions() if not a.isSeparator()]
        assert texts == [a.text() for a in fixed] + ["Work"]
        # The shared Save action is still in the Tabs menu too.
        assert win._act_fav_save in win._act_fav_save.parent().actions()
    finally:
        FavTabConfig().set_sets([])
        win.close()
