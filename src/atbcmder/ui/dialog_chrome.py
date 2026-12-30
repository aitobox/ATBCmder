"""Shared lightweight, theme-aware dialog chrome building blocks.

Zero external dependencies: pure PySide6 widgets painted with ``QPainter``
and ``ThemeTokens`` so light, dark, and high-contrast modes stay legible on
both macOS and Linux. Under the ``classic`` theme, custom controls fall back
cleanly to standard Qt appearance.
"""
from __future__ import annotations

import os
import time

from PySide6.QtCore import QEvent, QRectF, QSize, Qt
from PySide6.QtGui import (
    QBrush,
    QColor,
    QFont,
    QFontMetrics,
    QIcon,
    QPainter,
    QPaintEvent,
    QPen,
    QPixmap,
)
from PySide6.QtWidgets import (
    QCheckBox,
    QFrame,
    QHBoxLayout,
    QLabel,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

from ..core.i18n import tr
from ..core.theme_manager import ThemeManager
from ..core.theme_metrics import font_px, insets, space
from .icons import get_alert_badge_icon, get_protocol_icon, get_symbol_icon
from .theme_binding import bind_theme


def make_hairline_divider(parent: QWidget | None = None) -> QFrame:
    """Return a crisp 1px horizontal hairline divider styled via QSS."""
    line = QFrame(parent)
    line.setObjectName("DialogHairline")
    line.setFrameShape(QFrame.Shape.HLine)
    line.setFrameShadow(QFrame.Shadow.Plain)
    line.setFixedHeight(1)
    line.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
    return line


def _format_card_size(size: int | None) -> str:
    if size is None or size < 0:
        return ""
    value = float(size)
    for unit in ("B", "KB", "MB", "GB", "TB"):
        if value < 1024.0 or unit == "TB":
            if unit == "B":
                return f"{int(value):,} {tr('bytes')}"
            return f"{value:.1f} {unit}"
        value /= 1024.0
    return f"{size:,} {tr('bytes')}"


def _format_card_mtime(mtime: float | None) -> str:
    if mtime is None:
        return ""
    try:
        return time.strftime("%Y-%m-%d %H:%M", time.localtime(mtime))
    except (OSError, ValueError):  # non-representable timestamp is omitted
        return ""


def _render_rounded_badge_pixmap(
    icon: QIcon,
    *,
    size: int,
    glyph_size: int,
    fill_color: str,
    border_color: str,
    dpr: int = 2,
) -> QPixmap:
    """Paint a rounded-square tinted badge (r=10) with a centered vector glyph."""
    pm = QPixmap(size * dpr, size * dpr)
    pm.setDevicePixelRatio(dpr)
    pm.fill(Qt.GlobalColor.transparent)
    painter = QPainter(pm)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
    painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, True)
    try:
        rect = QRectF(0.5, 0.5, size - 1.0, size - 1.0)
        painter.setBrush(QBrush(QColor(fill_color)))
        painter.setPen(QPen(QColor(border_color), 1.0))
        painter.drawRoundedRect(rect, 10.0, 10.0)
        offset = (size - glyph_size) // 2
        icon.paint(painter, offset, offset, glyph_size, glyph_size)
    finally:
        painter.end()
    return pm


