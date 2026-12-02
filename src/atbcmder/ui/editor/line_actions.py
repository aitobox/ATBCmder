"""
Line-level editing helpers for CodeEditorWidget.

Every mutating helper wraps its changes in a single QTextCursor
beginEditBlock()/endEditBlock() pair so Ctrl/Cmd+Z undoes the operation
atomically, and returns False without modifying read-only editors.
"""
from __future__ import annotations

import os

from PySide6.QtGui import QTextCursor
from PySide6.QtWidgets import QPlainTextEdit

# Language alias / file extension -> (line_prefix, optional_suffix)
_HASH_LANGS = frozenset({
    "python", "python3", "py", "pyw", "pyi",
    "bash", "sh", "zsh", "shell", "ksh", "fish", "console", "shell-session",
    "ruby", "rb", "perl", "pl", "pm",
    "yaml", "yml", "toml", "ini", "cfg", "conf", "properties", "env",
    "dockerfile", "docker", "makefile", "make", "cmake",
    "r", "splus", "powershell", "ps1", "pwsh",
    "coffeescript", "coffee", "elixir", "ex", "exs", "nix", "tcl", "awk",
    "sed", "gitignore", "editorconfig", "nginx", "apache", "graphql", "gql",
})

_SLASH_LANGS = frozenset({
    "c", "cpp", "c++", "cc", "cxx", "h", "hpp", "hh", "hxx",
    "objective-c", "objc", "objective-c++", "objcpp", "m", "mm",
    "java", "javascript", "js", "mjs", "cjs", "jsx",
    "typescript", "ts", "mts", "cts", "tsx",
    "go", "golang", "rust", "rs", "swift", "kotlin", "kt", "kts",
    "scala", "csharp", "c#", "cs", "php", "dart", "groovy", "gradle",
    "zig", "proto", "protobuf", "scss", "sass", "less", "stylus",
    "glsl", "hlsl", "cuda", "cu", "v", "jsonc", "json5",
    "pascal", "delphi", "pas", "dpr", "lpr", "pp", "inc", "fsharp", "fs",
})

_DASH_LANGS = frozenset({
    "sql", "mysql", "postgresql", "postgres", "plpgsql", "sqlite", "tsql",
    "lua", "haskell", "hs", "ada", "elm", "vhdl", "applescript", "cabal",
})

_SEMI_LANGS = frozenset({
    "asm", "nasm", "gas", "lisp", "common-lisp", "cl", "clojure", "clj",
    "cljs", "scheme", "scm", "racket", "rkt", "elisp", "emacs-lisp", "el",
})

_PERCENT_LANGS = frozenset({
    "tex", "latex", "erlang", "erl", "matlab", "octave", "prolog",
})

_HTML_LANGS = frozenset({
    "html", "htm", "xhtml", "xml", "xsl", "xslt", "svg", "vue", "svelte",
    "markdown", "md",
})

_CBLOCK_LANGS = frozenset({
    "css",
})


def comment_tokens_for_language(language: str = "", filepath: str = "") -> tuple[str, str]:
    """Return ``(prefix, suffix)`` comment delimiters for *language* or *filepath*."""
    candidates: list[str] = []
    if language:
        candidates.append(language.strip().lower())
    if filepath:
        base = os.path.basename(filepath).lower()
        if base in ("dockerfile", "makefile", "cmakelists.txt", "gemfile", "rakefile"):
            candidates.append(base.split(".")[0])
        _, ext = os.path.splitext(base)
        if ext.startswith("."):
            candidates.append(ext[1:])

    for key in candidates:
        if key in _SLASH_LANGS:
            return ("//", "")
        if key in _HASH_LANGS:
            return ("#", "")
        if key in _DASH_LANGS:
            return ("--", "")
        if key in _SEMI_LANGS:
            return (";", "")
        if key in _PERCENT_LANGS:
            return ("%", "")
        if key in _HTML_LANGS:
            return ("<!--", "-->")
        if key in _CBLOCK_LANGS:
            return ("/*", "*/")
    return ("#", "")


def _selected_block_range(editor: QPlainTextEdit) -> tuple[int, int]:
    """Return inclusive ``(start_block_num, end_block_num)`` for cursor or selection."""
    cursor = editor.textCursor()
    doc = editor.document()
    if not cursor.hasSelection():
        bn = cursor.blockNumber()
        return bn, bn

    sel_start = cursor.selectionStart()
    sel_end = cursor.selectionEnd()
    start_block = doc.findBlock(sel_start)
    end_block = doc.findBlock(sel_end)
    if end_block.position() == sel_end and sel_end > sel_start:
        prev_block = end_block.previous()
        if prev_block.isValid() and prev_block.blockNumber() >= start_block.blockNumber():
            end_block = prev_block
    return start_block.blockNumber(), end_block.blockNumber()


