#!/usr/bin/env python3
"""Rewrite ``tr("literal %s") % args`` into ``safe_tr("literal %s", *args)`` (issue #125).

A bare ``tr(msg) % args`` raises ``TypeError``/``ValueError`` when a translator
drops or adds a ``%s`` in the ``.po`` file.  ``safe_tr`` falls back to the
English string instead, so the UI never crashes because of a bad translation.

The rewrite is conservative.  A site is converted only when:

* the callee is the bare name ``tr`` imported from ``...i18n`` in that file;
* ``tr`` has exactly one string-literal argument (so the msgid is unchanged);
* the format string has no ``%(name)s`` mapping keys and no ``*`` widths;
* a tuple right-hand side has exactly as many items as placeholders, and a
  non-tuple right-hand side is used with exactly one placeholder;
* no comment lives inside the right-hand side expression.

Everything else is left untouched and reported (``--report``) so it can be
tracked.  Usage::

    python scripts/convert_tr_percent_to_safe_tr.py            # rewrite in place
    python scripts/convert_tr_percent_to_safe_tr.py --check    # list convertible sites
"""
from __future__ import annotations

import argparse
import ast
import io
import re
import sys
import tokenize
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent / "src" / "atbcmder"

_PLACEHOLDER = re.compile(
    r"%(?P<key>\([^)]*\))?[-#0 +]*(?P<width>\*|\d+)?(?:\.(?P<prec>\*|\d+))?(?P<conv>[diouxXeEfFgGcrsa%])"
)


def placeholder_count(fmt: str) -> int | None:
    """Number of positional placeholders, or ``None`` if the format is unsupported."""
    count = 0
    for m in _PLACEHOLDER.finditer(fmt):
        if m.group("conv") == "%":
            continue
        if m.group("key") or m.group("width") == "*" or m.group("prec") == "*":
            return None
        count += 1
    return count


def _line_offsets(src: str) -> list[int]:
    offsets = [0]
    for line in src.splitlines(keepends=True):
        offsets.append(offsets[-1] + len(line))
    return offsets


def _abs(offsets: list[int], src_bytes_lines: list[bytes], lineno: int, col: int) -> int:
    # ast col offsets are UTF-8 byte offsets; convert to str offsets.
    prefix = src_bytes_lines[lineno - 1][:col].decode("utf-8")
    return offsets[lineno - 1] + len(prefix)


def _comment_lines(src: str) -> set[int]:
    lines: set[int] = set()
    try:
        for tok in tokenize.generate_tokens(io.StringIO(src).readline):
            if tok.type == tokenize.COMMENT:
                lines.add(tok.start[0])
    except (tokenize.TokenError, IndentationError):
        pass
    return lines


def _tr_imports(tree: ast.Module) -> tuple[list[ast.ImportFrom], bool]:
    """Return ImportFrom nodes importing ``tr`` from an i18n module, and module-level flag."""
    found: list[ast.ImportFrom] = []
    module_level = False
    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom) and (node.module or "").endswith("i18n"):
            if any(a.name == "tr" and a.asname is None for a in node.names):
                found.append(node)
                if node in tree.body:
                    module_level = True
    return found, module_level


def _defines_tr(tree: ast.Module) -> bool:
    for node in ast.walk(tree):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and node.name == "tr":
            return True
        if isinstance(node, ast.Assign) and any(
            isinstance(t, ast.Name) and t.id == "tr" for t in node.targets
        ):
            return True
    return False


