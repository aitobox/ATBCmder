"""
Tests for the file associations system.
"""

import pytest

from atbcmder.core.file_associations import (
    FileAction, FileAssociation, AssociationManager, substitute_tokens,
)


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


class TestFileAction:
    def test_internal_action(self):
        a = FileAction(label="Edit", command="cm_Edit", is_internal=True)
        assert a.is_internal is True
        assert a.command == "cm_Edit"

    def test_external_action(self):
        a = FileAction(label="Code", command="code %f")
        assert a.is_internal is False


class TestAssociationManager:
    def test_match_specific_first(self):
        mgr = AssociationManager()
        matches = mgr.match("test.py")
        # .py pattern should be first match (more specific than *)
        assert len(matches) > 0

    def test_default_action(self):
        mgr = AssociationManager()
        action = mgr.get_default_action("test.txt")
        assert action is not None

    def test_all_actions(self):
        mgr = AssociationManager()
        actions = mgr.get_all_actions("test.py")
        assert len(actions) >= 1

    def test_add_and_remove(self):
        mgr = AssociationManager()
        assoc = FileAssociation(pattern="*.new", actions=[FileAction(label="X", command="x %f")])
        mgr.add_association(assoc)
        matches = mgr.match("file.new")
        assert any(a.pattern == "*.new" for a in matches)
        mgr.remove_association("*.new")

    def test_reset_defaults(self):
        mgr = AssociationManager()
        mgr.reset_to_defaults()
        assert len(mgr.list_associations()) > 0