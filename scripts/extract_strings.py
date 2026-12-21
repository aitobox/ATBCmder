"""
Extract translatable strings from the atbcmder source tree.

Walks all ``*.py`` files under a source root (default: ``atbcmder/``),
finds every call to :func:`atbcmder.core.i18n.tr` (alias ``tr``) and
:func:`atbcmder.core.i18n.ntr` (alias ``ntr``), and writes a gettext
``.pot`` (PO template) file with one entry per unique ``msgid``, plus
all source locations where it appears.

Usage (as a module, from repo root)::

    PYTHONPATH=. conda run -n ATBCmder python -m scripts.extract_strings \\
        --source atbcmder \\
        --output atbcmder/locale/atbcmder.pot

Or programmatically::

    from scripts.extract_strings import extract_into_pot
    extract_into_pot(source="atbcmder", output="src/atbcmder/locale/atbcmder.pot")

Skip directories by default: ``scripts``, ``tests``, ``locale``, and any
``__pycache__``. Strings are deduplicated by their literal text; multiple
occurrences of the same msgid are merged into a single ``.pot`` entry
with multiple ``#:`` location lines.

Only constant string literals are extracted. Dynamic ``tr(...)`` with
non-literal args (extremely rare in this codebase) are reported to
``stderr`` and skipped, since the msgid must be known at extraction time.
"""
from __future__ import annotations

import argparse
import ast
import io
import os
import sys
from collections import defaultdict
from dataclasses import dataclass, field
from pathlib import Path
from typing import Iterable


# ---------------------------------------------------------------------------
# Data model
# ---------------------------------------------------------------------------


@dataclass
class StringEntry:
    """A unique translatable string with all its source locations."""

    msgid: str
    locations: list[tuple[str, int]] = field(default_factory=list)
    plural: str | None = None  # set only for ntr() entries
    msgctxt: str | None = None  # set only for ptr() entries

    def add_location(self, path: str, line: int) -> None:
        loc = (path, line)
        if loc not in self.locations:
            self.locations.append(loc)


def _entry_key(msgctxt: str | None, msgid: str) -> str:
    return f"{msgctxt}\x04{msgid}" if msgctxt else msgid


# ---------------------------------------------------------------------------
# Extraction
# ---------------------------------------------------------------------------

# Function names that produce translations. We match by *simple name*,
# regardless of import alias, since the codebase imports them as ``tr`` /
# ``ntr`` from atbcmder.core.i18n.
_TR_FUNCS = {"tr", "ptr", "ntr", "safe_tr", "safe_ntr"}

# Class-level attribute names that hold user-visible English source strings
# translated at display time via ``tr(cls.attr)`` (see the project convention
# for ``BaseOptionsPage.page_title`` / ``page_category``). The extractor also
# collects these so the .pot catalog is complete.
_PAGE_TITLE_ATTRS = ("page_title", "page_category")


def _string_literal(node: ast.AST) -> str | None:
    """Return the literal string value of *node* if it is a plain string
    constant, else ``None``.

    Accepts ``ast.Constant`` with a ``str`` value. ``ast.Str`` (pre-3.8)
    is also handled for forward compatibility, though we target 3.12+.
    """
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        return node.value
    # ast.Str is a deprecated alias for ast.Constant in 3.8+, but some
    # older AST visitors still emit it; both map to Constant on 3.12.
    return None


