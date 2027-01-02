"""Filter expressions for structured data, in the common ground of JSONPath and jq. Qt-free.

``$.items[*].name``, ``$..price`` and ``$.items[?(@.price < 10)]`` start at the whole document.
``.items[] | select(.price < 10) | .name`` and ``.price < 10`` start at each record when the
document is a list, and at the document otherwise. Names that are missing give no result.
"""
from __future__ import annotations

import operator
import re
from dataclasses import dataclass
from typing import Any, Callable, Iterable, Iterator, NoReturn, Optional, Sequence

Path = tuple["str | int", ...]
Hit = tuple[Path, Any]
Stage = Callable[[Path, Any, Any], Iterator[Hit]]  # (path, value, root) -> results
Test = Callable[[Any, Any], bool]  # (value, root)
Operand = Callable[[Any, Any], list[Any]]

MAX_DEPTH = 200
_START = re.compile(r"\$(?=[.\[|\s]|$)|\.(?=[A-Za-z_\[.|*\"]|$)|\.?\[|select\b|\(\s*\.")
_TOKEN = re.compile(
    r"\s*(?:(?P<number>-?\d+(?:\.\d+)?(?:[eE][+-]?\d+)?)|(?P<string>\"(?:[^\"\\]|\\.)*\"|'(?:[^'\\]|\\.)*')"
    r"|(?P<name>[^\W\d][\w-]*)|(?P<op>\.\.|==|!=|<=|>=|=~|&&|\|\||[$.@*?()\[\]:,|<>!])|(?P<bad>\S))")
_COMPARE: dict[str, Callable[[Any, Any], bool]] = {
    "==": operator.eq, "!=": operator.ne, "<": operator.lt, "<=": operator.le, ">": operator.gt, ">=": operator.ge,
    "=~": lambda value, pattern: re.search(pattern, value) is not None,
    "contains": lambda value, part: part in value,
}


class QueryError(ValueError):
    """The expression is malformed at character *position* (counted from 1)."""

    def __init__(self, position: int) -> None:
        super().__init__(f"syntax error at character {position}")
        self.position = position


#: Picks the numbers of the records to read from their count.
Rows = Callable[[int], Sequence[int]]


@dataclass(frozen=True)
class Query:
    """A compiled expression.

    On a list it runs on one record at a time, so the records can come from a file that is
    too large for the memory.
    """

    stages: tuple[Stage, ...]
    record_stages: tuple[Stage, ...]
    rows: Rows

    def run(self, data: Any) -> Iterator[Hit]:
        """Results with their paths in *data*."""
        if isinstance(data, list):
            yield from self.run_records(((row, data[row]) for row in self.rows(len(data))), data)
        else:
            yield from _chain(self.stages, 0, (), data, data)

    def run_records(self, records: Iterable[tuple[int, Any]], root: Any = None) -> Iterator[Hit]:
        """Results for numbered *records*, which should be those that :attr:`rows` picked."""
        for number, record in records:
            yield from _chain(self.record_stages, 0, (number,), record, root)


def is_query(text: str) -> bool:
    """True when *text* looks like an expression and not like words to search for."""
    return _START.match(text.strip()) is not None


def parse_query(text: str) -> Query:
    """Compile *text*; raises :class:`QueryError`."""
    return _Parser(text).query()


def _chain(stages: tuple[Stage, ...], index: int, path: Path, value: Any, root: Any) -> Iterator[Hit]:
    if index == len(stages):
        yield path, value
        return
    for next_path, next_value in stages[index](path, value, root):
        yield from _chain(stages, index + 1, next_path, next_value, root)


def _items(value: Any) -> Iterator[tuple[str | int, Any]]:
    if isinstance(value, dict):
        yield from value.items()
    elif isinstance(value, list):
        yield from enumerate(value)


def _every(path: Path, value: Any, _root: Any) -> Iterator[Hit]:
    for key, child in _items(value):
        yield (*path, key), child


