"""Guards the issue #130 split of ``ui/main_window.py``.

``main_window`` must keep re-exporting the module-level names that moved to
``main_window_hotkeys`` / ``main_window_support`` as the *same objects*.
``MainWindow`` must inherit every mixin. Methods that use a name tests patch
through ``atbcmder.ui.main_window`` must stay in that module, so those patches
still apply.
"""
from __future__ import annotations

import ast
import importlib
import inspect
import pkgutil

import pytest

import atbcmder.ui as ui_pkg
from atbcmder.ui import main_window, main_window_hotkeys, main_window_support

# Names tests replace with ``patch("atbcmder.ui.main_window.<name>")``.
PATCHED_NAMES = (
    "VFSSessionCache", "ArchiveDialog", "configured_ai_providers", "DiffViewerDialog",
    "UniversalViewerDialog", "EditorDialog", "ExportConfigDialog", "vfs_temp_dir",
    "StreamCopyWorker", "SemanticSearchWorker", "QMenu", "FileOpProgressDialog", "CopyDialog",
)

MIXIN_MODULES = sorted(
    name for _, name, _ in pkgutil.iter_modules(ui_pkg.__path__)
    if name.startswith("main_window_") and name not in {"main_window_actions", "main_window_hotkeys", "main_window_support"}
)


def _top_level_names(module) -> list[str]:
    tree = ast.parse(inspect.getsource(module))
    names: list[str] = []
    for node in tree.body:
        if isinstance(node, (ast.ClassDef, ast.FunctionDef)):
            names.append(node.name)
        elif isinstance(node, (ast.Assign, ast.AnnAssign)):
            targets = node.targets if isinstance(node, ast.Assign) else [node.target]
            names += [t.id for t in targets if isinstance(t, ast.Name)]
    return names


@pytest.mark.parametrize("module", [main_window_hotkeys, main_window_support])
def test_main_window_reexports_every_moved_name(module) -> None:
    names = [n for n in _top_level_names(module) if n != "logger"]
    assert names, module.__name__
    for name in names:
        assert getattr(main_window, name) is getattr(module, name), name


def test_lazy_pynput_exports_still_resolve() -> None:
    assert main_window._load_pynput_hotkeys is main_window_hotkeys._load_pynput_hotkeys
    assert isinstance(main_window._HAS_PYNPUT, bool)


def test_main_window_inherits_every_mixin() -> None:
    assert MIXIN_MODULES, "no mixin modules found"
    bases = set(main_window.MainWindow.__mro__)
    for mod_name in MIXIN_MODULES:
        module = importlib.import_module(f"atbcmder.ui.{mod_name}")
        mixins = [obj for obj in vars(module).values()
                  if inspect.isclass(obj) and obj.__module__ == module.__name__ and obj.__name__.endswith("Mixin")]
        assert len(mixins) == 1, mod_name
        assert mixins[0] in bases, mod_name
    # Mixins come before QMainWindow so they are found first, as the methods were before.
    mro = main_window.MainWindow.__mro__
    assert mro.index(main_window.QMainWindow) == len(MIXIN_MODULES) + 1


@pytest.mark.parametrize("mod_name", MIXIN_MODULES)
def test_mixins_do_not_bind_patched_names(mod_name) -> None:
    """A mixin that imported a patched name would not see ``patch("atbcmder.ui.main_window.X")``."""
    module = importlib.import_module(f"atbcmder.ui.{mod_name}")
    leaked = [n for n in PATCHED_NAMES if n in vars(module)]
    assert leaked == [], (mod_name, leaked)


def test_patched_names_still_live_in_main_window() -> None:
    for name in PATCHED_NAMES:
        assert name in vars(main_window), name
    for name in ("QMessageBox", "QProcess", "QApplication", "tempfile"):  # attribute patches
        assert name in vars(main_window), name


def test_formerly_duplicated_commands_defined_once() -> None:
    """``cmd_SetFileProperties`` / ``cmd_ToggleBetweenPanels`` were defined twice (#201); exactly one remains."""
    mw = main_window.MainWindow
    assert mw.cmd_SetFileProperties is vars(mw)["cmd_SetFileProperties"]
    assert mw.cmd_ToggleBetweenPanels is vars(mw)["cmd_ToggleBetweenPanels"]
    src = inspect.getsource(mw)
    assert src.count("def cmd_SetFileProperties") == 1
    assert src.count("def cmd_ToggleBetweenPanels") == 1


STARTUP_PHASES = (
    "_init_window_state", "_init_central_layout", "_init_panels", "_restore_session",
    "_connect_panel_signals", "_init_command_line", "_init_footer", "_init_main_toolbar",
    "_init_status_monitoring", "_init_menu", "_update_cmd_prompt", "_init_system_tray",
    "_init_operation_state", "_init_window_shortcuts", "_register_commands",
    "_init_toolbar_items", "_finish_startup",
)


def test_init_is_an_ordered_list_of_named_setup_phases() -> None:
    """``MainWindow.__init__`` (once 618 lines) only calls its setup phases, in a fixed order."""
    # Parse the module: conftest wraps ``MainWindow.__init__`` with an instance tracker.
    cls = next(
        node for node in ast.parse(inspect.getsource(main_window)).body
        if isinstance(node, ast.ClassDef) and node.name == "MainWindow"
    )
    init = next(node for node in cls.body if isinstance(node, ast.FunctionDef) and node.name == "__init__")
    calls = [
        node.value.func.attr
        for node in init.body
        if isinstance(node, (ast.Expr, ast.Assign))
        and isinstance(node.value, ast.Call)
        and isinstance(node.value.func, ast.Attribute)
        and isinstance(node.value.func.value, ast.Name)
        and node.value.func.value.id == "self"
    ]
    assert calls == list(STARTUP_PHASES)
    assert init.end_lineno - init.lineno < 30


def test_startup_phases_have_one_definition_each() -> None:
    mw = main_window.MainWindow
    own = [name for name in STARTUP_PHASES if name in vars(mw)]
    src = inspect.getsource(mw)
    for name in own:
        assert src.count(f"def {name}(") == 1, name