def _block_span_positions(editor: QPlainTextEdit, start_b: int, end_b: int) -> tuple[int, int]:
    """Return ``(start_pos, end_pos)`` covering full text of blocks ``start_b..end_b``."""
    doc = editor.document()
    first = doc.findBlockByNumber(start_b)
    last = doc.findBlockByNumber(end_b)
    # block.length() includes the trailing newline separator (except on the final block?
    # No: in QTextDocument every block's length() is len(text_u16) + 1).
    last_end = last.position() + max(0, last.length() - 1)
    return first.position(), last_end


def _replace_block_range(
    editor: QPlainTextEdit,
    start_b: int,
    end_b: int,
    new_lines: list[str],
) -> None:
    """Replace blocks ``start_b..end_b`` with *new_lines* in a single undoable edit block."""
    span_start, span_end = _block_span_positions(editor, start_b, end_b)
    cursor = editor.textCursor()
    cursor.beginEditBlock()
    try:
        cursor.setPosition(span_start)
        cursor.setPosition(span_end, QTextCursor.MoveMode.KeepAnchor)
        cursor.insertText("\n".join(new_lines))
    finally:
        cursor.endEditBlock()


def _select_blocks(editor: QPlainTextEdit, start_b: int, end_b: int) -> None:
    """Select full text of blocks ``start_b..end_b``."""
    span_start, span_end = _block_span_positions(editor, start_b, end_b)
    cursor = editor.textCursor()
    cursor.setPosition(span_start)
    cursor.setPosition(span_end, QTextCursor.MoveMode.KeepAnchor)
    editor.setTextCursor(cursor)


def duplicate_lines(editor: QPlainTextEdit) -> bool:
    """Duplicate the current line or all lines touched by the selection."""
    if editor.isReadOnly():
        return False

    doc = editor.document()
    orig_cursor = editor.textCursor()
    had_selection = orig_cursor.hasSelection()
    orig_col = orig_cursor.positionInBlock()
    start_b, end_b = _selected_block_range(editor)

    lines = [doc.findBlockByNumber(i).text() for i in range(start_b, end_b + 1)]
    _, span_end = _block_span_positions(editor, start_b, end_b)

    cursor = editor.textCursor()
    cursor.beginEditBlock()
    try:
        cursor.setPosition(span_end)
        cursor.insertText("\n" + "\n".join(lines))
    finally:
        cursor.endEditBlock()

    count = end_b - start_b + 1
    new_start_b = end_b + 1
    new_end_b = end_b + count
    if had_selection:
        _select_blocks(editor, new_start_b, new_end_b)
    else:
        target_block = doc.findBlockByNumber(new_start_b)
        if target_block.isValid():
            new_cursor = editor.textCursor()
            max_col = max(0, target_block.length() - 1)
            new_cursor.setPosition(target_block.position() + min(orig_col, max_col))
            editor.setTextCursor(new_cursor)
    return True


def move_lines_up(editor: QPlainTextEdit) -> bool:
    """Move the current line or selected line block up by one line."""
    if editor.isReadOnly():
        return False

    doc = editor.document()
    orig_cursor = editor.textCursor()
    had_selection = orig_cursor.hasSelection()
    orig_col = orig_cursor.positionInBlock()
    start_b, end_b = _selected_block_range(editor)
    if start_b <= 0:
        return False

    above_text = doc.findBlockByNumber(start_b - 1).text()
    moved_lines = [doc.findBlockByNumber(i).text() for i in range(start_b, end_b + 1)]
    _replace_block_range(editor, start_b - 1, end_b, moved_lines + [above_text])

    new_start_b = start_b - 1
    new_end_b = end_b - 1
    if had_selection:
        _select_blocks(editor, new_start_b, new_end_b)
    else:
        target = doc.findBlockByNumber(new_start_b)
        if target.isValid():
            c = editor.textCursor()
            c.setPosition(target.position() + min(orig_col, max(0, target.length() - 1)))
            editor.setTextCursor(c)
    return True


def move_lines_down(editor: QPlainTextEdit) -> bool:
    """Move the current line or selected line block down by one line."""
    if editor.isReadOnly():
        return False

    doc = editor.document()
    orig_cursor = editor.textCursor()
    had_selection = orig_cursor.hasSelection()
    orig_col = orig_cursor.positionInBlock()
    start_b, end_b = _selected_block_range(editor)
    if end_b >= doc.blockCount() - 1:
        return False

    moved_lines = [doc.findBlockByNumber(i).text() for i in range(start_b, end_b + 1)]
    below_text = doc.findBlockByNumber(end_b + 1).text()
    _replace_block_range(editor, start_b, end_b + 1, [below_text] + moved_lines)

    new_start_b = start_b + 1
    new_end_b = end_b + 1
    if had_selection:
        _select_blocks(editor, new_start_b, new_end_b)
    else:
        target = doc.findBlockByNumber(new_start_b)
        if target.isValid():
            c = editor.textCursor()
            c.setPosition(target.position() + min(orig_col, max(0, target.length() - 1)))
            editor.setTextCursor(c)
    return True