def _descend(path: Path, value: Any, _root: Any) -> Iterator[Hit]:
    stack: list[Hit] = [(path, value)]
    while stack:
        path, value = stack.pop()
        yield path, value
        if len(path) < MAX_DEPTH:
            stack.extend(reversed([((*path, key), child) for key, child in _items(value)]))


def _member(name: str) -> Stage:
    def stage(path: Path, value: Any, _root: Any) -> Iterator[Hit]:
        if isinstance(value, dict) and name in value:
            yield (*path, name), value[name]
    return stage


def _element(index: int) -> Stage:
    def stage(path: Path, value: Any, _root: Any) -> Iterator[Hit]:
        if isinstance(value, list) and -len(value) <= index < len(value):
            position = index % len(value)
            yield (*path, position), value[position]
        elif isinstance(value, dict) and index in value:  # YAML with number keys
            yield (*path, index), value[index]
    return stage


def _slice(picked: slice) -> Stage:
    def stage(path: Path, value: Any, _root: Any) -> Iterator[Hit]:
        if isinstance(value, list):
            for position in range(len(value))[picked]:
                yield (*path, position), value[position]
    return stage


def _filter(test: Test, *, children: bool) -> Stage:
    def stage(path: Path, value: Any, root: Any) -> Iterator[Hit]:
        if not children:
            if test(value, root):
                yield path, value
            return
        for key, child in _items(value):
            if test(child, root):
                yield (*path, key), child
    return stage