class DialogCardFrame(QFrame):
    """Rounded card container in Stylish mode; neutral transparent wrapper in Classic."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("DialogCard")
        self.setFrameShape(QFrame.Shape.NoFrame)
        self.setFrameShadow(QFrame.Shadow.Plain)
        bind_theme(self, self._apply_theme)

    def _apply_theme(self) -> None:
        is_stylish = ThemeManager.instance().get_theme() == "stylish"
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, is_stylish)
        self.update()


class DialogHeaderBar(QWidget):
    """Sheet/dialog header with a crisp vector icon, bold title, and muted subtitle."""

    ICON_SIZE = 36
    BADGE_GLYPH_SIZE = 20
    CLASSIC_ICON_SIZE = 24

    def __init__(
        self,
        icon_kind: str = "",
        title: str = "",
        subtitle: str = "",
        *,
        symbol_name: str = "",
        icon_is_protocol: bool = False,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self._icon_kind = icon_kind
        self._symbol_name = symbol_name
        self._icon_is_protocol = icon_is_protocol

        layout = QHBoxLayout(self)
        layout.setContentsMargins(*insets("none"))
        layout.setSpacing(space("lg"))

        self.icon_label = QLabel(self)
        self.icon_label.setFixedSize(self.ICON_SIZE, self.ICON_SIZE)
        self.icon_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        layout.addWidget(self.icon_label, 0, Qt.AlignmentFlag.AlignTop)

        text_col = QVBoxLayout()
        text_col.setContentsMargins(0, 1, 0, 0)
        text_col.setSpacing(space("xxs"))

        self.title_label = QLabel(title, self)
        self.title_label.setWordWrap(True)
        title_font = QFont(self.title_label.font())
        title_font.setBold(True)
        title_font.setPixelSize(font_px("title3"))
        self.title_label.setFont(title_font)
        text_col.addWidget(self.title_label)

        self.subtitle_label = QLabel(subtitle, self)
        self.subtitle_label.setWordWrap(True)
        self.subtitle_label.setVisible(bool(subtitle))
        text_col.addWidget(self.subtitle_label)

        layout.addLayout(text_col, 1)
        bind_theme(self, self._apply_theme)

    def set_title(self, title: str) -> None:
        self.title_label.setText(title)

    def set_subtitle(self, subtitle: str) -> None:
        self.subtitle_label.setText(subtitle)
        self.subtitle_label.setVisible(bool(subtitle))

    def set_icon_kind(self, kind: str) -> None:
        self._icon_kind = kind
        self._apply_theme()

    def set_symbol_name(self, name: str) -> None:
        self._symbol_name = name
        self._apply_theme()

    def _apply_theme(self) -> None:
        tm = ThemeManager.instance()
        tokens = tm.tokens()
        is_stylish = tm.get_theme() == "stylish"
        dpr = max(2, int(round(self.devicePixelRatioF())))

        if self._symbol_name:
            self.icon_label.setVisible(True)
            icon = get_symbol_icon(self._symbol_name, size=32, color=tokens.accent)
            if is_stylish:
                self.icon_label.setPixmap(
                    _render_rounded_badge_pixmap(
                        icon,
                        size=self.ICON_SIZE,
                        glyph_size=self.BADGE_GLYPH_SIZE,
                        fill_color=tokens.file_current,
                        border_color=tokens.hairline,
                        dpr=dpr,
                    )
                )
            else:
                self.icon_label.setPixmap(
                    icon.pixmap(self.CLASSIC_ICON_SIZE, self.CLASSIC_ICON_SIZE)
                )
        elif self._icon_is_protocol:
            self.icon_label.setVisible(True)
            if is_stylish:
                icon = get_protocol_icon(self._icon_kind, self.BADGE_GLYPH_SIZE, tokens.accent)
                self.icon_label.setPixmap(
                    _render_rounded_badge_pixmap(
                        icon,
                        size=self.ICON_SIZE,
                        glyph_size=self.BADGE_GLYPH_SIZE,
                        fill_color=tokens.file_current,
                        border_color=tokens.hairline,
                        dpr=dpr,
                    )
                )
            else:
                icon = get_protocol_icon(self._icon_kind, self.CLASSIC_ICON_SIZE, tokens.accent)
                self.icon_label.setPixmap(
                    icon.pixmap(self.CLASSIC_ICON_SIZE, self.CLASSIC_ICON_SIZE)
                )
        elif self._icon_kind:
            self.icon_label.setVisible(True)
            icon = get_alert_badge_icon(self._icon_kind, self.ICON_SIZE)
            self.icon_label.setPixmap(icon.pixmap(self.ICON_SIZE, self.ICON_SIZE))
        else:
            self.icon_label.clear()
            self.icon_label.setVisible(False)

        self.title_label.setStyleSheet(
            f"color: {tokens.text}; font-weight: 600; font-size: {font_px('title3')}px;"
        )
        self.subtitle_label.setStyleSheet(
            f"color: {tokens.secondary}; font-size: {font_px('footnote')}px;"
        )


class _FileInfoCard(QWidget):
    """Owner-drawn rounded summary card for one side of a conflict dialog."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._role_label = ""
        self._path = ""
        self._meta = ""
        self._badges: list[tuple[str, str]] = []  # (text, token_role)
        self.setMinimumHeight(76)
        self.setMinimumWidth(180)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        bind_theme(self, self._repaint_on_theme)

    def _repaint_on_theme(self) -> None:
        self.update()

    def set_data(
        self,
        *,
        role_label: str,
        path: str,
        meta: str,
        badges: list[tuple[str, str]],
    ) -> None:
        self._role_label = role_label
        self._path = path
        self._meta = meta
        self._badges = list(badges)
        self.setToolTip(path)
        self.setAccessibleName(f"{role_label}: {path}")
        self.update()

    def paintEvent(self, event: QPaintEvent) -> None:
        tm = ThemeManager.instance()
        tokens = tm.tokens()
        dark = tm.is_dark()
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        try:
            rect = QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5)
            painter.setBrush(QBrush(QColor(tokens.surface)))
            painter.setPen(QPen(QColor(tokens.hairline), 1.0))
            painter.drawRoundedRect(rect, 8.0, 8.0)

            pad_x = 12.0
            inner_w = max(0.0, rect.width() - pad_x * 2)

            # Row 1: role eyebrow (left) + optional pill badges (right)
            eyebrow_font = QFont(self.font())
            eyebrow_font.setPixelSize(font_px("caption"))
            eyebrow_font.setWeight(QFont.Weight.DemiBold)
            painter.setFont(eyebrow_font)
            fm_eye = QFontMetrics(eyebrow_font)

            badge_x = rect.right() - pad_x
            badge_y = rect.top() + 10.0
            for badge_text, token_role in reversed(self._badges):
                tint = QColor(getattr(tokens, token_role, tokens.accent))
                bw = fm_eye.horizontalAdvance(badge_text) + 12.0
                bh = max(16.0, float(fm_eye.height()) + 2.0)
                badge_rect = QRectF(badge_x - bw, badge_y, bw, bh)
                fill = QColor(tint)
                fill.setAlpha(58 if dark else 34)
                painter.setBrush(QBrush(fill))
                painter.setPen(Qt.PenStyle.NoPen)
                painter.drawRoundedRect(badge_rect, bh / 2.0, bh / 2.0)
                painter.setPen(tint)
                painter.drawText(badge_rect, int(Qt.AlignmentFlag.AlignCenter), badge_text)
                badge_x -= bw + 5.0

            eyebrow_w = max(0.0, badge_x - (rect.left() + pad_x) - 4.0)
            painter.setPen(QColor(tokens.secondary))
            eyebrow_rect = QRectF(rect.left() + pad_x, rect.top() + 10.0, eyebrow_w, max(16.0, float(fm_eye.height()) + 2.0))
            painter.drawText(
                eyebrow_rect,
                int(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter | Qt.TextFlag.TextSingleLine),
                fm_eye.elidedText(self._role_label, Qt.TextElideMode.ElideRight, int(eyebrow_w)),
            )

            # Row 2: bold elided basename
            name_font = QFont(self.font())
            name_font.setPixelSize(font_px("body"))
            name_font.setWeight(QFont.Weight.DemiBold)
            painter.setFont(name_font)
            fm_name = QFontMetrics(name_font)
            base_name = os.path.basename(self._path.rstrip("/\\")) or self._path
            name_rect = QRectF(rect.left() + pad_x, rect.top() + 31.0, inner_w, max(18.0, float(fm_name.height()) + 2.0))
            painter.setPen(QColor(tokens.text))
            painter.drawText(
                name_rect,
                int(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter | Qt.TextFlag.TextSingleLine),
                fm_name.elidedText(base_name, Qt.TextElideMode.ElideMiddle, int(inner_w)),
            )

            # Row 3: metadata (size · mtime, or parent path for directories)
            meta_font = QFont(self.font())
            meta_font.setPixelSize(font_px("caption"))
            painter.setFont(meta_font)
            fm_meta = QFontMetrics(meta_font)
            meta_rect = QRectF(rect.left() + pad_x, rect.top() + 52.0, inner_w, max(16.0, float(fm_meta.height()) + 2.0))
            painter.setPen(QColor(tokens.secondary))
            painter.drawText(
                meta_rect,
                int(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter | Qt.TextFlag.TextSingleLine),
                fm_meta.elidedText(self._meta, Qt.TextElideMode.ElideMiddle, int(inner_w)),
            )
        finally:
            painter.end()


