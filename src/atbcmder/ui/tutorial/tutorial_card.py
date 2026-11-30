"""
Floating tutorial callout card widget for ATBCmder onboarding.

Renders curriculum step information, keyboard shortcut badge, interactive
mode prompts, and navigation controls (Back, Next/Finish, Skip, Exit).
Adapts dynamically to light and dark themes with macOS HIG styling.
"""

from __future__ import annotations

import logging
from typing import TYPE_CHECKING, Callable, Optional

from PySide6.QtCore import QEvent, Qt, Signal
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (
    QFrame,
    QGraphicsDropShadowEffect,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

from atbcmder.core.i18n import on_language_changed, safe_tr, tr
from atbcmder.core.theme_metrics import font_px, insets, space
from atbcmder.ui.theme_binding import accent_fill, accent_pressed, accent_text

if TYPE_CHECKING:
    from atbcmder.ui.tutorial.tutorial_steps import TutorialStep

logger = logging.getLogger(__name__)


class TutorialCard(QFrame):
    """
    Floating callout card displaying tutorial step details and navigation controls.
    """

    next_requested = Signal()
    back_requested = Signal()
    skip_requested = Signal()
    exit_requested = Signal()

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("TutorialCard")
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        self.setFrameShape(QFrame.Shape.NoFrame)

        self._step_index: int = 1
        self._total_steps: int = 0
        self._current_step: Optional[TutorialStep] = None
        self._unsubscribe_i18n: Optional[Callable[[], None]] = None
        self._updating_style: bool = False
        self._theme_connected: bool = False

        self.setMinimumWidth(340)
        self.setMaximumWidth(460)
        self.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Minimum)

        # Drop shadow effect
        self._shadow = QGraphicsDropShadowEffect(self)
        self._shadow.setBlurRadius(24)
        self._shadow.setOffset(0, 4)
        self.setGraphicsEffect(self._shadow)

        # Build UI layout
        self._init_ui()

        # Connect to theme changes if available
        try:
            from atbcmder.core.theme_manager import ThemeManager

            ThemeManager.instance().theme_changed.connect(self._apply_theme_style)
            self._theme_connected = True
        except Exception as exc:  # Theme signal optional; the panel keeps its current colours.
            logger.debug("Failed to connect ThemeManager.theme_changed: %s", exc)

        # Apply initial theme styling
        self._apply_theme_style()

        # Subscribe to language changes
        self._unsubscribe_i18n = on_language_changed(self.retranslate_ui)

        # Apply initial text translations
        self.retranslate_ui()

        # Default to visible when created without a parent (standalone/test mode)
        if parent is None:
            self.setVisible(True)

    def _init_ui(self) -> None:
        layout = QVBoxLayout(self)
        layout.setContentsMargins(*insets("xl"))
        layout.setSpacing(space("md"))

        # Top row: Step badge and Shortcut badge
        header_layout = QHBoxLayout()
        header_layout.setContentsMargins(0, 0, 0, 0)
        header_layout.setSpacing(space("md"))

        self.step_badge = QLabel(self)
        self.step_badge.setObjectName("TutorialStepBadge")
        header_layout.addWidget(self.step_badge)

        header_layout.addStretch()

        self.shortcut_badge = QLabel(self)
        self.shortcut_badge.setObjectName("TutorialShortcutBadge")
        self.shortcut_badge.setVisible(False)
        header_layout.addWidget(self.shortcut_badge)

        layout.addLayout(header_layout)

        # Title
        self.title_label = QLabel(self)
        self.title_label.setObjectName("TutorialTitleLabel")
        self.title_label.setWordWrap(True)
        layout.addWidget(self.title_label)

        # Description — RichText so HTML anchors (e.g. Chapter 7 URL) are rendered
        self.desc_label = QLabel(self)
        self.desc_label.setObjectName("TutorialDescLabel")
        self.desc_label.setWordWrap(True)
        self.desc_label.setTextFormat(Qt.TextFormat.RichText)
        self.desc_label.setOpenExternalLinks(True)
        layout.addWidget(self.desc_label)

        # Interactive Mode B Prompt
        self.interactive_prompt_label = QLabel(self)
        self.interactive_prompt_label.setObjectName("TutorialPromptLabel")
        self.interactive_prompt_label.setWordWrap(True)
        self.interactive_prompt_label.setVisible(False)
        layout.addWidget(self.interactive_prompt_label)

        # Action Button Row (Exit on left; Back, Skip, Next on right)
        btn_layout = QHBoxLayout()
        btn_layout.setContentsMargins(*insets("none", "xs", "none", "none"))
        btn_layout.setSpacing(space("md"))

        self.exit_btn = QPushButton(self)
        self.exit_btn.setObjectName("TutorialExitBtn")
        self.exit_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.exit_btn.clicked.connect(self.exit_requested.emit)
        btn_layout.addWidget(self.exit_btn)

        btn_layout.addStretch()

        self.back_btn = QPushButton(self)
        self.back_btn.setObjectName("TutorialBackBtn")
        self.back_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.back_btn.setEnabled(False)
        self.back_btn.clicked.connect(self.back_requested.emit)
        btn_layout.addWidget(self.back_btn)

        self.skip_btn = QPushButton(self)
        self.skip_btn.setObjectName("TutorialSkipBtn")
        self.skip_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.skip_btn.setVisible(False)
        self.skip_btn.clicked.connect(self.skip_requested.emit)
        btn_layout.addWidget(self.skip_btn)

        self.next_btn = QPushButton(self)
        self.next_btn.setObjectName("TutorialNextBtn")
        self.next_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.next_btn.clicked.connect(self.next_requested.emit)
        btn_layout.addWidget(self.next_btn)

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
                self._shadow.setColor(QColor(0, 0, 0, 160))
                self.setStyleSheet(
                    f"""
                    QFrame#TutorialCard {{
                        background-color: #242426;
                        border: 1px solid #3A3A3C;
                        border-radius: 12px;
                    }}
                    QLabel#TutorialStepBadge {{
                        background-color: #1A365D;
                        color: #60A5FA;
                        border-radius: 6px;
                        padding: 3px 8px;
                        font-size: {font_px('caption')}px;
                        font-weight: 700;
                    }}
                    QLabel#TutorialShortcutBadge {{
                        background-color: #2C2C2E;
                        color: #FFFFFF;
                        border: 1px solid #48484A;
                        border-radius: 5px;
                        padding: 2px 7px;
                        font-size: {font_px('caption')}px;
                        font-weight: 600;
                    }}
                    QLabel#TutorialTitleLabel {{
                        color: #F2F2F7;
                        font-size: {font_px('subhead')}px;
                        font-weight: 700;
                    }}
                    QLabel#TutorialDescLabel {{
                        color: #C7C7CC;
                        font-size: {font_px('body')}px;
                        line-height: 1.4;
                    }}
                    QLabel#TutorialPromptLabel {{
                        background-color: #064E3B;
                        color: #6EE7B7;
                        border: 1px solid #047857;
                        border-radius: 6px;
                        padding: 6px 10px;
                        font-size: {font_px('footnote')}px;
                        font-weight: 500;
                    }}
                    QPushButton#TutorialExitBtn {{
                        background: transparent;
                        color: #98989D;
                        border: 1px solid transparent;
                        border-radius: 6px;
                        padding: 5px 10px;
                        font-size: {font_px('footnote')}px;
                    }}
                    QPushButton#TutorialExitBtn:hover {{
                        background-color: #3A3A3C;
                        color: #FFFFFF;
                    }}
                    QPushButton#TutorialBackBtn {{
                        background-color: #2C2C2E;
                        color: #F2F2F7;
                        border: 1px solid #3A3A3C;
                        border-radius: 6px;
                        padding: 5px 12px;
                        font-size: {font_px('footnote')}px;
                        font-weight: 500;
                    }}
                    QPushButton#TutorialBackBtn:hover {{
                        background-color: #3A3A3C;
                    }}
                    QPushButton#TutorialBackBtn:disabled {{
                        color: #636366;
                        border-color: #2C2C2E;
                        background-color: #1C1C1E;
                    }}
                    QPushButton#TutorialSkipBtn {{
                        background-color: transparent;
                        color: {accent_text()};
                        border: 1px solid #3A3A3C;
                        border-radius: 6px;
                        padding: 5px 12px;
                        font-size: {font_px('footnote')}px;
                        font-weight: 500;
                    }}
                    QPushButton#TutorialSkipBtn:hover {{
                        background-color: #2C2C2E;
                    }}
                    QPushButton#TutorialNextBtn {{
                        background-color: {accent_fill()};
                        color: #FFFFFF;
                        border: none;
                        border-radius: 6px;
                        padding: 6px 16px;
                        font-size: {font_px('footnote')}px;
                        font-weight: 600;
                    }}
                    QPushButton#TutorialNextBtn:hover {{
                        background-color: #2693FF;
                    }}
                    QPushButton#TutorialNextBtn:pressed {{
                        background-color: #0070E0;
                    }}
                    """
                )
            else:
                self._shadow.setColor(QColor(0, 0, 0, 70))
                self.setStyleSheet(
                    f"""
                    QFrame#TutorialCard {{
                        background-color: #FFFFFF;
                        border: 1px solid #D1D1D6;
                        border-radius: 12px;
                    }}
                    QLabel#TutorialStepBadge {{
                        background-color: #E8F2FF;
                        color: {accent_text()};
                        border-radius: 6px;
                        padding: 3px 8px;
                        font-size: {font_px('caption')}px;
                        font-weight: 700;
                    }}
                    QLabel#TutorialShortcutBadge {{
                        background-color: #F2F2F7;
                        color: #1C1C1E;
                        border: 1px solid #D1D1D6;
                        border-radius: 5px;
                        padding: 2px 7px;
                        font-size: {font_px('caption')}px;
                        font-weight: 600;
                    }}
                    QLabel#TutorialTitleLabel {{
                        color: #1C1C1E;
                        font-size: {font_px('subhead')}px;
                        font-weight: 700;
                    }}
                    QLabel#TutorialDescLabel {{
                        color: #3A3A3C;
                        font-size: {font_px('body')}px;
                        line-height: 1.4;
                    }}
                    QLabel#TutorialPromptLabel {{
                        background-color: #EDFDF2;
                        color: #166534;
                        border: 1px solid #BBF7D0;
                        border-radius: 6px;
                        padding: 6px 10px;
                        font-size: {font_px('footnote')}px;
                        font-weight: 500;
                    }}
                    QPushButton#TutorialExitBtn {{
                        background: transparent;
                        color: #8E8E93;
                        border: 1px solid transparent;
                        border-radius: 6px;
                        padding: 5px 10px;
                        font-size: {font_px('footnote')}px;
                    }}
                    QPushButton#TutorialExitBtn:hover {{
                        background-color: #E5E5EA;
                        color: #1C1C1E;
                    }}
                    QPushButton#TutorialBackBtn {{
                        background-color: #F2F2F7;
                        color: #1C1C1E;
                        border: 1px solid #D1D1D6;
                        border-radius: 6px;
                        padding: 5px 12px;
                        font-size: {font_px('footnote')}px;
                        font-weight: 500;
                    }}
                    QPushButton#TutorialBackBtn:hover {{
                        background-color: #E5E5EA;
                    }}
                    QPushButton#TutorialBackBtn:disabled {{
                        color: #AEAEB2;
                        border-color: #E5E5EA;
                        background-color: #F9F9FB;
                    }}
                    QPushButton#TutorialSkipBtn {{
                        background-color: transparent;
                        color: {accent_text()};
                        border: 1px solid #D1D1D6;
                        border-radius: 6px;
                        padding: 5px 12px;
                        font-size: {font_px('footnote')}px;
                        font-weight: 500;
                    }}
                    QPushButton#TutorialSkipBtn:hover {{
                        background-color: #F2F2F7;
                    }}
                    QPushButton#TutorialNextBtn {{
                        background-color: {accent_fill()};
                        color: #FFFFFF;
                        border: none;
                        border-radius: 6px;
                        padding: 6px 16px;
                        font-size: {font_px('footnote')}px;
                        font-weight: 600;
                    }}
                    QPushButton#TutorialNextBtn:hover {{
                        background-color: {accent_pressed()};
                    }}
                    QPushButton#TutorialNextBtn:pressed {{
                        background-color: #004FB0;
                    }}
                    """
                )
        finally:
            self._updating_style = False

    def set_step_info(self, step_index: int, total_steps: int, step: TutorialStep) -> None:
        """
        Update the card content with step information and adjust controls.
        """
        self._step_index = step_index
        self._total_steps = total_steps
        self._current_step = step

        self.title_label.setText(step.title)
        self.desc_label.setText(step.description)

        if step.shortcut_hint:
            self.shortcut_badge.setText(step.shortcut_hint)
            self.shortcut_badge.setVisible(True)
        else:
            self.shortcut_badge.setText("")
            self.shortcut_badge.setVisible(False)

        is_interactive = step.mode == "interactive"
        self.interactive_prompt_label.setVisible(is_interactive)
        self.skip_btn.setVisible(is_interactive)

        # Disable Back button on the first step
        self.back_btn.setEnabled(step_index > 1)

        # Retranslate labels & buttons according to current index/total
        self.retranslate_ui()

        self.adjustSize()

    def retranslate_ui(self, lang: str | None = None) -> None:
        """
        Retranslate user-facing texts on the card, including step title and description.
        """
        # Re-fetch step texts in the current language if a step is loaded
        if self._current_step is not None:
            try:
                from atbcmder.ui.tutorial.tutorial_steps import get_tutorial_steps
                all_steps = get_tutorial_steps()
                if 1 <= self._step_index <= len(all_steps):
                    fresh_step = all_steps[self._step_index - 1]
                    if fresh_step.id == self._current_step.id:
                        self._current_step = fresh_step
                        self.title_label.setText(fresh_step.title)
                        self.desc_label.setText(fresh_step.description)
                        if fresh_step.shortcut_hint:
                            self.shortcut_badge.setText(fresh_step.shortcut_hint)
                            self.shortcut_badge.setVisible(True)
                        else:
                            self.shortcut_badge.setText("")
                            self.shortcut_badge.setVisible(False)
            except Exception as exc:  # Badge keeps its previous text.
                logger.debug("Failed to resolve tutorial shortcut badge: %s", exc)

        if self._total_steps > 0:
            self.step_badge.setText(
                safe_tr("Step %d / %d", self._step_index, self._total_steps)
            )
        else:
            self.step_badge.setText("")

        self.interactive_prompt_label.setText(
            tr("Try pressing the shortcut or clicking the control...")
        )

        self.exit_btn.setText(tr("Exit"))
        self.back_btn.setText(tr("Back"))
        self.skip_btn.setText(tr("Skip"))

        if self._step_index >= self._total_steps and self._total_steps > 0:
            self.next_btn.setText(tr("Finish"))
        else:
            self.next_btn.setText(tr("Next Step"))

    def changeEvent(self, event: QEvent) -> None:
        if not self._updating_style and event.type() in (
            QEvent.Type.PaletteChange,
            QEvent.Type.ThemeChange,
        ):
            self._apply_theme_style()
        super().changeEvent(event)

    def cleanup(self) -> None:
        """
        Release i18n subscriber and ThemeManager signal.

        Must be called explicitly by the owner (TutorialEngine) because
        closeEvent is never delivered to child widgets by Qt.
        """
        if self._unsubscribe_i18n:
            try:
                self._unsubscribe_i18n()
            except Exception as exc:  # Best-effort teardown; nothing left to clean up.
                logger.debug("Failed to unsubscribe tutorial card i18n listener: %s", exc)
            self._unsubscribe_i18n = None
        if self._theme_connected:
            try:
                from atbcmder.core.theme_manager import ThemeManager

                ThemeManager.instance().theme_changed.disconnect(self._apply_theme_style)
            except Exception as exc:  # Best-effort teardown; nothing left to clean up.
                logger.debug("Failed to disconnect tutorial card theme listener: %s", exc)
            self._theme_connected = False

    def closeEvent(self, event: QEvent) -> None:
        """Redirect to cleanup() for top-level window scenarios."""
        self.cleanup()
        super().closeEvent(event)

    def show_success_tick(self) -> None:
        """
        Briefly animate the Next button as a green checkmark to confirm
        that the user's action was recognised. Reverts after 350ms.
        """
        from PySide6.QtCore import QTimer

        original_text = self.next_btn.text()
        original_style = self.next_btn.styleSheet()
        self.next_btn.setText("✓")
        self.next_btn.setStyleSheet(
            "QPushButton { background-color: #22C55E; color: white; "
            "border-radius: 6px; font-weight: bold; }"
        )

        def _restore() -> None:
            try:
                self.next_btn.setText(original_text)
                self.next_btn.setStyleSheet(original_style)
            except RuntimeError:
                pass  # widget already deleted

        QTimer.singleShot(350, _restore)