class _Parser:
    def __init__(self, text: str) -> None:
        self._text = text
        self._tokens = [(m.lastgroup or "", m.group(m.lastgroup or 0), m.start(m.lastgroup or 0))
                        for m in _TOKEN.finditer(text)]
        self._at = 0
        #: What a first step of a "$" path means for a list: the records it picks, and the
        #: steps that replace it when they are read one by one.
        self._list_steps: dict[Stage, tuple[Rows, tuple[Stage, ...]]] = {
            _every: (range, ()), _descend: (range, (_descend,))}

    # -- tokens ------------------------------------------------------------

    def _peek(self, ahead: int = 0) -> tuple[str, str, int]:
        index = self._at + ahead
        return self._tokens[index] if index < len(self._tokens) else ("end", "", len(self._text))

    def _next(self) -> tuple[str, str, int]:
        token = self._peek()
        self._at += 1
        return token

    def _take(self, *values: str) -> bool:
        kind, value, _position = self._peek()
        if kind in ("op", "name") and value in values:
            self._at += 1
            return True
        return False

    def _expect(self, value: str) -> None:
        if not self._take(value):
            self._fail()

    def _fail(self) -> NoReturn:
        raise QueryError(self._peek()[2] + 1)

    # -- grammar -----------------------------------------------------------

    def query(self) -> Query:
        absolute = self._peek()[1] == "$"
        stages = self._stage()
        while self._take("|"):
            stages += self._stage()
        if self._peek()[0] != "end":
            self._fail()
        if not absolute:
            return Query(tuple(stages), tuple(stages), range)
        if not stages:
            return Query((), (), range)
        rows, replacement = self._list_steps.get(stages[0], (lambda _count: (), ()))
        return Query(tuple(stages), (*replacement, *stages[1:]), rows)

    def _stage(self) -> list[Stage]:
        if self._take("select"):
            self._expect("(")
            test = self._any()
            self._expect(")")
            return [_filter(test, children=False)]
        start = self._at
        if self._peek()[1] in (".", "$", "..", "["):
            stages = self._path()
            if self._peek()[1] in ("|", ""):
                return stages
            self._at = start
        test = self._any()  # ".price < 10" keeps the records for which it is true
        return [_filter(test, children=False)]

    def _path(self) -> list[Stage]:
        stages: list[Stage] = []
        if self._take("$", "@"):
            pass
        elif self._peek()[1] == "." and self._peek(1)[1] in ("", "|", "[", ")"):
            self._at += 1  # "." alone is the value itself
        while True:
            if self._take(".."):
                stages.append(_descend)
                if self._peek()[1] != "[":
                    stages.append(self._name())
            elif self._take("."):
                if self._peek()[1] != "[":
                    stages.append(self._name())
            elif self._take("["):
                stages.append(self._brackets())
            else:
                return stages

    def _name(self) -> Stage:
        kind, value, _position = self._peek()
        if value == "*" and kind == "op":
            self._at += 1
            return _every
        if kind == "name":
            self._at += 1
            return _member(value)
        if kind == "string":
            self._at += 1
            return _member(_unquote(value))
        self._fail()

    def _brackets(self) -> Stage:
        kind, value, _position = self._peek()
        if self._take("]"):
            return _every
        if self._take("*"):
            stage: Stage = _every
        elif self._take("?"):
            test = self._any()
            stage = _filter(test, children=True)
            self._list_steps[stage] = (range, (_filter(test, children=False),))
        elif kind == "string":
            self._at += 1
            stage = _member(_unquote(value))
        else:
            parts: list[Optional[int]] = [self._integer()]
            while self._take(":"):
                parts.append(self._integer())
            if len(parts) > 3 or (len(parts) == 1 and parts[0] is None) or (len(parts) == 3 and parts[2] == 0):
                self._fail()
            if len(parts) == 1:
                index = parts[0] or 0
                stage = _element(index)
                self._list_steps[stage] = (
                    lambda count: [index % count] if -count <= index < count else [], ())
            else:
                picked = slice(*parts)
                stage = _slice(picked)
                self._list_steps[stage] = (lambda count: range(count)[picked], ())
        self._expect("]")
        return stage

    def _integer(self) -> Optional[int]:
        kind, value, _position = self._peek()
        if kind != "number":
            return None
        if not value.lstrip("-").isdecimal():
            self._fail()
        self._at += 1
        return int(value)

    def _any(self) -> Test:
        tests = [self._all()]
        while self._take("or", "||"):
            tests.append(self._all())
        return tests[0] if len(tests) == 1 else lambda value, root: any(test(value, root) for test in tests)

    def _all(self) -> Test:
        tests = [self._test()]
        while self._take("and", "&&"):
            tests.append(self._test())
        return tests[0] if len(tests) == 1 else lambda value, root: all(test(value, root) for test in tests)

    def _test(self) -> Test:
        if self._take("not", "!"):
            inner = self._test()
            return lambda value, root: not inner(value, root)
        if self._take("("):
            inner = self._any()
            self._expect(")")
            return inner
        left = self._operand()
        if self._peek()[1] not in _COMPARE or self._peek()[0] == "string":
            return lambda value, root: any(found is not None and found is not False for found in left(value, root))
        name = self._next()[1]
        position = self._peek()[2]
        right = self._operand()
        if name == "=~":
            try:
                re.compile(str(right(None, None)[0]))
            except (re.error, IndexError):
                raise QueryError(position + 1) from None
        return _comparison(_COMPARE[name], left, right)

    def _operand(self) -> Operand:
        kind, value, _position = self._peek()
        constants = {"true": True, "false": False, "null": None}
        if kind == "string" or kind == "number" or (kind == "name" and value in constants):
            self._at += 1
            literal = (_unquote(value) if kind == "string" else constants[value] if kind == "name"
                       else float(value) if set(value) & set(".eE") else int(value))
            return lambda _value, _root: [literal]
        if value not in ("@", "$", ".", "..", "["):
            self._fail()
        from_root = value == "$"
        stages = tuple(self._path())
        return lambda current, root: [
            found for _path, found in _chain(stages, 0, (), root if from_root else current, root)]


def _comparison(compare: Callable[[Any, Any], bool], left: Operand, right: Operand) -> Test:
    def test(value: Any, root: Any) -> bool:
        for a in left(value, root):
            for b in right(value, root):
                try:
                    if compare(a, b):
                        return True
                except TypeError:  # text compared with a number: not a match
                    continue
        return False
    return test


def _unquote(text: str) -> str:
    return re.sub(r"\\(.)", lambda m: {"n": "\n", "t": "\t"}.get(m.group(1), m.group(1)), text[1:-1])
