"""Dependency-free SQL tokenizer and light formatter for the SQLite viewer.

The formatter only changes whitespace and the case of reserved words, so the statement
keeps its meaning.  Comments, strings and quoted identifiers pass through untouched.
"""
from __future__ import annotations

import re
from dataclasses import dataclass

_TOKEN_RE = re.compile(
    r"""
    (?P<space>\s+)
  | (?P<line_comment>--[^\n]*)
  | (?P<block_comment>/\*.*?(?:\*/|\Z))
  | (?P<string>[xX]?'(?:[^']|'')*(?:'|\Z))
  | (?P<quoted>"(?:[^"]|"")*(?:"|\Z)|`(?:[^`]|``)*(?:`|\Z)|\[[^\]]*(?:\]|\Z))
  | (?P<number>0[xX][0-9a-fA-F]+|(?:\d+(?:\.\d*)?|\.\d+)(?:[eE][+-]?\d+)?)
  | (?P<param>\?\d*|[:@$]\w+)
  | (?P<word>[^\W\d][\w$]*)
  | (?P<op>->>|->|\|\||<=|>=|<>|!=|==|<<|>>|.)
    """,
    re.VERBOSE | re.DOTALL,
)

#: Reserved words, which SQLite never accepts as bare identifiers, plus a few sort/CTE words.
KEYWORDS = frozenset("""
    ADD ALL ALTER AND AS ASC BETWEEN BY CASE CAST CHECK COLLATE COMMIT CONSTRAINT CREATE CROSS
    DEFAULT DELETE DESC DISTINCT DROP ELSE END ESCAPE EXCEPT EXISTS EXPLAIN FOREIGN FROM FULL GLOB
    GROUP HAVING IN INDEX INNER INSERT INTERSECT INTO IS ISNULL JOIN LEFT LIKE LIMIT MATCH NATURAL
    NOT NOTNULL NULL OFFSET ON OR ORDER OUTER OVER PARTITION PRIMARY RECURSIVE REFERENCES REGEXP
    RIGHT SELECT SET TABLE THEN TO TRANSACTION UNION UNIQUE UPDATE USING VALUES WHEN WHERE WINDOW WITH
""".split())

_CLAUSES = frozenset({
    "SELECT", "FROM", "WHERE", "HAVING", "LIMIT", "UNION", "EXCEPT", "INTERSECT", "VALUES", "SET",
    "WINDOW", "GROUP", "ORDER", "WITH",
})
_JOIN_WORDS = frozenset({"NATURAL", "LEFT", "RIGHT", "FULL", "INNER", "CROSS", "OUTER", "JOIN"})
_SPACED_BEFORE_PAREN = KEYWORDS - {"CAST"}
_INDENT = "  "


@dataclass(frozen=True)
class SqlToken:
    kind: str
    text: str
    #: Whitespace that preceded the token.
    leading: str = ""

    @property
    def unterminated(self) -> bool:
        text = self.text
        if self.kind == "block_comment":
            return len(text) < 4 or not text.endswith("*/")
        if self.kind == "string":
            body = text[1:] if text[0] in "xX" else text
            return body.count("'") % 2 == 1
        if self.kind == "quoted":
            return not text.endswith("]") if text[0] == "[" else text.count(text[0]) % 2 == 1
        return False


def tokenize_sql(sql: str) -> list[SqlToken]:
    """Split *sql* into tokens; whitespace is kept as each token's ``leading`` text."""
    tokens: list[SqlToken] = []
    leading = ""
    for match in _TOKEN_RE.finditer(sql):
        kind = match.lastgroup or "op"
        if kind == "space":
            leading = match.group()
            continue
        tokens.append(SqlToken(kind, match.group(), leading))
        leading = ""
    return tokens


def format_sql(sql: str) -> str:
    """Put clauses on their own lines, indent subqueries, and upper-case reserved words."""
    tokens = tokenize_sql(sql)
    if any(t.unterminated for t in tokens):
        return sql  # mid-edit text: leave it alone

    out: list[str] = []
    line_start = True
    indent = 0
    #: One entry per open "(": the indent to restore, or None for an inline group.
    parens: list[int | None] = []
    clause = [""]
    between = 0
    case_depth = 0
    prev: SqlToken | None = None
    prev_word = ""
    unary = False

    def newline(extra: int = 0) -> None:
        nonlocal line_start
        while out and out[-1] == " ":
            out.pop()
        if out and not out[-1].endswith("\n"):
            out.append("\n")
        if out:
            out.append(_INDENT * (indent + extra))
        line_start = True

    def peek_word(position: int) -> str:
        for token in tokens[position:]:
            if token.kind not in ("line_comment", "block_comment"):
                return token.text.upper() if token.kind == "word" else ""
        return ""

    for i, token in enumerate(tokens):
        text = token.text
        after_dot = prev is not None and prev.text == "."
        word = text.upper() if token.kind == "word" and not after_dot else ""
        if word in KEYWORDS:
            text = word
        inline = bool(parens) and parens[-1] is None

        if token.kind in ("line_comment", "block_comment"):
            if not line_start:
                if "\n" in token.leading:
                    newline()
                else:
                    out.append(" ")
            out.append(text)
            line_start = False
            if token.kind == "line_comment":
                newline()
            prev = SqlToken("comment", "")
            continue

        if text == ")" and parens:
            restore = parens.pop()
            clause.pop()
            if restore is not None:
                indent = restore
                newline()

        # Line breaks before this token.
        if not inline and not line_start:
            if word in _CLAUSES and not (word == "FROM" and prev_word == "DISTINCT"):
                newline()
            elif word in _JOIN_WORDS and prev_word not in _JOIN_WORDS and peek_word(i + 1) != "":
                newline()
            elif word == "OR" or (word == "AND" and not between):
                if not case_depth and clause[-1] in ("WHERE", "HAVING", "FROM"):
                    newline(1)

        # Space before this token.
        if not line_start and prev is not None:
            glued = (
                text in (",", ")", ";", ".")
                or prev.text in ("(", ".")
                or unary
                or (text == "(" and prev.kind in ("word", "quoted")
                    and not (prev_word and prev_word in _SPACED_BEFORE_PAREN)
                    and (not token.leading or prev_word == "CAST"))
            )
            if not glued:
                out.append(" ")

        out.append(text)
        line_start = False
        unary = text in ("-", "+", "~") and (
            prev is None or prev.kind in ("op", "comment") and prev.text != ")"
            or prev_word in KEYWORDS and prev_word not in ("NULL", "END")
        )

        if word == "BETWEEN":
            between += 1
        elif word == "AND" and between:
            between -= 1
        elif word == "CASE":
            case_depth += 1
        elif word == "END" and case_depth:
            case_depth -= 1
        if word in _CLAUSES and not inline:
            clause[-1] = word

        if text == "(":
            if peek_word(i + 1) in ("SELECT", "WITH", "VALUES"):
                parens.append(indent)
                indent += 1
                clause.append("")
                newline()
            else:
                parens.append(None)
                clause.append("")
        elif text == "," and not inline and clause[-1] in ("SELECT", "SET", "WITH"):
            newline(1)
        elif text == ";":
            indent = 0
            clause = [""]
            parens.clear()
            between = case_depth = 0
            if i + 1 < len(tokens):
                newline()

        prev = token
        prev_word = word

    return "".join(out).strip()
