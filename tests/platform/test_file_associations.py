"""
Tests for the file associations system.
"""

import os
import tempfile
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest
from PySide6.QtWidgets import QApplication

from atbcmder.core.file_associations import (
    AssociationManager,
    FileAction,
    FileAssociation,
    associations_file_path,
    substitute_tokens,
)


@pytest.fixture(scope="session")
def qapp():
    app = QApplication.instance()
    if app is None:
        app = QApplication([])
    return app


class TestTokenSubstitution:
    def test_substitute_full_path(self):
        result = substitute_tokens("open %f", "/path/to/file.txt")
        assert result == "open /path/to/file.txt"

    def test_substitute_directory(self):
        result = substitute_tokens("cd %d", "/path/to/file.txt")
        assert result == "cd /path/to"

    def test_substitute_name(self):
        result = substitute_tokens("echo %n", "/path/to/file.txt")
        assert result == "echo file"

    def test_substitute_extension(self):
        result = substitute_tokens("echo %e", "/path/to/file.txt")
        assert result == "echo txt"

    def test_substitute_all(self):
        result = substitute_tokens("%d/%n.%e", "/path/to/file.txt")
        assert result == "/path/to/file.txt"

    def test_substitute_path_with_spaces(self):
        result = substitute_tokens("open %f", "/path/with spaces/my file.txt")
        assert result == "open '/path/with spaces/my file.txt'"

    def test_substitute_already_quoted_preserves_single_quotes(self):
        result = substitute_tokens('open "%f"', "/path/with spaces/my file.txt")
        assert result == 'open "/path/with spaces/my file.txt"'


class TestFileAction:
    def test_internal_action(self):
        a = FileAction(label="Edit", command="cm_Edit", is_internal=True, mode="edit")
        assert a.is_internal is True
        assert a.command == "cm_Edit"
        assert a.mode == "edit"

    def test_external_action(self):
        a = FileAction(label="Code", command="code %f", mode="both")
        assert a.is_internal is False
        assert a.mode == "both"