def _find_tr_calls(tree: ast.AST, filepath: str, sink: dict[str, StringEntry]) -> None:
    """Walk *tree* and collect tr()/ntr()/safe_tr() calls into *sink* (keyed by msgid)."""

    src_lines = getattr(tree, "_src_lines", None)

    # gfootren: cache source lines if attached by the caller so we can
    # inspect trailing-line comments.
    def _has_dynamic_directive(line: int) -> bool:
        if src_lines is None:
            return False
        if line <= 0 or line > len(src_lines):
            return False
        return "# i18n: dynamic" in src_lines[line - 1]

    class _Visitor(ast.NodeVisitor):
        def visit_Call(self, node: ast.Call) -> None:
            # Resolve the function name we are calling.
            func = node.func
            if isinstance(func, ast.Name) and func.id in _TR_FUNCS:
                self._handle(func.id, node)
            elif isinstance(func, ast.Attribute) and func.attr in _TR_FUNCS:
                # e.g. i18n.tr(...) — also supported.
                self._handle(func.attr, node)
            # Still descend into nested expressions so tr() inside
            # arguments or list literals is caught.
            self.generic_visit(node)

        def _handle(self, name: str, node: ast.Call) -> None:
            args = node.args
            if not args:
                return

            if name in ("tr", "safe_tr"):
                msgid = _string_literal(args[0])
                if msgid is None:
                    # Report nested/concatenated non-literal tr() usage,
                    # unless the line carries an explicit
                    # ``# i18n: dynamic`` directive (used by call sites such
                    # as ``tr(page.page_title)`` where the msgid is supplied
                    # by a separately-collected class attribute).
                    if _has_dynamic_directive(node.lineno):
                        return
                    sys.stderr.write(
                        f"{filepath}:{node.lineno}: warning: {name}() arg is not a "
                        f"constant string literal; skipping (add "
                        f"'# i18n: dynamic' to intentionally suppress)\n"
                    )
                    return
                entry = sink.setdefault(
                    msgid, StringEntry(msgid=msgid)
                )
                entry.add_location(filepath, node.lineno)

            elif name == "ptr":
                if len(args) < 2:
                    return
                ctx = _string_literal(args[0])
                msgid = _string_literal(args[1])
                if ctx is None or msgid is None:
                    if _has_dynamic_directive(node.lineno):
                        return
                    sys.stderr.write(
                        f"{filepath}:{node.lineno}: warning: ptr() args not both "
                        f"constant string literals; skipping (add "
                        f"'# i18n: dynamic' to intentionally suppress)\n"
                    )
                    return
                key = _entry_key(ctx, msgid)
                entry = sink.setdefault(
                    key, StringEntry(msgid=msgid, msgctxt=ctx)
                )
                entry.add_location(filepath, node.lineno)

            elif name in ("ntr", "safe_ntr"):
                if len(args) < 2:
                    return
                singular = _string_literal(args[0])
                plural = _string_literal(args[1])
                if singular is None or plural is None:
                    if _has_dynamic_directive(node.lineno):
                        return
                    sys.stderr.write(
                        f"{filepath}:{node.lineno}: warning: ntr() args not both "
                        f"constant string literals; skipping (add "
                        f"'# i18n: dynamic' to intentionally suppress)\n"
                    )
                    return
                # ntr entries are keyed by the singular form.
                entry = sink.get(singular)
                if entry is None:
                    entry = StringEntry(msgid=singular, plural=plural)
                    sink[singular] = entry
                else:
                    # Existing tr() entry promoted to plural; record plural
                    # without clobbering an existing one.
                    if entry.plural is None:
                        entry.plural = plural
                entry.add_location(filepath, node.lineno)

    _Visitor().visit(tree)


def _find_page_title_attrs(tree: ast.AST, filepath: str, sink: dict[str, StringEntry]) -> None:
    """Collect class-level ``page_title`` / ``page_category`` string assignments.

    These are translated at display time via ``tr(cls.page_title)`` (a
    non-constant call that the regular tr() walker cannot see). To keep
    the .pot catalog complete, we directly collect these named class
    attributes as msgids. Only top-level assignments *inside a ClassDef*
    are considered.
    """

    class _ClassVisitor(ast.NodeVisitor):
        def visit_ClassDef(self, node: ast.ClassDef) -> None:
            for stmt in node.body:
                if isinstance(stmt, ast.Assign):
                    self._maybe_collect(stmt)
                # Python 3.8+ AnnAssign for `attr: str = "value"` also counts.
                elif isinstance(stmt, ast.AnnAssign):
                    self._maybe_collect_ann(stmt)
            self.generic_visit(node)

        def _maybe_collect(self, stmt: ast.Assign) -> None:
            for target in stmt.targets:
                if not isinstance(target, ast.Name):
                    continue
                if target.id not in _PAGE_TITLE_ATTRS:
                    continue
                value = _string_literal(stmt.value)
                if value is None:
                    continue
                entry = sink.setdefault(value, StringEntry(msgid=value))
                entry.add_location(filepath, stmt.lineno)

        def _maybe_collect_ann(self, stmt: ast.AnnAssign) -> None:
            if not isinstance(stmt.target, ast.Name):
                return
            if stmt.target.id not in _PAGE_TITLE_ATTRS:
                return
            if stmt.value is None:
                return
            value = _string_literal(stmt.value)
            if value is None:
                return
            entry = sink.setdefault(value, StringEntry(msgid=value))
            entry.add_location(filepath, stmt.lineno)

    _ClassVisitor().visit(tree)


