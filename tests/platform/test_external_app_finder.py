"""
Tests for external_app_finder module — platform-aware app discovery and
builtin file type detection.
"""
from __future__ import annotations

import os
import sys
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest

from atbcmder.core.external_app_finder import (
    ExternalAppInfo,
    find_external_app,
    is_builtin_editable,
    is_builtin_text_file,
    is_builtin_viewable,
    launch_external_app,
)


# ---------------------------------------------------------------------------
# is_builtin_text_file
# ---------------------------------------------------------------------------

class TestIsBuiltinTextFile:
    """Tests for is_builtin_text_file detection."""

    @pytest.mark.parametrize("filepath", [
        "/tmp/script.py",
        "/tmp/README.md",
        "/tmp/config.json",
        "/tmp/style.css",
        "/tmp/page.html",
        "/tmp/app.tsx",
        "/tmp/run.sh",
        "/tmp/data.yaml",
        "/tmp/code.rs",
        "/tmp/notes.txt",
        "/tmp/main.go",
        "/tmp/query.sql",
        "/tmp/fix.diff",
        "/tmp/config.toml",
        "/tmp/test.xml",
    ])
    def test_text_extensions_recognized(self, filepath: str) -> None:
        assert is_builtin_text_file(filepath) is True

    @pytest.mark.parametrize("filepath", [
        "/tmp/document.pages",
        "/tmp/design.sketch",
        "/tmp/image.psd",
        "/tmp/model.blend",
        "/tmp/archive.dmg",
        "/tmp/binary.exe",
        "/tmp/video.mov",
        "/tmp/database.mdb",
    ])
    def test_non_text_extensions_not_recognized(self, filepath: str) -> None:
        assert is_builtin_text_file(filepath) is False

    def test_no_extension_returns_true(self) -> None:
        """Files with no extension are treated as potentially text."""
        assert is_builtin_text_file("/tmp/somefile") is True

    @pytest.mark.parametrize("name", [
        "Makefile", "Dockerfile", "LICENSE", "README",
        ".gitignore", ".editorconfig",
    ])
    def test_special_filenames_recognized(self, name: str) -> None:
        assert is_builtin_text_file(f"/tmp/{name}") is True


# ---------------------------------------------------------------------------
# is_builtin_viewable
# ---------------------------------------------------------------------------

class TestIsBuiltinViewable:
    """Tests for is_builtin_viewable detection."""

    @pytest.mark.parametrize("filepath", [
        "/tmp/code.py",
        "/tmp/notes.txt",
        "/tmp/config.json",
        "/tmp/data.csv",
    ])
    def test_text_files_viewable(self, filepath: str) -> None:
        assert is_builtin_viewable(filepath) is True

    @pytest.mark.parametrize("filepath", [
        "/tmp/photo.jpg",
        "/tmp/photo.png",
        "/tmp/doc.pdf",
        "/tmp/data.xlsx",
        "/tmp/data.sqlite",
        "/tmp/README.md",
        "/tmp/book.epub",
        "/tmp/slide.pptx",
        "/tmp/archive.zip",
        "/tmp/font.ttf",
        "/tmp/mail.eml",
        "/tmp/notebook.ipynb",
        "/tmp/document.pages",
        "/tmp/sheet.numbers",
        "/tmp/deck.key",
    ])
    def test_rich_media_viewable(self, filepath: str) -> None:
        assert is_builtin_viewable(filepath) is True

    @pytest.mark.parametrize("filepath", [
        "/tmp/design.sketch",
        "/tmp/model.blend",
        "/tmp/binary.exe",
    ])
    def test_unrecognized_not_viewable(self, filepath: str) -> None:
        assert is_builtin_viewable(filepath) is False

    def test_no_extension_viewable(self) -> None:
        """Files with no extension are viewable (TextPanel handles them)."""
        assert is_builtin_viewable("/tmp/somefile") is True


# ---------------------------------------------------------------------------
# is_builtin_editable
# ---------------------------------------------------------------------------

class TestIsBuiltinEditable:
    """Tests for is_builtin_editable detection."""

    @pytest.mark.parametrize("filepath", [
        "/tmp/code.py",
        "/tmp/notes.txt",
        "/tmp/config.json",
        "/tmp/run.sh",
    ])
    def test_text_files_editable(self, filepath: str) -> None:
        assert is_builtin_editable(filepath) is True

    @pytest.mark.parametrize("filepath", [
        "/tmp/photo.jpg",
        "/tmp/photo.png",
    ])
    def test_image_files_editable(self, filepath: str) -> None:
        """Image files are editable via ImageEditorDialog."""
        assert is_builtin_editable(filepath) is True

    @pytest.mark.parametrize("filepath", [
        "/tmp/doc.pdf",
        "/tmp/report.docx",
        "/tmp/data.xlsx",
        "/tmp/slide.pptx",
        "/tmp/design.sketch",
        "/tmp/document.pages",
        "/tmp/binary.exe",
    ])
    def test_non_text_non_image_not_editable(self, filepath: str) -> None:
        assert is_builtin_editable(filepath) is False


