"""
PygmentsHighlighter — Multi-language syntax highlighting engine with Pygments and fallback.

Uses pygments lexers and style sheets when available, automatically falling back
to regex-based CodeHighlighter rules when pygments is missing or for unknown formats.
"""
from __future__ import annotations

import logging
import os
import re
from typing import Any, Iterator, Optional

from PySide6.QtCore import QRegularExpression
from PySide6.QtGui import (
    QColor, QFont, QSyntaxHighlighter, QTextCharFormat, QTextDocument, QTextFormat,
)

try:
    import pygments  # noqa: F401 - availability probe
    from pygments.lexer import ExtendedRegexLexer, RegexLexer
    from pygments.lexers import get_lexer_by_name, get_lexer_for_filename
    from pygments.token import Comment as _CommentToken, Error as _ErrorToken, String as _StringToken
    from pygments.token import Whitespace as _WhitespaceToken, _TokenType
    from pygments.styles import get_style_by_name
    from pygments.util import ClassNotFound
    PYGMENTS_AVAILABLE: bool = True
except ImportError:
    PYGMENTS_AVAILABLE = False

logger = logging.getLogger(__name__)

# Lines longer than this (minified JS/JSON/CSS) are left unhighlighted so a
# single block can never stall the GUI thread.
MAX_HIGHLIGHT_LINE_LENGTH: int = 8192

# Lexer stacks deeper than this are truncated so the state table stays small.
_MAX_STACK_DEPTH: int = 32

# Languages that get no fallback regex colouring: highlighting English words
# in a log or README is noise, not syntax.
_PLAIN_LANGUAGES: frozenset[str] = frozenset({
    "", "text", "txt", "log", "out", "err", "csv", "tsv", "md", "markdown", "rst", "plain",
})

# Lexers that match a whole block comment with one regex lose it when the
# comment spans lines; these delimiters let the highlighter carry it over.
_HTML_COMMENT: tuple[str, str] = ("<!--", "-->")
_C_COMMENT: tuple[str, str] = ("/*", "*/")
_BLOCK_COMMENTS: dict[str, tuple[str, str]] = {
    **{lang: _HTML_COMMENT for lang in ("html", "xml", "xhtml", "svg", "vue", "xslt")},
    **{lang: _C_COMMENT for lang in (
        "c", "cpp", "c++", "objective-c", "objective-c++", "java", "javascript", "js",
        "typescript", "ts", "tsx", "jsx", "css", "scss", "less", "go", "rust", "swift",
        "kotlin", "scala", "csharp", "c#", "php", "dart", "groovy", "sql", "glsl", "cuda",
    )},
}
_IN_BLOCK_COMMENT = "#atb-block-comment"

_EXTRA_LEXER_ALIASES: dict[str, str] = {
    ".ini": "ini",
    "ini": "ini",
    ".cfg": "ini",
    "cfg": "ini",
    ".conf": "ini",
    "conf": "ini",
    ".properties": "properties",
    "properties": "properties",
}


_SHEBANG_RE = re.compile(r"^#!\s*(\S+)(?:\s+(\S+))?")


def _shebang_language(filepath: str) -> str:
    """Interpreter named by a ``#!`` line (``python``, ``bash``, ...), or ``""``."""
    try:
        with open(filepath, "rb") as fh:
            first = fh.readline(256).decode("utf-8", errors="replace")
    except OSError:  # Unreadable: no shebang lexer; extension rules still apply.
        return ""
    match = _SHEBANG_RE.match(first)
    if not match:
        return ""
    interpreter = os.path.basename(match.group(1))
    if interpreter == "env" and match.group(2):
        interpreter = match.group(2)
    # python3.12 -> python, node -> node
    return re.sub(r"[\d.]+$", "", interpreter)


def _utf16_offsets(text: str) -> Optional[list[int]]:
    """Code-point index -> UTF-16 offset table, or ``None`` when they coincide."""
    if text.isascii() or not any(ord(ch) > 0xFFFF for ch in text):
        return None
    offsets = [0] * (len(text) + 1)
    unit = 0
    for i, ch in enumerate(text):
        offsets[i] = unit
        unit += 2 if ord(ch) > 0xFFFF else 1
    offsets[len(text)] = unit
    return offsets