class TestAssociationManager:
    def test_match_specific_first(self, tmp_path):
        with patch("atbcmder.core.file_associations.associations_file_path", return_value=tmp_path / "assoc.xml"):
            mgr = AssociationManager()
            matches = mgr.match("test.py")
            assert len(matches) > 0

    def test_match_case_insensitive(self, tmp_path):
        with patch("atbcmder.core.file_associations.associations_file_path", return_value=tmp_path / "assoc.xml"):
            mgr = AssociationManager()
            matches_upper = mgr.match("SCRIPT.PY")
            matches_lower = mgr.match("script.py")
            assert len(matches_upper) == len(matches_lower)
            assert matches_upper[0].pattern == "*.py"

    def test_get_action_for_mode(self, tmp_path):
        with patch("atbcmder.core.file_associations.associations_file_path", return_value=tmp_path / "assoc.xml"):
            mgr = AssociationManager()
            view_act = mgr.get_action_for_mode("test.py", mode="view")
            edit_act = mgr.get_action_for_mode("test.py", mode="edit")
            assert view_act is not None
            assert edit_act is not None
            assert view_act.command == "cm_View"
            assert edit_act.command == "cm_Edit"

    def test_global_external_viewer_applies_to_unassociated_files(self, tmp_path):
        from atbcmder.core.config import Config
        cfg = Config()
        try:
            with patch("atbcmder.core.file_associations.associations_file_path", return_value=tmp_path / "assoc.xml"):
                mgr = AssociationManager()
                # Set after construction: Options edits apply live, without any migration.
                cfg.set("tools", "viewer", "/Applications/Preview.app")
                cfg.set("tools", "viewer_enabled", True)
                cfg.set("tools", "viewer_params", "")
                action = mgr.get_action_for_mode("photo.heic", mode="view")
                assert action is not None and not action.is_internal
                assert "Preview.app" in action.command and action.command.endswith("%f")
                # No global editor configured: F4 keeps the built-in editor.
                assert mgr.get_action_for_mode("photo.heic", mode="edit") is None
                # A specific association still wins over the global tool.
                assert mgr.get_action_for_mode("notes.txt", mode="view").command == "cm_View"
                cfg.set("tools", "viewer_enabled", False)
                assert mgr.get_action_for_mode("photo.heic", mode="view") is None
        finally:
            cfg.set("tools", "viewer", "")
            cfg.set("tools", "viewer_enabled", False)

    def test_catch_all_external_action_matches_exact_mode(self, tmp_path):
        with patch("atbcmder.core.file_associations.associations_file_path", return_value=tmp_path / "assoc.xml"):
            mgr = AssociationManager()
            catch_all = next(a for a in mgr.list_associations() if a.pattern == "*")
            catch_all.actions.insert(0, FileAction(label="Edit with Zed", command='"zed" %f', mode="edit"))
            assert mgr.get_action_for_mode("data.bin", mode="edit").label == "Edit with Zed"
            # The built-in catch-all "Open" (mode both) never counts as a view action.
            assert mgr.get_action_for_mode("data.bin", mode="view") is None

    def test_default_action(self, tmp_path):
        with patch("atbcmder.core.file_associations.associations_file_path", return_value=tmp_path / "assoc.xml"):
            mgr = AssociationManager()
            action = mgr.get_default_action("test.txt")
            assert action is not None

    def test_ini_default_association(self, tmp_path):
        with patch("atbcmder.core.file_associations.associations_file_path", return_value=tmp_path / "assoc.xml"):
            mgr = AssociationManager()
            view_act = mgr.get_action_for_mode("settings.ini", mode="view")
            edit_act = mgr.get_action_for_mode("settings.ini", mode="edit")
            assert view_act is not None
            assert view_act.command == "cm_View"
            assert view_act.is_internal is True
            assert edit_act is not None
            assert edit_act.command == "cm_Edit"
            assert edit_act.is_internal is True

    def test_all_actions(self, tmp_path):
        with patch("atbcmder.core.file_associations.associations_file_path", return_value=tmp_path / "assoc.xml"):
            mgr = AssociationManager()
            actions = mgr.get_all_actions("test.py")
            assert len(actions) >= 1

    def test_add_and_remove(self, tmp_path):
        with patch("atbcmder.core.file_associations.associations_file_path", return_value=tmp_path / "assoc.xml"):
            mgr = AssociationManager()
            assoc = FileAssociation(pattern="*.new", actions=[FileAction(label="X", command="x %f")])
            mgr.add_association(assoc)
            matches = mgr.match("file.new")
            assert any(a.pattern == "*.new" for a in matches)
            mgr.remove_association("*.new")
            matches2 = mgr.match("file.new")
            assert not any(a.pattern == "*.new" for a in matches2)

    def test_reset_defaults(self, tmp_path):
        with patch("atbcmder.core.file_associations.associations_file_path", return_value=tmp_path / "assoc.xml"):
            mgr = AssociationManager()
            mgr.reset_to_defaults()
            assert len(mgr.list_associations()) > 0

    def test_xml_persistence(self, tmp_path):
        xml_file = tmp_path / "test_assoc.xml"
        with patch("atbcmder.core.file_associations.associations_file_path", return_value=xml_file):
            mgr = AssociationManager()
            mgr.set_associations([
                FileAssociation(
                    pattern="*.sketch",
                    actions=[
                        FileAction(
                            label="[external] View with Sketch",
                            command='open -a "Sketch" %f',
                            is_internal=False,
                            mode="view",
                        )
                    ],
                )
            ])

            # File should exist on disk
            assert xml_file.exists()
            content = xml_file.read_text(encoding="utf-8")
            assert "*.sketch" in content
            assert "Sketch" in content
            assert "<Mode>view</Mode>" in content

            # New instance loads it back
            mgr2 = AssociationManager()
            matches = mgr2.match("icon.sketch")
            assert len(matches) == 1
            assert matches[0].actions[0].mode == "view"

    def test_migration_from_legacy(self, tmp_path):
        xml_file = tmp_path / "nonexistent.xml"
        mock_cfg = MagicMock()
        mock_cfg.get.side_effect = lambda section, key, default=None: {
            ("file_types", "associations"): [
                {
                    "pattern": "*.doc",
                    "actions": [{"label": "View Doc", "command": "antiword %f", "is_internal": False, "mode": "view"}],
                    "default_action_index": 0,
                }
            ],
            ("tools", "viewer"): "/Applications/CustomViewer.app",
            ("tools", "viewer_enabled"): True,
            ("tools", "viewer_params"): "%f",
            ("tools", "editor"): "/usr/local/bin/myeditor",
            ("tools", "editor_enabled"): True,
            ("tools", "editor_params"): "%f",
        }.get((section, key), default)

        with patch("atbcmder.core.file_associations.associations_file_path", return_value=xml_file), \
             patch("atbcmder.core.file_associations.Config", return_value=mock_cfg):
            mgr = AssociationManager()
            # Migrated *.doc
            assert any(a.pattern == "*.doc" for a in mgr.list_associations())
            # Migrated catch-all viewer and editor
            catch_all = next((a for a in mgr.list_associations() if a.pattern == "*"), None)
            assert catch_all is not None
            labels = [act.label for act in catch_all.actions]
            assert any("CustomViewer" in l for l in labels)
            assert any("myeditor" in l for l in labels)


class TestFileAssociationsPageUI:
    def test_page_load_and_save(self, qapp, tmp_path):
        from atbcmder.ui.options.page_file_associations import FileAssociationsPage

        xml_file = tmp_path / "page_assoc.xml"
        with patch("atbcmder.core.file_associations.associations_file_path", return_value=xml_file):
            page = FileAssociationsPage()
            # Table should already have rows from __init__
            assert page.table.rowCount() > 0

            # Dirty tracking
            assert not page.is_dirty()
            page.mark_dirty()
            assert page.is_dirty()

            # Save
            page.save_settings()
            assert not page.is_dirty()
            assert xml_file.exists()

    def test_options_dialog_embeds_populated_page(self, qapp, tmp_path):
        from atbcmder.ui.options.options_dialog import OptionsDialog
        from atbcmder.ui.options.page_file_associations import FileAssociationsPage

        xml_file = tmp_path / "dialog_assoc.xml"
        with patch("atbcmder.core.file_associations.associations_file_path", return_value=xml_file):
            dlg = OptionsDialog()
            dlg._switch_to_page("File Associations")
            assoc_pages = [p for p in dlg._pages if isinstance(p, FileAssociationsPage)]
            assert len(assoc_pages) == 1
            page = assoc_pages[0]
            assert page.page_title == "File Associations"
            assert page.table.rowCount() > 0

    def test_edit_dialog_data(self, qapp):
        from atbcmder.ui.options.page_file_associations import AssociationEditDialog

        dlg = AssociationEditDialog()
        data = {
            "pattern": "*.psd",
            "mode": "Edit",
            "is_internal": False,
            "path": "/Applications/Photoshop.app",
            "params": "%f",
            "app_name": "Photoshop",
        }
        dlg.set_data(data)
        out = dlg.get_data()
        assert out["pattern"] == "*.psd"
        assert out["mode"] == "Edit"
        assert out["is_internal"] is False
        assert out["app_name"] == "Photoshop"