# ---------------------------------------------------------------------------
# ExternalAppInfo
# ---------------------------------------------------------------------------

class TestExternalAppInfo:
    """Tests for ExternalAppInfo data class."""

    def test_creation(self) -> None:
        app = ExternalAppInfo(name="VS Code", path="/Applications/Visual Studio Code.app")
        assert app.name == "VS Code"
        assert app.path == "/Applications/Visual Studio Code.app"
        assert app.bundle_id == ""

    def test_with_bundle_id(self) -> None:
        app = ExternalAppInfo(
            name="Preview",
            path="/System/Applications/Preview.app",
            bundle_id="com.apple.Preview",
        )
        assert app.bundle_id == "com.apple.Preview"

    def test_str(self) -> None:
        app = ExternalAppInfo(name="TextEdit", path="/System/Applications/TextEdit.app")
        assert str(app) == "TextEdit"

    def test_frozen(self) -> None:
        app = ExternalAppInfo(name="X", path="/x")
        with pytest.raises(AttributeError):
            app.name = "Y"  # type: ignore[misc]


# ---------------------------------------------------------------------------
# find_external_app (with mocking)
# ---------------------------------------------------------------------------

class TestFindExternalApp:
    """Tests for find_external_app with mocked subprocess calls."""

    @pytest.mark.skipif(sys.platform != "darwin", reason="macOS only")
    def test_macos_open_ra_success(self) -> None:
        """Test that macOS 'open -Ra' path works."""
        mock_result = MagicMock()
        mock_result.returncode = 0
        mock_result.stdout = "/Applications/Preview.app\n"

        with patch("subprocess.run", return_value=mock_result):
            with patch(
                "atbcmder.core.external_app_finder._get_macos_bundle_id",
                return_value="com.apple.Preview",
            ):
                app = find_external_app("/tmp/test.pages")

        assert app is not None
        assert app.name == "Preview"
        assert app.path == "/Applications/Preview.app"

    @pytest.mark.skipif(sys.platform != "darwin", reason="macOS only")
    def test_macos_no_app_found(self) -> None:
        """Test graceful handling when no app is found on macOS."""
        mock_result = MagicMock()
        mock_result.returncode = 1
        mock_result.stdout = ""

        with patch("subprocess.run", return_value=mock_result):
            with patch(
                "atbcmder.core.external_app_finder._find_via_launch_services",
                return_value=None,
            ):
                app = find_external_app("/tmp/test.unknownext")

        assert app is None

    def test_extract_macos_app_name(self) -> None:
        from atbcmder.core.external_app_finder import _extract_macos_app_name
        assert _extract_macos_app_name("/Applications/Visual Studio Code.app") == "Visual Studio Code"
        assert _extract_macos_app_name("/System/Applications/Preview.app") == "Preview"
        assert _extract_macos_app_name("/usr/bin/vim") == "vim"


# ---------------------------------------------------------------------------
# launch_external_app
# ---------------------------------------------------------------------------

class TestLaunchExternalApp:
    """Tests for launch_external_app."""

    def test_launch_success(self) -> None:
        app = ExternalAppInfo(name="Test", path="/Applications/Test.app")
        with patch("os.path.exists", return_value=True), patch("subprocess.Popen") as mock_popen:
            result = launch_external_app(app, "/tmp/file.txt")
        assert result is True
        mock_popen.assert_called_once()

    def test_launch_app_bundle_not_found(self) -> None:
        app = ExternalAppInfo(name="Test", path="/Applications/Nonexistent.app")
        with patch("os.path.exists", return_value=False), patch("subprocess.Popen") as mock_popen:
            result = launch_external_app(app, "/tmp/file.txt")
        assert result is False
        mock_popen.assert_not_called()

    def test_launch_file_not_found(self) -> None:
        app = ExternalAppInfo(name="Missing", path="/nonexistent/app")
        with patch("subprocess.Popen", side_effect=FileNotFoundError):
            result = launch_external_app(app, "/tmp/file.txt")
        assert result is False

    def test_launch_os_error(self) -> None:
        app = ExternalAppInfo(name="Broken", path="/broken/app")
        with patch("subprocess.Popen", side_effect=OSError("nope")):
            result = launch_external_app(app, "/tmp/file.txt")
        assert result is False