def toggle_comment(
    editor: QPlainTextEdit,
    language: str = "",
    filepath: str = "",
) -> bool:
    """Toggle language-aware line comments on the current line or selected lines."""
    if editor.isReadOnly():
        return False

    doc = editor.document()
    orig_cursor = editor.textCursor()
    had_selection = orig_cursor.hasSelection()
    start_b, end_b = _selected_block_range(editor)

    prefix, suffix = comment_tokens_for_language(language, filepath)
    lines = [doc.findBlockByNumber(i).text() for i in range(start_b, end_b + 1)]
    target_indices = [i for i, line in enumerate(lines) if line.strip()]
    if not target_indices:
        target_indices = [0]

    def _is_commented(line: str) -> bool:
        stripped = line.lstrip(" \t")
        if not stripped.startswith(prefix):
            return False
        if suffix:
            return stripped.rstrip(" \t").endswith(suffix)
        return True

    all_commented = all(_is_commented(lines[i]) for i in target_indices)
    new_lines = list(lines)

    if all_commented:
        for i in target_indices:
            line = lines[i]
            lead_len = len(line) - len(line.lstrip(" \t"))
            lead = line[:lead_len]
            rest = line[lead_len + len(prefix):]
            if rest.startswith(" "):
                rest = rest[1:]
            if suffix:
                trail_len = len(rest) - len(rest.rstrip(" \t"))
                trail = rest[len(rest) - trail_len:] if trail_len else ""
                core = rest[:len(rest) - trail_len] if trail_len else rest
                if core.endswith(suffix):
                    core = core[:-len(suffix)]
                    if core.endswith(" "):
                        core = core[:-1]
                rest = core + trail
            new_lines[i] = lead + rest
    else:
        non_empty_indents = [
            len(lines[i]) - len(lines[i].lstrip(" \t"))
            for i in target_indices
            if lines[i].strip()
        ]
        indent_col = min(non_empty_indents) if non_empty_indents else 0
        for i in target_indices:
            line = lines[i]
            if not line.strip():
                if suffix:
                    new_lines[i] = f"{prefix}  {suffix}"
                else:
                    new_lines[i] = f"{prefix} "
            else:
                if suffix:
                    new_lines[i] = f"{line[:indent_col]}{prefix} {line[indent_col:]} {suffix}"
                else:
                    new_lines[i] = f"{line[:indent_col]}{prefix} {line[indent_col:]}"

    _replace_block_range(editor, start_b, end_b, new_lines)
    if had_selection:
        _select_blocks(editor, start_b, end_b)
    else:
        target = doc.findBlockByNumber(start_b)
        if target.isValid():
            c = editor.textCursor()
            c.setPosition(target.position() + max(0, target.length() - 1))
            editor.setTextCursor(c)
    return True


def sort_lines(editor: QPlainTextEdit) -> bool:
    """Sort selected lines (or all lines when nothing is selected) in ascending order."""
    if editor.isReadOnly():
        return False

    doc = editor.document()
    orig_cursor = editor.textCursor()
    had_selection = orig_cursor.hasSelection()
    if had_selection:
        start_b, end_b = _selected_block_range(editor)
    else:
        start_b = 0
        end_b = doc.blockCount() - 1
        # Keep trailing newline at EOF instead of sorting the empty final block to line 1.
        if end_b > start_b and doc.findBlockByNumber(end_b).text() == "":
            end_b -= 1

    if end_b <= start_b:
        return False

    lines = [doc.findBlockByNumber(i).text() for i in range(start_b, end_b + 1)]
    sorted_lines = sorted(lines)
    if sorted_lines == lines:
        return False

    _replace_block_range(editor, start_b, end_b, sorted_lines)
    if had_selection:
        _select_blocks(editor, start_b, end_b)
    return True


def trim_trailing_whitespace(editor: QPlainTextEdit) -> bool:
    """Remove trailing spaces/tabs from selected lines or the entire document."""
    if editor.isReadOnly():
        return False

    doc = editor.document()
    orig_cursor = editor.textCursor()
    if orig_cursor.hasSelection():
        start_b, end_b = _selected_block_range(editor)
    else:
        start_b = 0
        end_b = doc.blockCount() - 1

    edits: list[tuple[int, int]] = []
    for bn in range(start_b, end_b + 1):
        block = doc.findBlockByNumber(bn)
        if not block.isValid():
            continue
        text = block.text()
        trimmed = text.rstrip(" \t")
        if len(trimmed) < len(text):
            # Trailing characters are ASCII spaces/tabs so UTF-16 length == char count.
            removed = len(text) - len(trimmed)
            end_pos = block.position() + max(0, block.length() - 1)
            edits.append((end_pos - removed, end_pos))

    if not edits:
        return False

    cursor = editor.textCursor()
    cursor.beginEditBlock()
    try:
        for del_start, del_end in reversed(edits):
            cursor.setPosition(del_start)
            cursor.setPosition(del_end, QTextCursor.MoveMode.KeepAnchor)
            cursor.removeSelectedText()
    finally:
        cursor.endEditBlock()
    return True