def _regex_tokens(lexer: Any, text: str, stack: tuple[str, ...]) -> tuple[list[tuple[int, Any, str]], tuple[str, ...]]:
    """Run a RegexLexer from *stack* and also return the stack it ends in.

    Mirrors ``RegexLexer.get_tokens_unprocessed`` (Pygments, BSD licence), which
    keeps its state stack private; the end stack is what lets a docstring or
    block comment carry on into the next line.
    """
    tokens: list[tuple[int, Any, str]] = []
    tokendefs = lexer._tokens
    statestack = list(stack)
    statetokens = tokendefs[statestack[-1]]
    pos = 0
    while True:
        for rexmatch, action, new_state in statetokens:
            m = rexmatch(text, pos)
            if not m:
                continue
            if action is not None:
                if type(action) is _TokenType:
                    tokens.append((pos, action, m.group()))
                else:
                    tokens.extend(action(lexer, m))
            pos = m.end()
            if new_state is not None:
                if isinstance(new_state, tuple):
                    for state in new_state:
                        if state == "#pop":
                            if len(statestack) > 1:
                                statestack.pop()
                        elif state == "#push":
                            statestack.append(statestack[-1])
                        else:
                            statestack.append(state)
                elif isinstance(new_state, int):
                    if abs(new_state) >= len(statestack):
                        del statestack[1:]
                    else:
                        del statestack[new_state:]
                elif new_state == "#push":
                    statestack.append(statestack[-1])
                statetokens = tokendefs[statestack[-1]]
            break
        else:
            if pos >= len(text):
                break
            if text[pos] == "\n":
                statestack = ["root"]
                statetokens = tokendefs["root"]
                tokens.append((pos, _WhitespaceToken, "\n"))
            else:
                tokens.append((pos, _ErrorToken, text[pos]))
            pos += 1
    if len(statestack) > _MAX_STACK_DEPTH:
        statestack = statestack[:1] + statestack[-(_MAX_STACK_DEPTH - 1):]
    return tokens, tuple(statestack)


