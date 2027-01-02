"""The line format shared by iCalendar and vCard files: ``NAME;PARAMETER=value:content``. Qt-free."""
from __future__ import annotations

import base64
import binascii
import quopri
import re
from dataclasses import dataclass, field
from typing import Callable, Iterator, Optional

_FOLD_RE = re.compile(r"\r\n?|\n")
#: Splits a line head at ``;`` or its parameter values at ``,`` outside quotation marks.
_PARAMETER_RE = re.compile(r';((?:[^";]|"[^"]*")*)')
_ESCAPE_RE = re.compile(r"\\(.)", re.DOTALL)


@dataclass
class ContentLine:
    name: str
    value: str
    params: dict[str, str] = field(default_factory=dict)
    #: The values of ``TYPE`` and, in old files, of parameters without a name; lower case.
    types: tuple[str, ...] = ()

    @property
    def text(self) -> str:
        return unescape(self.value)

    def parts(self, separator: str = ";") -> list[str]:
        """The components of a structured value such as an address."""
        return [unescape(part) for part in split_value(self.value, separator)]

    def data(self) -> Optional[bytes]:
        """Embedded binary content; ``None`` for a link, which is never followed."""
        value = self.value
        if value[:5].lower() == "data:":
            head, _, value = value.partition(",")
            if not head.lower().endswith(";base64"):
                return None
        elif self.params.get("ENCODING", "").lower() not in ("b", "base64") and "base64" not in self.types:
            return None
        try:
            return base64.b64decode(re.sub(r"\s", "", value))
        except (binascii.Error, ValueError):
            return None


@dataclass
class Component:
    """What stands between ``BEGIN:name`` and ``END:name``."""

    name: str
    lines: list[ContentLine] = field(default_factory=list)
    children: list[Component] = field(default_factory=list)

    def find(self, name: str) -> Optional[ContentLine]:
        return next((line for line in self.lines if line.name == name), None)

    def all(self, name: str) -> list[ContentLine]:
        return [line for line in self.lines if line.name == name]

    def text(self, name: str) -> str:
        line = self.find(name)
        return line.text.strip() if line is not None else ""


def unescape(value: str) -> str:
    return _ESCAPE_RE.sub(lambda found: "\n" if found[1] in "nN" else found[1], value)


def split_value(value: str, separator: str) -> list[str]:
    """Split at *separator* unless a backslash stands before it."""
    return re.findall(rf"(?:^|(?<={re.escape(separator)}))((?:\\.|[^\\{re.escape(separator)}])*)", value, re.DOTALL)


def _unfolded(text: str) -> Iterator[str]:
    """Logical lines: a line that starts with a blank continues the one before."""
    pending: list[str] = []
    quoted_printable = False
    for raw in _FOLD_RE.split(text):
        if pending and quoted_printable and pending[-1].endswith("="):
            pending[-1] = pending[-1][:-1]
            pending.append(raw)
        elif pending and raw[:1] in (" ", "\t"):
            pending.append(raw[1:])
        else:
            if pending:
                yield "".join(pending)
            pending = [raw]
            quoted_printable = "QUOTED-PRINTABLE" in raw.partition(":")[0].upper()
    if pending:
        yield "".join(pending)


def _head_end(line: str) -> int:
    """Place of the colon after the parameters; a quoted parameter may hold colons too."""
    quoted = False
    for position, character in enumerate(line):
        if character == '"':
            quoted = not quoted
        elif character == ":" and not quoted:
            return position
    return line.find(":")


def parse_line(line: str) -> Optional[ContentLine]:
    end = _head_end(line)
    if end <= 0:
        return None
    head, value = line[:end], line[end + 1:]
    name = head.partition(";")[0].rpartition(".")[2].strip().upper()  # ``item1.TEL`` groups lines
    params: dict[str, str] = {}
    types: list[str] = []
    for part in _PARAMETER_RE.findall(head):
        key, equals, content = part.partition("=")
        key, content = key.strip().upper(), content.replace('"', "").strip()
        if not equals:
            types.append(key.lower())
        elif key == "TYPE":
            types += [item.strip().lower() for item in content.split(",")]
        else:
            params[key] = content
    if params.get("ENCODING", "").upper() == "QUOTED-PRINTABLE" or "quoted-printable" in types:
        try:
            decoded = quopri.decodestring(value.encode("utf-8", "surrogateescape"))
            value = decoded.decode(params.get("CHARSET", "utf-8"), "replace")
        except LookupError:  # an unknown character set
            value = decoded.decode("utf-8", "replace")
    return ContentLine(name, value, params, tuple(types))


def parse_components(text: str, *, check: Callable[[], None] = lambda: None) -> list[Component]:
    """The outermost components of *text*; *check* may raise to stop."""
    root = Component("")
    stack = [root]
    for number, raw in enumerate(_unfolded(text.removeprefix("\ufeff"))):
        if number % 512 == 0:
            check()
        line = parse_line(raw)
        if line is None:
            continue
        if line.name == "BEGIN" and len(stack) < 20:
            component = Component(line.value.strip().upper())
            stack[-1].children.append(component)
            stack.append(component)
        elif line.name == "END":
            # A missing END must not swallow the components that follow.
            names = [component.name for component in stack]
            name = line.value.strip().upper()
            if name in names[1:]:
                del stack[len(names) - 1 - names[::-1].index(name):]
        else:
            stack[-1].lines.append(line)
    return root.children
