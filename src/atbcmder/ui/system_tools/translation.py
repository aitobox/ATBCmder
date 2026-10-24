"""Remember static system-tool labels without retaining global widget callbacks."""

from typing import TypeVar

from PySide6.QtWidgets import QWidget

from atbcmder.core.i18n import tr

Widget = TypeVar("Widget", bound=QWidget)


def remember_translation(widget: Widget, source: str) -> Widget:
    """Attach the English key to a static label or button owned by its dialog."""
    widget.setProperty("atbsys_translation_source", source)
    widget.setProperty("atbsys_translation_text", widget.text())
    return widget


def retranslate_widgets(root: QWidget) -> None:
    """Translate static labels while leaving current progress messages intact."""
    for widget in root.findChildren(QWidget):
        source = widget.property("atbsys_translation_source")
        previous = widget.property("atbsys_translation_text")
        if source and widget.text() == previous:
            text = tr(source)  # i18n: dynamic
            widget.setText(text)
            widget.setProperty("atbsys_translation_text", text)