class PygmentsHighlighter(QSyntaxHighlighter):
    """Multi-language syntax highlighter using Pygments with automatic fallback.

    Supports dynamic language switching by filename, extension, or language name,
    and responsive theme updates (light / dark).
    """

    def __init__(self, parent: Optional[QTextDocument] = None) -> None:
        super().__init__(parent)

        self._is_dark: bool = False
        self._current_language: str = "text"
        self._lexer: Any = None
        self._current_style: Any = None
        self._format_cache: dict[Any, QTextCharFormat] = {}
        # Lexer state stacks are stored as small ints in QTextBlock::userState so
        # Qt re-highlights the following lines whenever a line's end state changes.
        self._state_ids: dict[tuple[str, ...], int] = {}
        self._states: list[tuple[str, ...]] = []
        self._block_comment: Optional[tuple[str, str]] = None

        # Fallback regex rules and formats
        self._fallback_rules: list[tuple[QRegularExpression, QTextCharFormat]] = []
        self._fallback_comment_format = QTextCharFormat()
        self._comment_start_expression: QRegularExpression | None = QRegularExpression(r"/\*")
        self._comment_end_expression: QRegularExpression | None = QRegularExpression(r"\*/")

        # Initialize default theme & styles
        self._setup_fallback_rules()
        self._update_pygments_style()

    @property
    def current_language(self) -> str:
        """Return the current active syntax language name or alias."""
        return self._current_language

    @property
    def is_dark(self) -> bool:
        """Return True if dark theme is currently active."""
        return self._is_dark

    @property
    def is_using_pygments(self) -> bool:
        """Return True if Pygments is active and a valid lexer is loaded."""
        return bool(PYGMENTS_AVAILABLE and self._lexer is not None)

    def set_language(self, filepath_or_ext: str) -> None:
        """Detect and set syntax highlighting language from filename, extension, or language name.

        Args:
            filepath_or_ext: Path, filename (e.g. 'main.py', 'Dockerfile'),
                             extension (e.g. '.rs', 'json'), or alias ('cpp').
        """
        raw_name = (filepath_or_ext or "").strip()
        if not raw_name:
            self._lexer = None
            self._current_language = "text"
            self._update_comment_delimiters()
            self.rehighlight()
            return

        lexer = None
        if PYGMENTS_AVAILABLE:
            lexer = self._find_pygments_lexer(raw_name)
            if (lexer is None or getattr(lexer, "name", "") == "Text only") and not os.path.splitext(raw_name)[1]:
                interpreter = _shebang_language(raw_name) if os.path.isfile(raw_name) else ""
                if interpreter:
                    lexer = self._find_pygments_lexer(interpreter)

        if lexer is not None:
            self._lexer = lexer
            # Use lower-case primary alias or lexer name
            if getattr(lexer, "aliases", None) and lexer.aliases:
                self._current_language = lexer.aliases[0]
            else:
                self._current_language = lexer.name.lower()
        else:
            self._lexer = None
            # Fallback language name
            if raw_name.startswith("."):
                self._current_language = raw_name[1:].lower()
            elif "." in raw_name:
                self._current_language = raw_name.rsplit(".", 1)[-1].lower()
            else:
                self._current_language = raw_name.lower() if raw_name else "text"

        self._state_ids.clear()
        self._states.clear()
        self._block_comment = _BLOCK_COMMENTS.get(self._current_language.lower())
        self._update_comment_delimiters()
        self.rehighlight()

    def _update_comment_delimiters(self) -> None:
        """Select multi-line comment delimiters appropriate for the active language."""
        lang = self._current_language.lower()
        if lang in {"pas", "pp", "dpr", "lpr", "inc", "pascal", "delphi"}:
            self._comment_start_expression = QRegularExpression(r"/\*|\{")
            self._comment_end_expression = QRegularExpression(r"\*/|\}")
        elif lang in {
            "py", "python", "pyw", "json", "yaml", "yml", "toml",
            "sh", "bash", "zsh", "shell", "ini", "cfg", "txt", "text", "md", "markdown",
        }:
            self._comment_start_expression = None
            self._comment_end_expression = None
        else:
            self._comment_start_expression = QRegularExpression(r"/\*")
            self._comment_end_expression = QRegularExpression(r"\*/")

    def set_theme(self, is_dark: bool) -> None:
        """Switch syntax color theme between light and dark modes.

        Args:
            is_dark: True for dark mode, False for light mode.
        """
        if self._is_dark == is_dark and self._current_style is not None:
            return

        self._is_dark = is_dark
        self._setup_fallback_rules()
        self._update_pygments_style()
        self.rehighlight()

    def highlightBlock(self, text: str) -> None:
        """Highlight one line, carrying multi-line lexer state over from the previous line."""
        if not text or len(text) > MAX_HIGHLIGHT_LINE_LENGTH:
            # Keep the incoming state so a docstring around this line still continues.
            self.setCurrentBlockState(self.previousBlockState())
            return

        if self.is_using_pygments:
            try:
                self._highlight_pygments_block(text)
                return
            except Exception as exc:
                # If Pygments lexer fails on a particular line, fallback to regex
                logger.debug("Pygments highlightBlock failed, falling back to regex: %s", exc)

        if self._current_language.lower() in _PLAIN_LANGUAGES:
            self.setCurrentBlockState(-1)
            return
        self._highlight_fallback_block(text)

    def _state_id(self, stack: tuple[str, ...]) -> int:
        state_id = self._state_ids.get(stack)
        if state_id is None:
            state_id = len(self._states)
            self._state_ids[stack] = state_id
            self._states.append(stack)
        return state_id

    def _set_format_cp(self, start: int, length: int, fmt: QTextCharFormat, offsets: Optional[list[int]]) -> None:
        """setFormat() with code-point *start*/*length* converted to UTF-16 units."""
        if offsets is not None:
            begin, end = offsets[start], offsets[start + length]
            self.setFormat(begin, end - begin, fmt)
        else:
            self.setFormat(start, length, fmt)

    def _highlight_pygments_block(self, text: str) -> None:
        lexer = self._lexer
        offsets = _utf16_offsets(text)
        if not (isinstance(lexer, RegexLexer) and not isinstance(lexer, ExtendedRegexLexer)):
            self.setCurrentBlockState(-1)
            self._apply_tokens(lexer.get_tokens_unprocessed(text), text, offsets)
            return

        prev = self.previousBlockState()
        stack = self._states[prev] if 0 <= prev < len(self._states) else ("root",)
        delims = self._block_comment
        comment_fmt = self._get_format_for_token(_CommentToken.Multiline)
        start_at = 0
        if stack[-1] == _IN_BLOCK_COMMENT:
            stack = stack[:-1] or ("root",)
            close = text.find(delims[1]) if delims else -1
            if close == -1:
                self._set_format_cp(0, len(text), comment_fmt, offsets)
                self.setCurrentBlockState(self._state_id(stack + (_IN_BLOCK_COMMENT,)))
                return
            start_at = close + len(delims[1])
            self._set_format_cp(0, start_at, comment_fmt, offsets)

        # The trailing newline lets states such as triple-quoted strings see the line end.
        tokens, end_stack = _regex_tokens(lexer, text[start_at:] + "\n", stack)
        if start_at:
            tokens = [(pos + start_at, tok, val) for pos, tok, val in tokens]

        opener = self._unterminated_comment_start(text, tokens) if delims else -1
        if opener >= 0:
            tokens = [tok for tok in tokens if tok[0] < opener]
            self._set_format_cp(opener, len(text) - opener, comment_fmt, offsets)
            end_stack = stack + (_IN_BLOCK_COMMENT,)
        self.setCurrentBlockState(self._state_id(end_stack))
        self._apply_tokens(iter(tokens), text, offsets)

    def _unterminated_comment_start(self, text: str, tokens: list[tuple[int, Any, str]]) -> int:
        """Position of a block-comment opener that is not closed on this line, or -1."""
        assert self._block_comment is not None
        opener, closer = self._block_comment
        for pos, token_type, _value in tokens:
            if pos >= len(text) or token_type in _StringToken or token_type in _CommentToken.Single:
                continue
            if text.startswith(opener, pos) and text.find(closer, pos + len(opener)) == -1:
                return pos
        return -1

    def _apply_tokens(self, token_iter: Iterator[tuple[int, Any, str]], text: str, offsets: Optional[list[int]]) -> None:
        text_len = len(text)
        for index, token_type, value in token_iter:
            if index >= text_len:
                break
            length = min(len(value), text_len - index)
            if length <= 0:
                continue
            fmt = self._get_format_for_token(token_type)
            if (
                fmt.hasProperty(QTextFormat.Property.ForegroundBrush)
                or fmt.fontWeight() == QFont.Weight.Bold
                or fmt.fontItalic()
                or fmt.fontUnderline()
            ):
                self._set_format_cp(index, length, fmt, offsets)

    def _find_pygments_lexer(self, name: str) -> Any:
        """Find Pygments lexer by filename, alias, or extension."""
        # 0. Explicit config/ini aliases (e.g. .conf has no default filename glob in Pygments)
        ext = os.path.splitext(name)[1].lower()
        alias = _EXTRA_LEXER_ALIASES.get(ext) or _EXTRA_LEXER_ALIASES.get(name.lower())
        if alias:
            try:
                return get_lexer_by_name(alias, stripnl=False)
            except Exception as exc:  # Try the next lookup strategy.
                logger.debug("Pygments explicit alias lookup failed for %s -> %s: %s", name, alias, exc)

        # 1. Try filename / path if contains dot, slash, or matches well-known files
        try:
            if "." in name or "/" in name or "\\" in name or name in ("Dockerfile", "Makefile", "CMakeLists.txt"):
                return get_lexer_for_filename(name, stripnl=False)
        except Exception as exc:  # Try the next lookup strategy.
            logger.debug("Pygments filename lexer lookup failed for %s: %s", name, exc)

        # 2. Try by language alias / name
        try:
            return get_lexer_by_name(name, stripnl=False)
        except Exception as exc:  # Try the next lookup strategy.
            logger.debug("Pygments alias lexer lookup failed for %s: %s", name, exc)

        # 3. Try with prepended dummy extension
        if not name.startswith("."):
            try:
                return get_lexer_for_filename("dummy." + name, stripnl=False)
            except Exception as exc:  # No lexer: text shows unhighlighted.
                logger.debug("Pygments dummy-ext lexer lookup failed for %s: %s", name, exc)

        return None

    def _update_pygments_style(self) -> None:
        """Load Pygments style for light/dark theme and clear format cache."""
        self._format_cache.clear()
        if not PYGMENTS_AVAILABLE:
            self._current_style = None
            return

        style_name = "monokai" if self._is_dark else "default"
        try:
            self._current_style = get_style_by_name(style_name)
        except (ClassNotFound, Exception):
            try:
                self._current_style = get_style_by_name("default")
            except Exception:
                self._current_style = None

    def _get_format_for_token(self, token_type: Any) -> QTextCharFormat:
        """Convert Pygments token style definition to cached QTextCharFormat."""
        if token_type in self._format_cache:
            return self._format_cache[token_type]

        fmt = QTextCharFormat()
        if self._current_style is not None:
            try:
                style_def = self._current_style.style_for_token(token_type)
                color = style_def.get("color")
                if color:
                    fmt.setForeground(QColor(f"#{color}"))
                # Style backgrounds are ignored: they clash with the editor's
                # own light/dark palette (e.g. Monokai's error/string boxes).
                if style_def.get("bold"):
                    fmt.setFontWeight(QFont.Weight.Bold)
                if style_def.get("italic"):
                    fmt.setFontItalic(True)
                if style_def.get("underline"):
                    fmt.setFontUnderline(True)
            except Exception as exc:  # Token keeps the default format.
                logger.debug("Failed to resolve Pygments style for %s: %s", token_type, exc)

        self._format_cache[token_type] = fmt
        return fmt

    def _setup_fallback_rules(self) -> None:
        """Configure regular expression fallback rules and theme-specific formats."""
        self._fallback_rules.clear()

        # Theme color selection
        if self._is_dark:
            kw_color = QColor("#66D9EF")
            class_color = QColor("#A6E22E")
            comment_color = QColor("#808080")
            string_color = QColor("#E6DB74")
            number_color = QColor("#AE81FF")
        else:
            kw_color = QColor("#0033B3")
            class_color = QColor("#008080")
            comment_color = QColor("#808080")
            string_color = QColor("#067D17")
            number_color = QColor("#1750EB")

        kw_fmt = QTextCharFormat()
        kw_fmt.setForeground(kw_color)
        kw_fmt.setFontWeight(QFont.Weight.Bold)

        class_fmt = QTextCharFormat()
        class_fmt.setForeground(class_color)
        class_fmt.setFontWeight(QFont.Weight.Bold)

        comment_fmt = QTextCharFormat()
        comment_fmt.setForeground(comment_color)
        comment_fmt.setFontItalic(True)
        self._fallback_comment_format = comment_fmt

        string_fmt = QTextCharFormat()
        string_fmt.setForeground(string_color)

        number_fmt = QTextCharFormat()
        number_fmt.setForeground(number_color)

        # Keyword list for common languages (Python, Pascal, C/C++, JS, Go, Rust)
        keywords = [
            r"\bclass\b", r"\bdef\b", r"\bif\b", r"\belse\b", r"\belif\b",
            r"\bfor\b", r"\bwhile\b", r"\breturn\b", r"\bimport\b", r"\bfrom\b",
            r"\btry\b", r"\bexcept\b", r"\bfinally\b", r"\bwith\b", r"\bas\b",
            r"\band\b", r"\bor\b", r"\bnot\b", r"\bis\b", r"\bin\b",
            r"\blet\b", r"\bconst\b", r"\bvar\b", r"\bfunction\b", r"\bfn\b",
            r"\bstruct\b", r"\benum\b", r"\bimpl\b", r"\btrait\b", r"\bpub\b",
            r"\bbegin\b", r"\bend\b", r"\bprogram\b", r"\bprocedure\b",
            r"\btype\b", r"\binitialization\b", r"\buses\b", r"\binterface\b",
            r"\bimplementation\b", r"\bunit\b"
        ]

        for kw in keywords:
            self._fallback_rules.append((QRegularExpression(kw), kw_fmt))

        # Classes and types
        self._fallback_rules.append((QRegularExpression(r"\b[A-Za-z_][A-Za-z0-9_]*Type\b"), class_fmt))
        self._fallback_rules.append((QRegularExpression(r"\b[A-Z][A-Za-z0-9_]*\b"), class_fmt))

        # Numbers
        self._fallback_rules.append((QRegularExpression(r"\b[0-9]+(?:\.[0-9]+)?\b"), number_fmt))

        # Strings and line comments in one alternation, so whichever starts first
        # wins: "#" inside a string stays a string, a quote in a comment stays a comment.
        self._fallback_string_format = string_fmt
        self._string_or_comment = QRegularExpression(
            r'"[^"\\]*(?:\\.[^"\\]*)*"|\'[^\'\\]*(?:\\.[^\'\\]*)*\'|#[^\n]*|//[^\n]*'
        )

    def _highlight_fallback_block(self, text: str) -> None:
        """Apply fallback regex rules to a text block (QRegularExpression offsets are UTF-16)."""
        for pattern, fmt in self._fallback_rules:
            match_iterator = pattern.globalMatch(text)
            while match_iterator.hasNext():
                match = match_iterator.next()
                self.setFormat(match.capturedStart(), match.capturedLength(), fmt)

        match_iterator = self._string_or_comment.globalMatch(text)
        while match_iterator.hasNext():
            match = match_iterator.next()
            fmt = self._fallback_string_format if match.captured(0)[:1] in "\"'" else self._fallback_comment_format
            self.setFormat(match.capturedStart(), match.capturedLength(), fmt)

        # Multi-line comment block highlighting
        self.setCurrentBlockState(0)
        if self._comment_start_expression is None or self._comment_end_expression is None:
            return
        start_index = 0
        if self.previousBlockState() != 1:
            match = self._comment_start_expression.match(text)
            start_index = match.capturedStart()

        while start_index >= 0:
            match = self._comment_end_expression.match(text, start_index)
            end_index = match.capturedStart()
            if end_index == -1:
                self.setCurrentBlockState(1)
                comment_length = len(text) - start_index
            else:
                comment_length = end_index - start_index + match.capturedLength()

            self.setFormat(start_index, comment_length, self._fallback_comment_format)
            start_index = self._comment_start_expression.match(
                text, start_index + comment_length
            ).capturedStart()
