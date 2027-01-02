"""Attachments, annotations and form fields of a PDF file, read with the optional ``pypdf``. Qt-free."""
from __future__ import annotations

import importlib.util
from dataclasses import dataclass, field
from typing import Any, Callable, Iterator

#: Package that is needed, and the extra of this application that installs it.
PACKAGE, EXTRA = "pypdf", "pdf-search"
MAX_ENTRIES = 5000
MAX_ATTACHMENT_BYTES = 512 * 1024 * 1024
_MAX_TEXT = 2000
#: Annotations that only belong to the page itself or to another annotation.
_HIDDEN_KINDS = frozenset({"/Link", "/Widget", "/Popup"})


@dataclass(frozen=True)
class Attachment:
    name: str
    size: int | None


@dataclass(frozen=True)
class Annotation:
    page: int
    kind: str
    author: str
    text: str


@dataclass(frozen=True)
class FormField:
    name: str
    value: str


@dataclass
class PdfDetails:
    attachments: list[Attachment] = field(default_factory=list)
    annotations: list[Annotation] = field(default_factory=list)
    fields: list[FormField] = field(default_factory=list)

    def __bool__(self) -> bool:
        return bool(self.attachments or self.annotations or self.fields)


def is_available() -> bool:
    return importlib.util.find_spec(PACKAGE) is not None


def _open(filepath: str, password: str) -> Any:
    from pypdf import PdfReader  # type: ignore[import-not-found]

    reader = PdfReader(filepath, strict=False)
    if reader.is_encrypted:
        reader.decrypt(password)
    return reader


def _text(value: Any) -> str:
    """A PDF value as readable text."""
    if value is None:
        return ""
    if isinstance(value, list):
        return ", ".join(_text(item) for item in value[:100])
    text = str(value)
    if text.startswith("/"):  # a name, such as the state of a check box
        text = text[1:]
    return text.replace("\0", "").strip()[:_MAX_TEXT]


def _resolve(value: Any) -> Any:
    return value.get_object() if hasattr(value, "get_object") else value


def _file_specs(reader: Any, check: Callable[[], None]) -> Iterator[tuple[str, Any]]:
    """Names and streams of all attached files: those of the document and those of its pages."""
    names = _resolve(reader.trailer["/Root"].get("/Names", {}))
    pending, seen = [_resolve(names.get("/EmbeddedFiles"))], 0
    while pending and seen < MAX_ENTRIES:
        check()
        node = _resolve(pending.pop(0))
        if not node:
            continue
        seen += 1
        entries = _resolve(node.get("/Names", []))
        for name, spec in zip(entries[::2], entries[1::2], strict=False):
            yield from _file_spec(_text(name), _resolve(spec))
        pending.extend(_resolve(node.get("/Kids", [])))
    for page in reader.pages:
        check()
        for reference in _resolve(page.get("/Annots")) or []:
            note = _resolve(reference)
            if note and note.get("/Subtype") == "/FileAttachment":
                yield from _file_spec("", _resolve(note.get("/FS")))


def _file_spec(name: str, spec: Any) -> Iterator[tuple[str, Any]]:
    if not hasattr(spec, "get"):
        return
    files = _resolve(spec.get("/EF")) or {}
    stream = _resolve(files.get("/UF") or files.get("/F"))
    if stream is not None:
        yield _text(spec.get("/UF") or spec.get("/F")) or name, stream


def read_details(filepath: str, password: str = "", check: Callable[[], None] = lambda: None) -> PdfDetails:
    """Read everything; parts that are damaged are left out."""
    reader = _open(filepath, password)
    result = PdfDetails()
    for name, stream in _file_specs(reader, check):
        size = _resolve(stream.get("/Params") or {}).get("/Size")
        result.attachments.append(Attachment(name, int(size) if size is not None else None))
        if len(result.attachments) >= MAX_ENTRIES:
            break
    for number, page in enumerate(reader.pages):
        check()
        for reference in _resolve(page.get("/Annots")) or []:
            note = _resolve(reference)
            if not note or note.get("/Subtype") in _HIDDEN_KINDS or len(result.annotations) >= MAX_ENTRIES:
                continue
            result.annotations.append(Annotation(
                number, _text(note.get("/Subtype")), _text(note.get("/T")), _text(note.get("/Contents"))))
    for name, entry in list((reader.get_fields() or {}).items())[:MAX_ENTRIES]:
        check()
        if entry.get("/FT") is not None:  # others only group fields
            result.fields.append(FormField(_text(entry.get("/TU")) or _text(name), _text(entry.get("/V"))))
    return result


def read_attachment(filepath: str, index: int, password: str = "", check: Callable[[], None] = lambda: None) -> bytes:
    """Contents of the attachment at *index* of ``PdfDetails.attachments``."""
    for number, (_name, stream) in enumerate(_file_specs(_open(filepath, password), check)):
        if number == index:
            data = stream.get_data()
            if len(data) > MAX_ATTACHMENT_BYTES:
                raise ValueError("attachment too large")
            return data
    raise LookupError(index)


def safe_name(name: str) -> str:
    """The file name alone, without any folder it asks for."""
    name = name.replace("\\", "/").rsplit("/", 1)[-1]
    return "".join(char for char in name if char.isprintable() and char not in ':*?"<>|').strip(". ") or "attachment"
