"""Guards the issue #130 split of ``ui/sync_dirs_dlg.py``.

``sync_dirs_dlg`` must keep re-exporting the names that moved to
``sync_dirs_common``, ``sync_dirs_workers`` and ``sync_dirs_subdialogs`` as the
*same objects*, so legacy imports and class-level monkeypatching still work.
"""
from __future__ import annotations

import ast
import inspect

import pytest

from atbcmder.ui import sync_dirs_common, sync_dirs_dlg, sync_dirs_subdialogs, sync_dirs_workers


def _top_level_names(module) -> list[str]:
    tree = ast.parse(inspect.getsource(module))
    names: list[str] = []
    for node in tree.body:
        if isinstance(node, (ast.ClassDef, ast.FunctionDef)):
            names.append(node.name)
        elif isinstance(node, ast.Assign):
            names += [t.id for t in node.targets if isinstance(t, ast.Name)]
    return names


@pytest.mark.parametrize("module", [sync_dirs_common, sync_dirs_workers, sync_dirs_subdialogs])
def test_sync_dirs_dlg_reexports_every_moved_name(module) -> None:
    names = _top_level_names(module)
    assert names, module.__name__
    for name in names:
        assert getattr(sync_dirs_dlg, name) is getattr(module, name), name


def test_split_modules_own_their_classes() -> None:
    assert sync_dirs_dlg.SyncDirsDialog.__module__ == "atbcmder.ui.sync_dirs_dlg"
    assert sync_dirs_dlg.SyncCompareWorker.__module__ == "atbcmder.ui.sync_dirs_workers"
    assert sync_dirs_dlg.SyncExecuteWorker.__module__ == "atbcmder.ui.sync_dirs_workers"
    assert sync_dirs_dlg.SyncErrorsDialog.__module__ == "atbcmder.ui.sync_dirs_subdialogs"
    assert sync_dirs_dlg.SyncDiffItem.__module__ == "atbcmder.ui.sync_dirs_common"


def test_dialog_resolves_patched_helpers_through_its_own_namespace() -> None:
    """Tests patch ``sync_dirs_dlg._reveal_in_finder`` / ``QMenu``; the dialog must look them up there."""
    src = inspect.getsource(sync_dirs_dlg.SyncDirsDialog)
    assert "_reveal_in_finder(" in src and "QMenu(" in src
    assert "_reveal_in_finder" in vars(sync_dirs_dlg) and "QMenu" in vars(sync_dirs_dlg)