# ---------------------------------------------------------------------------
# FileAssociation remember helpers
# ---------------------------------------------------------------------------

class TestAssociationManagerRemember:
    """Tests for the remember_external_app / get_remembered_app helpers."""

    def test_remember_and_retrieve(self) -> None:
        from atbcmder.core.file_associations import AssociationManager

        with patch.object(AssociationManager, "load"), \
             patch.object(AssociationManager, "save"):
            mgr = AssociationManager()
            mgr._associations = []

            mgr.remember_external_app(
                extension=".pages",
                app_name="Pages",
                app_path="/Applications/Pages.app",
                mode="edit",
            )

            action = mgr.get_remembered_app("/tmp/doc.pages", mode="edit")
            assert action is not None
            assert "Pages" in action.label
            assert ".pages" not in action.label or "pages" in action.command.lower()

    def test_no_remembered_returns_none(self) -> None:
        from atbcmder.core.file_associations import AssociationManager

        with patch.object(AssociationManager, "load"), \
             patch.object(AssociationManager, "save"):
            mgr = AssociationManager()
            mgr._associations = []

            action = mgr.get_remembered_app("/tmp/test.xyz", mode="view")
            assert action is None

    def test_remember_updates_existing(self) -> None:
        from atbcmder.core.file_associations import AssociationManager

        with patch.object(AssociationManager, "load"), \
             patch.object(AssociationManager, "save"):
            mgr = AssociationManager()
            mgr._associations = []

            # Remember with one app
            mgr.remember_external_app(".pages", "Pages", "/Applications/Pages.app", "view")
            # Remember with a different app for the same extension+mode
            mgr.remember_external_app(".pages", "Preview", "/Applications/Preview.app", "view")

            action = mgr.get_remembered_app("/tmp/doc.pages", mode="view")
            assert action is not None
            assert "Preview" in action.label

    def test_view_and_edit_independent(self) -> None:
        from atbcmder.core.file_associations import AssociationManager

        with patch.object(AssociationManager, "load"), \
             patch.object(AssociationManager, "save"):
            mgr = AssociationManager()
            mgr._associations = []

            mgr.remember_external_app(".docx", "Word", "/Applications/Word.app", "edit")
            mgr.remember_external_app(".docx", "Preview", "/Applications/Preview.app", "view")

            edit_action = mgr.get_remembered_app("/tmp/doc.docx", mode="edit")
            view_action = mgr.get_remembered_app("/tmp/doc.docx", mode="view")

            assert edit_action is not None
            assert "Word" in edit_action.label
            # Note: view and edit for same ext share the same FileAssociation
            # Both actions should be present
            assert view_action is not None


