"""Guard against new silent broad exception handlers in ``ui/`` (issue #331).

A handler is "silent" when it catches ``Exception``, ``BaseException``, ``OSError`` or
everything, and its body is only ``pass``/``continue``/``return`` or one ``logger.debug``
call. Such handlers must carry an inline comment saying why the failure is harmless;
otherwise narrow the exception or log at warning level.
"""

import ast
from pathlib import Path

from tests._paths import ATBCMDER_ROOT

_BROAD = {"Exception", "BaseException", "OSError"}


def _caught_names(node: ast.expr | None) -> set[str]:
    if node is None:
        return {"*"}
    if isinstance(node, ast.Tuple):
        return set().union(*(_caught_names(e) for e in node.elts))
    if isinstance(node, ast.Name):
        return {node.id}
    if isinstance(node, ast.Attribute):
        return {node.attr}
    return set()


def _is_silent(body: list[ast.stmt]) -> bool:
    if len(body) != 1:
        return False
    stmt = body[0]
    if isinstance(stmt, (ast.Pass, ast.Continue, ast.Return)):
        return True
    return (
        isinstance(stmt, ast.Expr)
        and isinstance(stmt.value, ast.Call)
        and isinstance(stmt.value.func, ast.Attribute)
        and stmt.value.func.attr == "debug"
    )


def _uncommented_silent_handlers(root: Path) -> list[str]:
    found: list[str] = []
    for path in sorted(root.rglob("*.py")):
        lines = path.read_text(encoding="utf-8").splitlines()
        for node in ast.walk(ast.parse("\n".join(lines))):
            if not isinstance(node, ast.ExceptHandler):
                continue
            if not _caught_names(node.type) & (_BROAD | {"*"}) or not _is_silent(node.body):
                continue
            end = node.body[-1].end_lineno or node.lineno
            if not any("#" in lines[i - 1] for i in range(node.lineno, end + 1)):
                found.append(f"{path.relative_to(root)}:{node.lineno}")
    return found


def test_ui_has_no_uncommented_silent_broad_handlers() -> None:
    assert _uncommented_silent_handlers(ATBCMDER_ROOT / "ui") == []


def test_scanner_flags_uncommented_and_accepts_commented(tmp_path: Path) -> None:
    (tmp_path / "m.py").write_text(
        "try:\n    x = 1\nexcept Exception:\n    pass\n"
        "try:\n    x = 1\nexcept OSError:  # harmless\n    pass\n"
        "try:\n    x = 1\nexcept ValueError:\n    pass\n",
        encoding="utf-8",
    )
    assert _uncommented_silent_handlers(tmp_path) == ["m.py:3"]
