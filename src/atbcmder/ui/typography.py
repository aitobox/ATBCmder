"""System font roles and logical geometry for scalable desktop controls."""
from __future__ import annotations

from typing import Literal

from PySide6.QtGui import QFont, QFontDatabase, QFontMetrics
from PySide6.QtWidgets import QFormLayout

FontRole = Literal["body", "control", "caption", "heading", "monospace"]


def font_for(role: FontRole, base_size: int) -> QFont:
    family = QFontDatabase.SystemFont.FixedFont if role == "monospace" else QFontDatabase.SystemFont.GeneralFont
    font = QFontDatabase.systemFont(family)
    size = base_size if role in ("body", "monospace") else max(10, base_size - (2 if role == "caption" else 1))
    font.setPointSize(size)
    if role == "heading":
        font.setWeight(QFont.Weight.DemiBold)
    return font


def row_height(font: QFont, minimum: int = 26) -> int:
    return max(minimum, QFontMetrics(font).height() + 6)


def configure_form(layout: QFormLayout) -> None:
    layout.setRowWrapPolicy(QFormLayout.RowWrapPolicy.WrapLongRows)
    layout.setHorizontalSpacing(16)
    layout.setVerticalSpacing(12)
    layout.setFieldGrowthPolicy(QFormLayout.FieldGrowthPolicy.AllNonFixedFieldsGrow)
