"""Remember static system-tool labels without retaining global widget callbacks."""

from __future__ import annotations

import re
from typing import TypeVar

from PySide6.QtWidgets import QAbstractButton, QGroupBox, QWidget

from atbcmder.core.i18n import tr

Widget = TypeVar("Widget", bound=QWidget)


def _escape_mnemonics(text: str) -> str:
    """Escape literal '&' as '&&' idempotently for widgets that parse mnemonics."""
    return re.sub(r"(?<!&)&(?!&)", "&&", text)


def remember_translation(widget: Widget, source: str) -> Widget:
    """Attach the English key to a static label or button owned by its dialog."""
    widget.setProperty("atbsys_translation_source", source)
    text = widget.title() if isinstance(widget, QGroupBox) else widget.text()
    widget.setProperty("atbsys_translation_text", text)
    return widget


def retranslate_widgets(root: QWidget) -> None:
    """Translate static labels while leaving current progress messages intact."""
    for widget in root.findChildren(QWidget):
        source = widget.property("atbsys_translation_source")
        previous = widget.property("atbsys_translation_text")
        if not source:
            continue
        if isinstance(widget, QGroupBox):
            if widget.title() == previous:
                text = _escape_mnemonics(tr(source))  # i18n: dynamic
                widget.setTitle(text)
                widget.setProperty("atbsys_translation_text", text)
        elif widget.text() == previous:
            text = tr(source)  # i18n: dynamic
            if isinstance(widget, QAbstractButton):
                text = _escape_mnemonics(text)
            widget.setText(text)
            widget.setProperty("atbsys_translation_text", text)
