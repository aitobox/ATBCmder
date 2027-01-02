"""Parse unified diffs and git patches into files, hunks and a kind per line."""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Optional

# One byte per line of the patch.
OTHER, HEADER, HUNK, CONTEXT, ADDED, REMOVED = range(6)

_HUNK = re.compile(r"^@@ -\d+(?:,(\d+))? \+\d+(?:,(\d+))? @@")
_COMBINED_HUNK = re.compile(r"^(@{3,}) ")
_ESCAPE = re.compile(r'\\([0-7]{1,3}|.)')
_ESCAPES = {"n": "\n", "t": "\t", "r": "\r", "a": "\a", "b": "\b", "f": "\f", "v": "\v"}


@dataclass
class DiffFile:
    """One changed file. ``status`` is modified, added, deleted, renamed, copied or mode."""

    line: int
    old: str = ""
    new: str = ""
    status: str = "modified"
    binary: bool = False
    added: int = 0
    removed: int = 0
    #: Line numbers (from 0) of the hunk headers.
    hunks: list[int] = field(default_factory=list)

    @property
    def path(self) -> str:
        return self.old if self.status == "deleted" else self.new or self.old


@dataclass
class ParsedDiff:
    files: list[DiffFile]
    #: One of the constants above for every line.
    kinds: bytearray

    @property
    def added(self) -> int:
        return sum(item.added for item in self.files)

    @property
    def removed(self) -> int:
        return sum(item.removed for item in self.files)


def _clean_path(text: str, prefix: str = "") -> str:
    """Undo git quoting, drop the timestamp after a tab and the ``a/`` or ``b/`` prefix."""
    text = text.rstrip("\r")
    if text.startswith('"') and text.rfind('"') > 0:
        text = _unquote(text[1:text.rfind('"')])
    else:
        text = text.split("\t", 1)[0].rstrip()
    if text == "/dev/null":
        return ""
    return text[2:] if prefix and text.startswith(prefix) else text


def _unquote(text: str) -> str:
    raw = bytearray()
    position = 0
    for match in _ESCAPE.finditer(text):
        raw += text[position:match.start()].encode("utf-8")
        code = match.group(1)
        raw += bytes([int(code, 8) & 0xFF]) if code[0] in "01234567" else _ESCAPES.get(code, code).encode("utf-8")
        position = match.end()
    raw += text[position:].encode("utf-8")
    return raw.decode("utf-8", "replace")


def _git_paths(line: str) -> tuple[str, str]:
    """Both paths of a ``diff --git`` line; they are equal unless the file was renamed."""
    rest = line[len("diff --git "):].rstrip("\r")
    if rest.startswith('"'):
        end = rest.find('" ', 1)
        if end > 0:
            return _clean_path(rest[:end + 1], "a/"), _clean_path(rest[end + 2:], "b/")
    half = len(rest) // 2
    if len(rest) % 2 and rest[half] == " " and rest[2:half] == rest[half + 3:]:
        return rest[2:half], rest[half + 3:]
    left, separator, right = rest.partition(" b/")
    return (_clean_path(left, "a/"), right) if separator else (rest, rest)


def parse_diff(text: str) -> ParsedDiff:
    """Parse *text*. Lines that belong to no file, such as a commit message, stay ``OTHER``."""
    lines = text.split("\n")
    kinds = bytearray(len(lines))
    files: list[DiffFile] = []
    current: Optional[DiffFile] = None
    git = False  # the current file started with a ``diff --git`` line
    old_left = new_left = 0
    combined = 0  # columns of +/- markers inside a merge diff

    for number, line in enumerate(lines):
        if current is not None and (old_left > 0 or new_left > 0):
            mark = line[:1]
            if mark == "+":
                kinds[number] = ADDED
                current.added += 1
                new_left -= 1
                continue
            if mark == "-":
                kinds[number] = REMOVED
                current.removed += 1
                old_left -= 1
                continue
            if mark in (" ", "", "\r"):  # some tools strip the space of an empty context line
                kinds[number] = CONTEXT
                old_left -= 1
                new_left -= 1
                continue
            if mark == "\\":
                kinds[number] = CONTEXT
                continue
            old_left = new_left = 0  # damaged hunk: resume with headers

        if line.startswith("@@ "):
            match = _HUNK.match(line)
            if match and current is not None:
                kinds[number] = HUNK
                current.hunks.append(number)
                old_left = int(match.group(1) or 1)
                new_left = int(match.group(2) or 1)
                combined = 0
                continue
        elif line.startswith("@@@") and current is not None:
            match = _COMBINED_HUNK.match(line)
            if match:
                kinds[number] = HUNK
                current.hunks.append(number)
                combined = len(match.group(1)) - 1
                continue
        if line.startswith("diff --git ") or line.startswith(("diff --cc ", "diff --combined ")):
            git = True
            combined = 0
            current = DiffFile(number)
            if line.startswith("diff --git "):
                current.old, current.new = _git_paths(line)
            else:
                current.old = current.new = _clean_path(line.split(" ", 2)[2])
            files.append(current)
            kinds[number] = HEADER
            continue
        if combined and current is not None and line[:1] in (" ", "+", "-", "\\"):
            markers = line[:combined]
            if "+" in markers:
                kinds[number] = ADDED
                current.added += 1
            elif "-" in markers:
                kinds[number] = REMOVED
                current.removed += 1
            else:
                kinds[number] = CONTEXT
            continue
        if line.startswith("\\"):  # "\ No newline at end of file" after a complete hunk
            kinds[number] = CONTEXT
            continue
        if line.startswith("--- ") and number + 1 < len(lines) and lines[number + 1].startswith("+++ "):
            if not git or current is None or current.hunks:
                current = DiffFile(number)
                files.append(current)
                git = False
            old, new = _clean_path(line[4:], "a/"), _clean_path(lines[number + 1][4:], "b/")
            if not old:
                current.status = "added"
            elif not new:
                current.status = "deleted"
            current.old, current.new = old, new
            kinds[number] = HEADER
            continue
        if line.startswith("+++ ") and number and kinds[number - 1] == HEADER:
            kinds[number] = HEADER
            continue
        if current is not None and _extended_header(current, line, git):
            kinds[number] = HEADER
    for item in files:
        if item.status == "mode" and item.hunks:
            item.status = "modified"
    return ParsedDiff(files, kinds)


def _extended_header(item: DiffFile, line: str, git: bool) -> bool:
    """Apply a line between the file header and its first hunk; return True when it is one."""
    if line.startswith(("Binary files ", "GIT binary patch")):
        item.binary = True
        if line.startswith("Binary files /dev/null"):
            item.status = "added"
        elif line.rstrip().endswith("and /dev/null differ"):
            item.status = "deleted"
        return True
    if not git or item.hunks:
        return False
    for prefix, status in (("new file mode ", "added"), ("deleted file mode ", "deleted")):
        if line.startswith(prefix):
            item.status = status
            return True
    for prefix, status, side in (
        ("rename from ", "renamed", "old"), ("rename to ", "renamed", "new"),
        ("copy from ", "copied", "old"), ("copy to ", "copied", "new"),
    ):
        if line.startswith(prefix):
            item.status = status
            setattr(item, side, _clean_path(line[len(prefix):]))
            return True
    if line.startswith("old mode "):
        item.status = "mode"
        return True
    return line.startswith(("new mode ", "index ", "similarity index ", "dissimilarity index "))
