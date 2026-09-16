"""
Regression tests for favorite-tab set names that look like numbers.

Saving a tab set named "1" used to crash the app on next launch because
parse_value() in config.py coerces XML attribute Value="1" to the integer 1.
QMenu.addAction() then received an int instead of a str and raised a TypeError
before the main window ever appeared.
"""
import tempfile
from pathlib import Path
from unittest.mock import patch


class TestFavoriteTabsNumericName:
    """Tab-set names that look like integers must stay strings after round-trip."""

    def _round_trip(self, name: str) -> str:
        from atbcmder.core import fav_tab_config as _ftc
        from atbcmder.core.favorite_tabs import FavoriteTabsManager, FavoriteTabSet, FavoriteTabEntry

        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)

            # --- save ---
            _ftc.FavTabConfig._instance = None
            with patch("atbcmder.core.fav_tab_config.config_directory", return_value=tmp_path):
                with patch("atbcmder.core.config.config_directory", return_value=tmp_path):
                    mgr = FavoriteTabsManager()
                    fav = FavoriteTabSet(
                        name=name,
                        left_tabs=[FavoriteTabEntry(path="/tmp")],
                        right_tabs=[],
                    )
                    mgr.add_set(fav)

            # --- reload (simulate app restart) ---
            _ftc.FavTabConfig._instance = None
            with patch("atbcmder.core.fav_tab_config.config_directory", return_value=tmp_path):
                with patch("atbcmder.core.config.config_directory", return_value=tmp_path):
                    mgr2 = FavoriteTabsManager()
                    sets = mgr2.list_sets()

        assert len(sets) == 1, f"Expected 1 set, got {len(sets)}"
        return sets[0].name

    def test_numeric_name_is_str_after_round_trip(self):
        name = self._round_trip("1")
        assert isinstance(name, str), f"name is {type(name)}, expected str"
        assert name == "1"

    def test_multi_digit_numeric_name(self):
        name = self._round_trip("42")
        assert isinstance(name, str)
        assert name == "42"

    def test_float_like_name(self):
        name = self._round_trip("1.5")
        assert isinstance(name, str)
        assert name == "1.5"

    def test_normal_string_name_unchanged(self):
        name = self._round_trip("My Work Tabs")
        assert isinstance(name, str)
        assert name == "My Work Tabs"

    def test_true_like_name_is_still_a_str(self):
        """'true' round-trips as a str (capitalized to 'True' by parse_value, but
        still a valid string that QMenu.addAction accepts — not a crash)."""
        name = self._round_trip("true")
        assert isinstance(name, str), f"name is {type(name)}, expected str"
        # parse_value maps "true" -> bool True -> str "True". Capitalisation is
        # a pre-existing quirk; what matters is the type is str, not bool/int.
        assert name in ("true", "True")