class FileCompareCardRow(QWidget):
    """Side-by-side Source vs. Destination comparison cards with Newer/Larger badges."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._src_path = ""
        self._dest_path = ""
        self._src_size: int | None = None
        self._src_mtime: float | None = None
        self._dest_size: int | None = None
        self._dest_mtime: float | None = None
        self._is_dir = False

        layout = QHBoxLayout(self)
        layout.setContentsMargins(*insets("none"))
        layout.setSpacing(space("md"))

        self.src_card = _FileInfoCard(self)
        self.dest_card = _FileInfoCard(self)
        layout.addWidget(self.src_card, 1)
        layout.addWidget(self.dest_card, 1)

    def set_entries(
        self,
        src_path: str,
        dest_path: str,
        *,
        src_size: int | None = None,
        src_mtime: float | None = None,
        dest_size: int | None = None,
        dest_mtime: float | None = None,
        is_dir: bool = False,
    ) -> None:
        self._src_path = src_path
        self._dest_path = dest_path
        self._src_size = src_size
        self._src_mtime = src_mtime
        self._dest_size = dest_size
        self._dest_mtime = dest_mtime
        self._is_dir = is_dir
        self.retranslate_ui()

    def _build_meta(self, path: str, size: int | None, mtime: float | None) -> str:
        if self._is_dir:
            return os.path.dirname(path.rstrip("/\\")) or path
        parts = [p for p in (_format_card_size(size), _format_card_mtime(mtime)) if p]
        return " · ".join(parts) if parts else tr("(unknown)")

    def retranslate_ui(self) -> None:
        src_badges: list[tuple[str, str]] = []
        dest_badges: list[tuple[str, str]] = []
        if not self._is_dir:
            if self._src_mtime is not None and self._dest_mtime is not None:
                if self._src_mtime > self._dest_mtime + 1.0:
                    src_badges.append((tr("Newer"), "accent"))
                elif self._dest_mtime > self._src_mtime + 1.0:
                    dest_badges.append((tr("Newer"), "accent"))
            if self._src_size is not None and self._dest_size is not None:
                if self._src_size > self._dest_size:
                    src_badges.append((tr("Larger"), "success"))
                elif self._dest_size > self._src_size:
                    dest_badges.append((tr("Larger"), "success"))

        self.src_card.set_data(
            role_label=tr("Source:").rstrip(":：").strip(),
            path=self._src_path,
            meta=self._build_meta(self._src_path, self._src_size, self._src_mtime),
            badges=src_badges,
        )
        self.dest_card.set_data(
            role_label=tr("Destination"),
            path=self._dest_path,
            meta=self._build_meta(self._dest_path, self._dest_size, self._dest_mtime),
            badges=dest_badges,
        )


class FilterPillCheckBox(QCheckBox):
    """QCheckBox subclass that owner-draws a compact rounded filter pill in stylish mode.

    Delegates completely to ``QCheckBox.paintEvent`` under ``classic`` theme so all
    existing signals, keyboard navigation, and accessibility behavior stay intact.
    """

    PILL_HEIGHT = 26

    def __init__(
        self,
        text: str,
        dot_role: str = "secondary",
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(text, parent)
        self._dot_role = dot_role
        self._hovered = False
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)
        bind_theme(self, self._repaint_on_theme)

    def _repaint_on_theme(self) -> None:
        self.updateGeometry()
        self.update()

    def _pill_font(self) -> QFont:
        font = QFont(self.font())
        font.setPixelSize(font_px("footnote"))
        if self.isChecked():
            font.setWeight(QFont.Weight.Medium)
        return font

    def sizeHint(self) -> QSize:
        if ThemeManager.instance().get_theme() != "stylish":
            return super().sizeHint()
        fm = QFontMetrics(self._pill_font())
        text_w = fm.horizontalAdvance(self.text().replace("&", ""))
        # left pad (10) + dot (6) + gap (6) + text + right pad (11)
        return QSize(text_w + 33, max(self.PILL_HEIGHT, fm.height() + 10))

    def minimumSizeHint(self) -> QSize:
        return self.sizeHint()

    def enterEvent(self, event: QEvent) -> None:
        self._hovered = True
        self.update()
        super().enterEvent(event)

    def leaveEvent(self, event: QEvent) -> None:
        self._hovered = False
        self.update()
        super().leaveEvent(event)

    def paintEvent(self, event: QPaintEvent) -> None:
        tm = ThemeManager.instance()
        if tm.get_theme() != "stylish":
            super().paintEvent(event)
            return

        tokens = tm.tokens()
        dark = tm.is_dark()
        dot_color = QColor(getattr(tokens, self._dot_role, tokens.secondary))
        checked = self.isChecked()
        enabled = self.isEnabled()

        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        try:
            rect = QRectF(self.rect()).adjusted(1.0, 1.0, -1.0, -1.0)
            radius = rect.height() / 2.0

            if checked:
                fill = QColor(dot_color)
                fill.setAlpha(62 if dark else 34)
                if self._hovered and enabled:
                    fill.setAlpha(82 if dark else 48)
                border = QColor(dot_color)
                border.setAlpha(125 if dark else 110)
            else:
                fill = QColor(tokens.chrome_hover if (self._hovered and enabled) else tokens.surface)
                border = QColor(tokens.hairline)

            if self.hasFocus():
                border = QColor(tokens.focus)
                pen = QPen(border, 2.0)
            else:
                pen = QPen(border, 1.0)

            painter.setBrush(QBrush(fill))
            painter.setPen(pen)
            painter.drawRoundedRect(rect, radius, radius)

            # Semantic dot indicator
            dot_r = 3.0
            dot_cx = rect.left() + 11.0
            dot_cy = rect.center().y()
            paint_dot = QColor(dot_color)
            if not checked or not enabled:
                paint_dot.setAlpha(135 if not checked else 90)
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(QBrush(paint_dot))
            painter.drawEllipse(QRectF(dot_cx - dot_r, dot_cy - dot_r, dot_r * 2.0, dot_r * 2.0))

            # Text label
            painter.setFont(self._pill_font())
            if not enabled:
                text_color = QColor(tokens.disabled_text)
            elif checked:
                text_color = QColor(tokens.text)
            else:
                text_color = QColor(tokens.secondary)
            painter.setPen(text_color)
            text_rect = QRectF(rect.left() + 20.0, rect.top(), max(0.0, rect.width() - 28.0), rect.height())
            painter.drawText(
                text_rect,
                int(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter | Qt.TextFlag.TextSingleLine),
                self.text().replace("&", ""),
            )
        finally:
            painter.end()
