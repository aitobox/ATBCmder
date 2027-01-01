"""Open macro-enabled, template and slide-show OOXML files with python-docx / python-pptx.

Both libraries read these packages but refuse them by content type; the document
inside has the same structure as a plain ``.docx`` or ``.pptx``.
"""
from __future__ import annotations

from typing import IO, Any

_WORD_VARIANTS = (
    "application/vnd.ms-word.document.macroEnabled.main+xml",
    "application/vnd.openxmlformats-officedocument.wordprocessingml.template.main+xml",
    "application/vnd.ms-word.template.macroEnabledTemplate.main+xml",
)
_SLIDE_VARIANTS = (
    "application/vnd.openxmlformats-officedocument.presentationml.slideshow.main+xml",
    "application/vnd.openxmlformats-officedocument.presentationml.template.main+xml",
    "application/vnd.ms-powerpoint.slideshow.macroEnabled.main+xml",
    "application/vnd.ms-powerpoint.template.macroEnabled.main+xml",
)


def open_word_document(source: str | IO[bytes]) -> Any:
    """Like ``docx.Document`` but also for .docm, .dotx and .dotm."""
    from docx.opc.constants import CONTENT_TYPE as CT
    from docx.opc.part import PartFactory
    from docx.package import Package
    from docx.parts.document import DocumentPart

    for content_type in _WORD_VARIANTS:
        PartFactory.part_type_for.setdefault(content_type, DocumentPart)
    part = Package.open(source).main_document_part
    if part.content_type not in (CT.WML_DOCUMENT_MAIN, *_WORD_VARIANTS):
        raise ValueError(f"Not a Word document: {part.content_type}")
    return part.document


def open_presentation(source: str) -> Any:
    """Like ``pptx.Presentation`` but also for .ppsx, .ppsm, .potx and .potm."""
    from pptx.opc.constants import CONTENT_TYPE as CT
    from pptx.opc.package import PartFactory
    from pptx.package import Package
    from pptx.parts.presentation import PresentationPart

    for content_type in _SLIDE_VARIANTS:
        PartFactory.part_type_for.setdefault(content_type, PresentationPart)
    part = Package.open(source).main_document_part
    if part.content_type not in (CT.PML_PRESENTATION_MAIN, CT.PML_PRES_MACRO_MAIN, *_SLIDE_VARIANTS):
        raise ValueError(f"Not a PowerPoint presentation: {part.content_type}")
    return part.presentation
