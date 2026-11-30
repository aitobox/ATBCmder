"""Guards the split of ``ui/sync_dirs_dlg.py`` (issue #130) and the move of its workers to ``core/``.

``sync_dirs_dlg`` must keep re-exporting the names that moved to ``core.sync_dirs_common``, the
worker classes in ``core.sync_dirs_workers``, ``ui.sync_dirs_common`` and ``ui.sync_dirs_subdialogs`` as the
*same objects*, so legacy imports and class-level monkeypatching still work. The ``core``
modules must stay free of widget code.
"""
from __future__ import annotations

import ast
import inspect

import pytest

from atbcmder.core import sync_dirs_common as core_sync_dirs_common
from atbcmder.core import sync_dirs_workers
from atbcmder.ui import sync_dirs_common, sync_dirs_dlg, sync_dirs_subdialogs


def _top_level_names(module) -> list[str]:
    tree = ast.parse(inspect.getsource(module))
    names: list[str] = []
    for node in tree.body:
        if isinstance(node, (ast.ClassDef, ast.FunctionDef)):
            names.append(node.name)
        elif isinstance(node, ast.Assign):
            names += [t.id for t in node.targets if isinstance(t, ast.Name)]
    return names


@pytest.mark.parametrize("module", [core_sync_dirs_common, sync_dirs_common, sync_dirs_subdialogs])
def test_sync_dirs_dlg_reexports_every_moved_name(module) -> None:
    names = _top_level_names(module)
    assert names, module.__name__
    for name in names:
        assert getattr(sync_dirs_dlg, name) is getattr(module, name), name


def test_split_modules_own_their_classes() -> None:
    assert sync_dirs_dlg.SyncDirsDialog.__module__ == "atbcmder.ui.sync_dirs_dlg"
    assert sync_dirs_dlg.SyncCompareWorker.__module__ == "atbcmder.core.sync_dirs_workers"
    assert sync_dirs_dlg.SyncExecuteWorker.__module__ == "atbcmder.core.sync_dirs_workers"
    assert sync_dirs_dlg.SyncCompareWorker is sync_dirs_workers.SyncCompareWorker
    assert sync_dirs_dlg.SyncExecuteWorker is sync_dirs_workers.SyncExecuteWorker
    assert sync_dirs_dlg.SyncErrorsDialog.__module__ == "atbcmder.ui.sync_dirs_subdialogs"
    assert sync_dirs_dlg.SyncDiffItem.__module__ == "atbcmder.core.sync_dirs_common"
    assert sync_dirs_dlg.SyncTableWidgetItem.__module__ == "atbcmder.ui.sync_dirs_common"


def test_dialog_resolves_patched_helpers_through_its_own_namespace() -> None:
    """Tests patch ``sync_dirs_dlg._reveal_in_finder`` / ``QMenu``; the dialog must look them up there."""
    src = inspect.getsource(sync_dirs_dlg.SyncDirsDialog)
    assert "_reveal_in_finder(" in src and "QMenu(" in src
    assert "_reveal_in_finder" in vars(sync_dirs_dlg) and "QMenu" in vars(sync_dirs_dlg)


@pytest.mark.parametrize("module", [core_sync_dirs_common, sync_dirs_workers])
def test_core_sync_modules_do_not_import_widgets_or_ui(module) -> None:
    tree = ast.parse(inspect.getsource(module))
    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom):
            target = ("." * node.level) + (node.module or "")
            assert "QtWidgets" not in target and "QtGui" not in target, target
            assert not target.startswith("..ui") and "atbcmder.ui" not in target, target
        elif isinstance(node, ast.Import):
            for alias in node.names:
                assert "QtWidgets" not in alias.name and "atbcmder.ui" not in alias.name, alias.name