def _iter_python_files(source: str | os.PathLike, skip_dirs: Iterable[str]) -> Iterable[Path]:
    """Yield ``*.py`` files under *source*, skipping *skip_dirs* and any
    ``__pycache__``."""
    skip = set(skip_dirs)
    root = Path(source)
    for path in root.rglob("*.py"):
        if any(part in skip or part == "__pycache__" for part in path.parts):
            continue
        yield path


def extract(source: str | os.PathLike, skip_dirs: Iterable[str] = ()) -> dict[str, StringEntry]:
    """Return a dict ``msgid -> StringEntry`` for all tr()/ntr() calls found
    under *source*."""
    sink: dict[str, StringEntry] = {}
    for py in _iter_python_files(source, skip_dirs):
        try:
            src = py.read_text(encoding="utf-8")
        except (OSError, UnicodeDecodeError) as exc:
            sys.stderr.write(f"warning: cannot read {py}: {exc}\n")
            continue
        try:
            tree = ast.parse(src, filename=str(py))
        except SyntaxError as exc:
            sys.stderr.write(f"warning: syntax error in {py}: {exc}\n")
            continue
        # Attach source lines so the tr()-walker can check for the
        # ``# i18n: dynamic`` inline directive.
        tree._src_lines = src.splitlines()
        _find_tr_calls(tree, str(py), sink)
        _find_page_title_attrs(tree, str(py), sink)
    
    # Extract from semantic-command-templates.xml
    xml_path = Path(source) / "ui" / ".." / "resources" / "semantic-command-templates.xml"
    if not xml_path.exists():
        xml_path = Path(source) / "resources" / "semantic-command-templates.xml"
    if xml_path.exists():
        _find_xml_strings(xml_path, sink)

    # Extract command descriptions from CommandRegistry if extracting atbcmder package
    if (Path(source) / "core" / "cmd_registry.py").exists() or (Path(source) / "cmd_registry.py").exists():
        _find_command_descriptions(sink)
        
    return sink

def _find_command_descriptions(sink: dict[str, StringEntry]) -> None:
    try:
        from atbcmder.core.cmd_registry import get_registry
        reg = get_registry()
        for name, info in reg._commands.items():
            if info.description and isinstance(info.description, str):
                desc = info.description.strip()
                if desc:
                    entry = sink.setdefault(desc, StringEntry(msgid=desc))
                    entry.add_location(f"cmd:{name}", 0)
    except Exception as e:
        sys.stderr.write(f"warning: cannot extract commands: {e}\n")

def _find_xml_strings(path: Path, sink: dict[str, StringEntry]) -> None:
    import xml.etree.ElementTree as ET
    try:
        root = ET.parse(path).getroot()
    except Exception as e:
        sys.stderr.write(f"warning: cannot parse {path}: {e}\n")
        return
        
    for node in root.iter():
        if node.tag in ("Action", "Target", "Condition", "Scope", "Field", "Direction", "Statistic", "Command"):
            canonical = node.get("Canonical", "").strip()
            label_source = node.get("LabelSource", canonical)
            if label_source:
                entry = sink.setdefault(label_source, StringEntry(msgid=label_source))
                entry.add_location(str(path), 0)
        elif node.tag == "AliasSource":
            val = (node.text or "").strip()
            if val:
                entry = sink.setdefault(val, StringEntry(msgid=val))
                entry.add_location(str(path), 0)


# ---------------------------------------------------------------------------
# .pot writer
# ---------------------------------------------------------------------------

# Characters that need escaping in PO string values. Per GNU gettext:
# " -> \", \\ -> \\\\, newline -> \n, tab -> \t.
def _po_escape(value: str) -> str:
    out = []
    for ch in value:
        if ch == "\\":
            out.append("\\\\")
        elif ch == '"':
            out.append('\\"')
        elif ch == "\n":
            out.append("\\n")
        elif ch == "\t":
            out.append("\\t")
        elif ch == "\r":
            out.append("\\r")
        else:
            out.append(ch)
    return "".join(out)