class TestLinuxExternalAppDiscovery:
    """Linux XDG/Snap/Flatpak desktop-entry discovery and launch tests."""

    def test_parse_desktop_entry_ignores_desktop_action_and_strips_env_and_field_codes(self, tmp_path) -> None:
        from atbcmder.core.external_app_finder import _parse_desktop_entry

        desktop = tmp_path / "org.gimp.GIMP.desktop"
        desktop.write_text(
            "[Desktop Entry]\n"
            "Name=GIMP\n"
            "Exec=env GDK_BACKEND=x11 /usr/bin/flatpak run org.gimp.GIMP %U\n"
            "\n"
            "[Desktop Action new-window]\n"
            "Name=New Window\n"
            "Exec=/bin/wrong %F\n",
            encoding="utf-8",
        )
        assert _parse_desktop_entry(desktop) == ("GIMP", "/usr/bin/flatpak", ("run", "org.gimp.GIMP"))

    def test_parse_desktop_entry_handles_malformed_quoting(self, tmp_path) -> None:
        from atbcmder.core.external_app_finder import _parse_desktop_entry

        desktop = tmp_path / "broken.desktop"
        desktop.write_text('[Desktop Entry]\nName=Broken\nExec="/usr/bin/unclosed %f\n', encoding="utf-8")
        assert _parse_desktop_entry(desktop) is None

    def test_desktop_search_dirs_includes_xdg_data_dirs_snap_and_flatpak(self, monkeypatch) -> None:
        from atbcmder.core.external_app_finder import _desktop_search_dirs

        dirs = _desktop_search_dirs({"XDG_DATA_DIRS": "/custom/share:/usr/share"})
        assert any(d.endswith("/.local/share/applications") for d in dirs)
        assert "/custom/share/applications" in dirs
        assert "/usr/share/applications" in dirs
        assert "/var/lib/snapd/desktop/applications" in dirs
        assert "/var/lib/flatpak/exports/share/applications" in dirs

    def test_find_app_linux_uses_xdg_mime_filetype_and_returns_none_when_unresolved(
        self, tmp_path, monkeypatch
    ) -> None:
        from atbcmder.core import external_app_finder as finder

        monkeypatch.setattr("sys.platform", "linux")

        def fake_run(argv, **kwargs):
            res = MagicMock()
            res.returncode = 0
            if argv[:3] == ["xdg-mime", "query", "filetype"]:
                res.stdout = "text/plain\n"
            elif argv[:3] == ["xdg-mime", "query", "default"]:
                res.stdout = "missing.desktop\n"
            else:
                res.returncode = 1
                res.stdout = ""
            return res

        monkeypatch.setattr("subprocess.run", fake_run)
        monkeypatch.setattr(finder, "_desktop_search_dirs", lambda env=None: [str(tmp_path)])
        assert finder.find_external_app("/tmp/extensionless") is None

        # When the desktop entry exists, xdg-mime filetype resolves Name/path/args.
        (tmp_path / "missing.desktop").write_text(
            "[Desktop Entry]\nName=Visual Studio Code\nExec=/usr/bin/code --reuse-window %F\n",
            encoding="utf-8",
        )
        found = finder.find_external_app("/tmp/extensionless")
        assert found == ExternalAppInfo(
            name="Visual Studio Code",
            path="/usr/bin/code",
            args=("--reuse-window",),
        )

    def test_launch_external_app_linux_passes_args_and_validates_which(self, monkeypatch) -> None:
        monkeypatch.setattr("sys.platform", "linux")
        app = ExternalAppInfo(name="GIMP", path="flatpak", args=("run", "org.gimp.GIMP"))

        with patch("shutil.which", return_value="/usr/bin/flatpak"), patch("subprocess.Popen") as mock_popen:
            assert launch_external_app(app, "/tmp/a.png") is True
        mock_popen.assert_called_once()
        assert mock_popen.call_args.args[0] == ["/usr/bin/flatpak", "run", "org.gimp.GIMP", "/tmp/a.png"]
        assert mock_popen.call_args.kwargs.get("start_new_session") is True

        with patch("shutil.which", return_value=None), patch("subprocess.Popen") as mock_popen:
            assert launch_external_app(app, "/tmp/a.png") is False
        mock_popen.assert_not_called()

    def test_external_app_fallback_preserves_desktop_args_on_launch_and_remember(
        self, qapp, tmp_path, monkeypatch
    ) -> None:
        from atbcmder.core.file_associations import AssociationManager
        from atbcmder.ui.external_app_dialog import ExternalAppChoice
        from atbcmder.ui.main_window_open import OpenFilesMixin

        sample = tmp_path / "photo.xcf"
        sample.write_bytes(b"xcf")
        flatpak_app = ExternalAppInfo(
            name="GIMP",
            path="/usr/bin/flatpak",
            args=("run", "org.gimp.GIMP"),
        )

        # 1. Remembered association must persist static args cleanly.
        with patch.object(AssociationManager, "load"), patch.object(AssociationManager, "save"):
            mgr = AssociationManager()
            mgr._associations = []
            mgr.remember_external_app(
                ".xcf",
                "GIMP",
                "/usr/bin/flatpak",
                mode="edit",
                app_args=("run", "org.gimp.GIMP"),
            )
            action = mgr.get_remembered_app(str(sample), mode="edit")
            assert action is not None
            assert '"run" "org.gimp.GIMP" %f' in action.command

        # 2. UI open-with fallback must preserve app.args when suggested app is accepted.
        launched: list[ExternalAppInfo] = []

        class _FakeDialog:
            def __init__(self, filepath, app_name, app_path, mode="view", parent=None):
                self.choice = ExternalAppChoice.OPEN_EXTERNAL
                self.selected_app_name = app_name
                self.selected_app_path = app_path
                self.remember = True

            def exec(self):
                return 1

        class _Host(OpenFilesMixin):
            pass

        host = _Host()
        monkeypatch.setattr("atbcmder.core.external_app_finder.find_external_app", lambda *_a, **_kw: flatpak_app)
        monkeypatch.setattr("atbcmder.core.external_app_finder.launch_external_app", lambda app, _p: launched.append(app) or True)
        monkeypatch.setattr("atbcmder.ui.external_app_dialog.ExternalAppDialog", _FakeDialog)
        with patch.object(AssociationManager, "load"), patch.object(AssociationManager, "save"), \
             patch.object(AssociationManager, "get_remembered_app", return_value=None), \
             patch.object(AssociationManager, "remember_external_app") as mock_rem:
            assert host._try_external_app_fallback(str(sample), mode="edit") is True

        assert launched == [flatpak_app]
        assert mock_rem.call_args.kwargs.get("app_args") == ("run", "org.gimp.GIMP")
