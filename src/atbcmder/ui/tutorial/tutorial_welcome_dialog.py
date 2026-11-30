"""
Welcome onboarding dialog introducing first-time users to ATBCmder.

Presents a modern macOS-styled modal dialog introducing dual-panel concepts,
outlining the 5 core tutorial chapters, and prompting the user to start the
interactive tour or defer for later.
"""

from __future__ import annotations

import logging
from typing import Callable, Optional

from PySide6.QtCore import QEvent, Qt
from PySide6.QtWidgets import (
    QDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from atbcmder.core.i18n import on_language_changed, tr
from atbcmder.ui.utils import get_app_icon
from atbcmder.utils.qt_utils import safe_disconnect
from atbcmder.core.theme_metrics import font_px, insets, space
from atbcmder.ui.theme_binding import accent_fill, accent_pressed, accent_text

logger = logging.getLogger(__name__)


class TutorialWelcomeDialog(QDialog):
    """
    First-run welcome dialog presenting the interactive tutorial overview.
    """

    def __init__(self, parent: QWidget | None = None) -> None:
        qparent = parent if isinstance(parent, QWidget) else None
        super().__init__(qparent)
        self.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose, True)
        self.setObjectName("TutorialWelcomeDialog")
        self.setModal(True)
        self.resize(500, 550)
        self.setMinimumSize(460, 490)

        self._unsubscribe_i18n: Optional[Callable[[], None]] = None
        self._updating_style: bool = False
        self.bullet_labels: list[QLabel] = []
        self._bullet_dots: list[QLabel] = []

        self._init_ui()

        # Connect to theme changes if available
        try:
            from atbcmder.core.theme_manager import ThemeManager

            ThemeManager.instance().theme_changed.connect(self._apply_theme_style)
        except Exception as exc:  # Theme signal optional; the panel keeps its current colours.
            logger.debug("Failed to connect ThemeManager.theme_changed: %s", exc)

        # Apply initial theme styling
        self._apply_theme_style()

        # Subscribe to language changes
        self._unsubscribe_i18n = on_language_changed(self.retranslate_ui)

        # Apply initial text translations
        self.retranslate_ui()

    def _init_ui(self) -> None:
        layout = QVBoxLayout(self)
        layout.setContentsMargins(*insets("xxl"))
        layout.setSpacing(space("lg"))

        # Header section: App Icon + Titles
        top_layout = QHBoxLayout()
        top_layout.setSpacing(space("xl"))
        top_layout.setAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)

        self.icon_label = QLabel(self)
        self.icon_label.setObjectName("TutorialWelcomeIcon")
        self.icon_label.setFixedSize(64, 64)
        self.icon_label.setScaledContents(True)

        app_icon = get_app_icon()
        if not app_icon.isNull():
            pix = app_icon.pixmap(64, 64)
            if not pix.isNull():
                self.icon_label.setPixmap(pix)

        top_layout.addWidget(self.icon_label)

        titles_layout = QVBoxLayout()
        titles_layout.setSpacing(space("xs"))

        self.header_label = QLabel(self)
        self.header_label.setObjectName("TutorialWelcomeHeader")
        font_header = self.header_label.font()
        font_header.setPointSize(18)
        font_header.setBold(True)
        self.header_label.setFont(font_header)
        titles_layout.addWidget(self.header_label)

        self.subtitle_label = QLabel(self)
        self.subtitle_label.setObjectName("TutorialWelcomeSubtitle")
        self.subtitle_label.setWordWrap(True)
        titles_layout.addWidget(self.subtitle_label)

        top_layout.addLayout(titles_layout, 1)
        layout.addLayout(top_layout)

        # Curriculum / Feature overview container
        self.features_card = QFrame(self)
        self.features_card.setObjectName("TutorialWelcomeFeaturesCard")
        features_layout = QVBoxLayout(self.features_card)
        features_layout.setContentsMargins(*insets("xl", "lg"))
        features_layout.setSpacing(space("md"))

        for _ in range(8):
            row = QHBoxLayout()
            row.setSpacing(space("md"))
            row.setContentsMargins(0, 0, 0, 0)

            dot = QLabel("●", self.features_card)
            dot.setObjectName("TutorialWelcomeBulletDot")
            dot.setFixedWidth(16)
            dot.setAlignment(Qt.AlignmentFlag.AlignCenter)
            self._bullet_dots.append(dot)
            row.addWidget(dot)

            lbl = QLabel(self.features_card)
            lbl.setObjectName("TutorialWelcomeBulletText")
            lbl.setWordWrap(True)
            self.bullet_labels.append(lbl)
            row.addWidget(lbl, 1)

            features_layout.addLayout(row)

        layout.addWidget(self.features_card)

        # Reminder note
        self.reminder_label = QLabel(self)
        self.reminder_label.setObjectName("TutorialWelcomeReminder")
        self.reminder_label.setWordWrap(True)
        self.reminder_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        layout.addWidget(self.reminder_label)

        layout.addStretch()

        # Action Buttons row: [Maybe Later] [Start Tour]
        btn_layout = QHBoxLayout()
        btn_layout.setSpacing(space("lg"))
        btn_layout.setContentsMargins(*insets("none", "md", "none", "none"))

        btn_layout.addStretch()

        self.later_btn = QPushButton(self)
        self.later_btn.setObjectName("TutorialWelcomeLaterBtn")
        self.later_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.later_btn.clicked.connect(self.reject)
        btn_layout.addWidget(self.later_btn)

        self.start_btn = QPushButton(self)
        self.start_btn.setObjectName("TutorialWelcomeStartBtn")
        self.start_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.start_btn.setDefault(True)
        self.start_btn.clicked.connect(self.accept)
        btn_layout.addWidget(self.start_btn)

        layout.addLayout(btn_layout)

    def _is_dark_theme(self) -> bool:
        try:
            from atbcmder.core.theme_manager import ThemeManager

            if ThemeManager.instance().is_dark():
                return True
        except Exception as exc:  # Theme lookup is cosmetic; fall back to the light palette.
            logger.debug("ThemeManager dark check failed: %s", exc)
        return self.palette().window().color().lightness() < 128

    def _apply_theme_style(self, *args: object) -> None:
        if self._updating_style:
            return
        self._updating_style = True
        try:
            is_dark = self._is_dark_theme()
            if is_dark:
                self.setStyleSheet(
                    f"""
                    QDialog#TutorialWelcomeDialog {{
                        background-color: #1E1E1E;
                    }}
                    QLabel#TutorialWelcomeHeader {{
                        color: #FFFFFF;
                    }}
                    QLabel#TutorialWelcomeSubtitle {{
                        color: #A1A1A6;
                        font-size: {font_px('body')}px;
                        line-height: 1.4;
                    }}
                    QFrame#TutorialWelcomeFeaturesCard {{
                        background-color: #2C2C2E;
                        border: 1px solid #3A3A3C;
                        border-radius: 10px;
                    }}
                    QLabel#TutorialWelcomeBulletDot {{
                        color: {accent_text()};
                        font-size: {font_px('caption')}px;
                    }}
                    QLabel#TutorialWelcomeBulletText {{
                        color: #E5E5EA;
                        font-size: {font_px('body')}px;
                    }}
                    QLabel#TutorialWelcomeReminder {{
                        color: #8E8E93;
                        font-size: {font_px('caption')}px;
                    }}
                    QPushButton#TutorialWelcomeLaterBtn {{
                        background-color: #2C2C2E;
                        color: #F2F2F7;
                        border: 1px solid #3A3A3C;
                        border-radius: 6px;
                        padding: 7px 16px;
                        font-size: {font_px('body')}px;
                        font-weight: 500;
                    }}
                    QPushButton#TutorialWelcomeLaterBtn:hover {{
                        background-color: #3A3A3C;
                    }}
                    QPushButton#TutorialWelcomeLaterBtn:pressed {{
                        background-color: #48484A;
                    }}
                    QPushButton#TutorialWelcomeStartBtn {{
                        background-color: {accent_fill()};
                        color: #FFFFFF;
                        border: none;
                        border-radius: 6px;
                        padding: 7px 20px;
                        font-size: {font_px('body')}px;
                        font-weight: 600;
                    }}
                    QPushButton#TutorialWelcomeStartBtn:hover {{
                        background-color: #2693FF;
                    }}
                    QPushButton#TutorialWelcomeStartBtn:pressed {{
                        background-color: #0070E0;
                    }}
                    """
                )
            else:
                self.setStyleSheet(
                    f"""
                    QDialog#TutorialWelcomeDialog {{
                        background-color: #FAFAFC;
                    }}
                    QLabel#TutorialWelcomeHeader {{
                        color: #1C1C1E;
                    }}
                    QLabel#TutorialWelcomeSubtitle {{
                        color: #48484A;
                        font-size: {font_px('body')}px;
                        line-height: 1.4;
                    }}
                    QFrame#TutorialWelcomeFeaturesCard {{
                        background-color: #FFFFFF;
                        border: 1px solid #E5E5EA;
                        border-radius: 10px;
                    }}
                    QLabel#TutorialWelcomeBulletDot {{
                        color: {accent_text()};
                        font-size: {font_px('caption')}px;
                    }}
                    QLabel#TutorialWelcomeBulletText {{
                        color: #1C1C1E;
                        font-size: {font_px('body')}px;
                    }}
                    QLabel#TutorialWelcomeReminder {{
                        color: #8E8E93;
                        font-size: {font_px('caption')}px;
                    }}
                    QPushButton#TutorialWelcomeLaterBtn {{
                        background-color: #F2F2F7;
                        color: #1C1C1E;
                        border: 1px solid #D1D1D6;
                        border-radius: 6px;
                        padding: 7px 16px;
                        font-size: {font_px('body')}px;
                        font-weight: 500;
                    }}
                    QPushButton#TutorialWelcomeLaterBtn:hover {{
                        background-color: #E5E5EA;
                    }}
                    QPushButton#TutorialWelcomeLaterBtn:pressed {{
                        background-color: #D6D6DC;
                    }}
                    QPushButton#TutorialWelcomeStartBtn {{
                        background-color: {accent_fill()};
                        color: #FFFFFF;
                        border: none;
                        border-radius: 6px;
                        padding: 7px 20px;
                        font-size: {font_px('body')}px;
                        font-weight: 600;
                    }}
                    QPushButton#TutorialWelcomeStartBtn:hover {{
                        background-color: {accent_pressed()};
                    }}
                    QPushButton#TutorialWelcomeStartBtn:pressed {{
                        background-color: #004FB0;
                    }}
                    """
                )
        finally:
            self._updating_style = False

    def retranslate_ui(self, lang: str | None = None) -> None:
        """
        Retranslate user-facing texts on the dialog.
        """
        self.setWindowTitle(tr("Welcome to ATBCmder"))
        self.header_label.setText(tr("Welcome to ATBCmder!"))
        self.subtitle_label.setText(
            tr(
                "Take a quick 2-minute tour to learn the essential dual-panel operations and shortcuts."
            )
        )

        bullet_texts = [
            tr("Dual-panel navigation & switching"),
            tr("Safe file operations (new folder, copy, move)"),
            tr("Tab management & bookmarks"),
            tr("Quick path navigation & history"),
            tr("View modes & layout switching"),
            tr("File inspection (F3 Viewer & F4 Editor)"),
            tr("System tools (diagnostics, disk analysis, cleaner, uninstaller)"),
            tr("Advanced features (archives, search, sync, network)"),
        ]
        for lbl, text in zip(self.bullet_labels, bullet_texts, strict=True):
            lbl.setText(text)

        self.reminder_label.setText(
            tr("You can restart this tutorial at any time from Help → Interactive Tutorial.")
        )
        self.later_btn.setText(tr("Maybe Later"))
        self.start_btn.setText(tr("Start Tour"))

    def changeEvent(self, event: QEvent) -> None:
        if not self._updating_style and event.type() in (
            QEvent.Type.PaletteChange,
            QEvent.Type.ThemeChange,
        ):
            self._apply_theme_style()
        super().changeEvent(event)

    def _cleanup(self) -> None:
        if self._unsubscribe_i18n:
            self._unsubscribe_i18n()
            self._unsubscribe_i18n = None
        try:
            from atbcmder.core.theme_manager import ThemeManager

            safe_disconnect(ThemeManager.instance().theme_changed, self._apply_theme_style)
        except Exception as exc:  # Best-effort teardown; nothing left to clean up.
            logger.debug("Failed to disconnect ThemeManager.theme_changed: %s", exc)

    def accept(self) -> None:
        self._cleanup()
        super().accept()

    def reject(self) -> None:
        self._cleanup()
        super().reject()

    def closeEvent(self, event: QEvent) -> None:
        self._cleanup()
        super().closeEvent(event)