def _wrap_po_string(prefix: str, value: str, indent: str = "    ") -> str:
    """Wrap a long PO string line across multiple lines per GNU gettext
    convention: emit a first line ``prefix ""`` then continuation lines.

    For shorter strings (under ~76 chars total) emit a single line.
    """
    body = _po_escape(value)
    line = f'{prefix} "{body}"'
    # Conservative wrap width to stay readable.
    if len(line) <= 76 and "\n" not in value:
        return line

    if "\\n" in body:
        parts = []
        raw_parts = body.split("\\n")
        for i, p in enumerate(raw_parts):
            if i < len(raw_parts) - 1:
                parts.append(p + "\\n")
            elif p:
                parts.append(p)
    else:
        parts = [body]

    wrapped = []
    chunk = 64
    for part in parts:
        if len(part) <= 76:
            wrapped.append(part)
        else:
            i = 0
            while i < len(part):
                end = min(i + chunk, len(part))
                if end < len(part):
                    num_bs = 0
                    k = end - 1
                    while k >= i and part[k] == "\\":
                        num_bs += 1
                        k -= 1
                    if num_bs % 2 == 1:
                        if end - 1 > i:
                            end -= 1
                        else:
                            end = min(i + chunk + 1, len(part))
                wrapped.append(part[i:end])
                i = end

    lines = [f'{prefix} ""']
    for piece in wrapped:
        lines.append(f'"{piece}"')
    return "\n".join(lines)


def render_pot(entries: dict[str, StringEntry], project: str = "atbcmder",
              version: str = "1.0", charset: str = "UTF-8") -> str:
    """Render *entries* into a gettext ``.pot`` template as a string."""
    buf = io.StringIO()

    header_lines = [
        f'# Translations template for {project}.',
        f'# Copyright (C) YEAR THE PACKAGE\'S COPYRIGHT HOLDER',
        f'# This file is distributed under the same license as the {project} package.',
        f'# FIRST AUTHOR <EMAIL@ADDRESS>, YEAR.',
        'msgid ""',
        'msgstr ""',
        f'"Project-Id-Version: {project} {version}\\n"',
        '"Report-Msgid-Bugs-To: \\n"',
        '"POT-Creation-Date: \\n"',
        '"PO-Revision-Date: \\n"',
        '"Last-Translator: \\n"',
        '"Language-Team: \\n"',
        '"Language: \\n"',
        '"MIME-Version: 1.0\\n"',
        f'"Content-Type: text/plain; charset={charset}\\n"',
        '"Content-Transfer-Encoding: 8bit\\n"',
        '"Plural-Forms: nplurals=INTEGER; plural=EXPRESSION;\\n"',
        '',
    ]
    buf.write("\n".join(header_lines))
    buf.write("\n")

    for key in sorted(entries.keys()):
        entry = entries[key]
        # Location lines
        loc_lines = []
        # Make paths relative & readable: strip a leading ./ if present.
        for p, ln in entry.locations:
            loc_lines.append(f"#: {p}:{ln}")
        buf.write("\n".join(loc_lines))
        buf.write("\n")

        if entry.msgctxt is not None:
            buf.write(_wrap_po_string("msgctxt", entry.msgctxt))
            buf.write("\n")
        if entry.plural is None:
            buf.write(_wrap_po_string("msgid", entry.msgid))
            buf.write("\n")
            buf.write('msgstr ""')
            buf.write("\n")
        else:
            buf.write(_wrap_po_string("msgid", entry.msgid))
            buf.write("\n")
            buf.write(_wrap_po_string("msgid_plural", entry.plural))
            buf.write("\n")
            buf.write('msgstr[0] ""')
            buf.write("\n")
            buf.write('msgstr[1] ""')
            buf.write("\n")

        buf.write("\n")

    return buf.getvalue()


# ---------------------------------------------------------------------------
# CLI helper
# ---------------------------------------------------------------------------


def extract_into_pot(source: str = "atbcmder", output: str = "src/atbcmder/locale/atbcmder.pot",
                     skip_dirs: Iterable[str] = ("scripts", "tests", "locale")) -> int:
    """Extract strings under *source* and write the .pot template to *output*.

    Returns the number of unique strings extracted.
    """
    entries = extract(source, skip_dirs=skip_dirs)
    pot_text = render_pot(entries)
    out_path = Path(output)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(pot_text, encoding="utf-8")
    return len(entries)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="extract_strings",
        description="Extract tr()/ntr() strings into a gettext .pot template.",
    )
    parser.add_argument("--source", default="src/atbcmder",
                        help="Source root to walk (default: src/atbcmder)")
    parser.add_argument("--output", default="src/atbcmder/locale/atbcmder.pot",
                        help="Output .pot file path (default: atbcmder/locale/atbcmder.pot)")
    parser.add_argument("--skip", nargs="*", default=["scripts", "tests", "locale"],
                        help="Directory names to skip (default: scripts tests locale)")
    args = parser.parse_args(argv)

    count = extract_into_pot(args.source, args.output, skip_dirs=args.skip)
    print(f"extract_strings: wrote {count} unique msgids to {args.output}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())