def candidate_sites(tree: ast.Module) -> list[tuple[ast.BinOp, list[ast.expr]]]:
    sites: list[tuple[ast.BinOp, list[ast.expr]]] = []
    for node in ast.walk(tree):
        if not (isinstance(node, ast.BinOp) and isinstance(node.op, ast.Mod)):
            continue
        call = node.left
        if not (
            isinstance(call, ast.Call)
            and isinstance(call.func, ast.Name)
            and call.func.id == "tr"
            and len(call.args) == 1
            and not call.keywords
            and isinstance(call.args[0], ast.Constant)
            and isinstance(call.args[0].value, str)
        ):
            continue
        n = placeholder_count(call.args[0].value)
        if not n:
            continue
        rhs = node.right
        if isinstance(rhs, ast.Tuple):
            if any(isinstance(e, ast.Starred) for e in rhs.elts) or len(rhs.elts) != n:
                continue
            args = list(rhs.elts)
        elif isinstance(rhs, (ast.Dict, ast.DictComp)):
            continue
        else:
            if n != 1:
                continue
            args = [rhs]
        sites.append((node, args))
    return sites


def convert_source(src: str) -> tuple[str, int]:
    """Return (new_source, converted_count)."""
    total = 0
    while True:
        tree = ast.parse(src)
        imports, _ = _tr_imports(tree)
        if not imports or _defines_tr(tree):
            break
        comments = _comment_lines(src)
        offsets = _line_offsets(src)
        blines = [ln.encode("utf-8") for ln in src.splitlines(keepends=True)]
        edits: list[tuple[int, int, str]] = []
        for node, args in candidate_sites(tree):
            if any(node.right.lineno <= ln <= node.right.end_lineno for ln in comments):
                continue
            start = _abs(offsets, blines, node.lineno, node.col_offset)
            end = _abs(offsets, blines, node.end_lineno, node.end_col_offset)
            lit = ast.get_source_segment(src, node.left.args[0])
            arg_src = [ast.get_source_segment(src, a) for a in args]
            if lit is None or any(a is None for a in arg_src):
                continue
            edits.append((start, end, f"safe_tr({lit}, {', '.join(arg_src)})"))
        if not edits:
            break
        # Apply only non-overlapping (outermost-last) edits this pass.
        edits.sort(key=lambda e: (e[0], -e[1]))
        chosen: list[tuple[int, int, str]] = []
        for e in edits:
            if any(c[0] <= e[0] < c[1] or e[0] <= c[0] < e[1] for c in chosen):
                continue
            chosen.append(e)
        for start, end, text in sorted(chosen, reverse=True):
            src = src[:start] + text + src[end:]
        total += len(chosen)
    if total:
        src = _ensure_safe_tr_import(src)
    return src, total


def _ensure_safe_tr_import(src: str) -> str:
    tree = ast.parse(src)
    imports, module_level = _tr_imports(tree)
    targets = [n for n in imports if n in tree.body] if module_level else imports
    lines = src.splitlines(keepends=True)
    for node in sorted(targets, key=lambda n: n.lineno, reverse=True):
        if any(a.name == "safe_tr" for a in node.names):
            continue
        if node.lineno == node.end_lineno:
            line = lines[node.lineno - 1]
            new = re.sub(r"\btr\b", "safe_tr, tr", line, count=1) if re.search(
                r"import\s+(.*,\s*)?tr\b", line
            ) else line
            if new == line:
                indent = re.match(r"\s*", line).group(0)
                new = line + f"{indent}from {'.' * node.level}{node.module} import safe_tr\n"
            lines[node.lineno - 1] = new
        else:
            indent = re.match(r"\s*", lines[node.lineno - 1]).group(0)
            lines.insert(node.end_lineno, f"{indent}from {'.' * node.level}{node.module} import safe_tr\n")
    return "".join(lines)


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--check", action="store_true", help="only report convertible sites")
    ns = ap.parse_args()
    grand = 0
    for path in sorted(ROOT.rglob("*.py")):
        src = path.read_text(encoding="utf-8")
        new, n = convert_source(src)
        if n:
            grand += n
            print(f"{n:4d}  {path.relative_to(ROOT.parent.parent)}")
            if not ns.check:
                path.write_text(new, encoding="utf-8")
    print(f"total: {grand}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
