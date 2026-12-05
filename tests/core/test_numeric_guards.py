"""Guard: a string is checked with ``str.isdecimal()``, not ``str.isdigit()``, before ``int()``.

``isdigit()`` is also true for superscripts and circled digits (``²``, ``①``), which
``int()`` rejects. Ten call sites guarded ``int()`` that way and raised ``ValueError`` on
such input: natural sort on a file named ``x1²``, an e-mail's Content-Disposition size,
a notebook's ANSI codes, an app bundle's version, the port field, and others.
"""

import ast
import sys

from tests._paths import ATBCMDER_ROOT


def test_every_decimal_character_parses_and_no_other_digit_does() -> None:
    """The premise of the guard, checked for every code point this Python knows."""
    for cp in range(sys.maxunicode + 1):
        c = chr(cp)
        if c.isdecimal():
            int(c)
        elif c.isdigit():
            try:
                int(c)
            except ValueError:
                continue
            raise AssertionError(f"int() accepted the non-decimal digit U+{cp:04X}")


def test_source_never_calls_isdigit() -> None:
    offenders = []
    for path in sorted(ATBCMDER_ROOT.rglob("*.py")):
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"), filename=str(path))):
            if isinstance(node, ast.Attribute) and node.attr == "isdigit":
                offenders.append(f"{path.relative_to(ATBCMDER_ROOT)}:{node.lineno}")
    assert not offenders, "use str.isdecimal() (what int() accepts) instead of isdigit(): " + ", ".join(offenders)
