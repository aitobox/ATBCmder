from __future__ import annotations
import os
import time
from typing import Optional
from PySide6.QtWidgets import (
    QVBoxLayout, QHBoxLayout, QLabel, QPushButton, 
    QWidget, QSplitter, QTreeView, QSpinBox, QLineEdit, QComboBox,
    QSlider
)
from PySide6.QtCore import Qt, QPointF, QEvent, QCoreApplication, QObject
from PySide6.QtGui import QWheelEvent, QKeyEvent, QResizeEvent
from .base_panel import BaseViewerPanel
from atbcmder.core.i18n import tr

try:
    from PySide6.QtPdf import QPdfDocument, QPdfBookmarkModel, QPdfSearchModel
    from PySide6.QtPdfWidgets import QPdfView
    QTPDF_AVAILABLE = True
except ImportError:
    QTPDF_AVAILABLE = False

class PdfPanel(BaseViewerPanel):
    """Viewer panel for PDF files using native PySide6.QtPdf."""

    SUPPORTED_EXTENSIONS = frozenset({".pdf"})
    REQUIRED_PACKAGES = []

    def __init__(self, parent=None):
        super().__init__(parent)
        self.layout = QVBoxLayout(self)
        self.layout.setContentsMargins(0, 0, 0, 0)
        self.layout.setSpacing(0)
        
        self.doc = None
        self.view = None
        self.bookmark_model = None
        self.search_model = None
        self.nav = None
        self._last_page_turn = 0
        
        if not QTPDF_AVAILABLE:
            error_lbl = QLabel(tr("PySide6.QtPdf is not available in this environment."))
            self.layout.addWidget(error_lbl)
            return

        self.doc = QPdfDocument(self)
        
        self.views_container = QWidget(self)
        self.views_layout = QHBoxLayout(self.views_container)
        self.views_layout.setContentsMargins(0, 0, 0, 0)
        self.views_layout.setSpacing(2)
        
        self.view = QPdfView(self.views_container)
        self.view.setDocument(self.doc)
        self.view.setPageMode(QPdfView.PageMode.MultiPage)
        self.view.setZoomMode(QPdfView.ZoomMode.FitToWidth)
        
        self.view_right = QPdfView(self.views_container)
        self.view_right.setDocument(self.doc)
        self.view_right.setPageMode(QPdfView.PageMode.MultiPage)
        self.view_right.setZoomMode(QPdfView.ZoomMode.FitToWidth)
        self.view_right.hide()
        
        self.views_layout.addWidget(self.view)
        self.views_layout.addWidget(self.view_right)
        
        self.nav = self.view.pageNavigator()
        self.nav_right = self.view_right.pageNavigator()
        
        # Search Model Setup
        self.search_model = QPdfSearchModel(self)
        self.search_model.setDocument(self.doc)
        self.view.setSearchModel(self.search_model)
        self.view_right.setSearchModel(self.search_model)
        
        # --- Top Controls ---
        self.toolbar_widget = QWidget(self)
        self.toolbar_layout = QHBoxLayout(self.toolbar_widget)
        self.toolbar_layout.setContentsMargins(5, 5, 5, 5)
        
        # View Controls
        self.toggle_bookmarks_btn = QPushButton(tr("Bookmarks"))
        self.toggle_bookmarks_btn.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.toggle_bookmarks_btn.setAutoDefault(False)
        self.toggle_bookmarks_btn.setCheckable(True)
        self.toggle_bookmarks_btn.setChecked(False)
        self.toggle_bookmarks_btn.clicked.connect(self._toggle_bookmarks)
        
        self.toggle_dual_btn = QPushButton(tr("Dual View"))
        self.toggle_dual_btn.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.toggle_dual_btn.setAutoDefault(False)
        self.toggle_dual_btn.setCheckable(True)
        self.toggle_dual_btn.clicked.connect(self._toggle_dual_mode)
        
        self.toggle_page_mode_btn = QPushButton(tr("Single Page"))
        self.toggle_page_mode_btn.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.toggle_page_mode_btn.setAutoDefault(False)
        self.toggle_page_mode_btn.setCheckable(True)
        self.toggle_page_mode_btn.clicked.connect(self._toggle_page_mode)
        
        # Navigation
        self.prev_btn = QPushButton("◀")
        self.prev_btn.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.prev_btn.setAutoDefault(False)
        self.prev_btn.setToolTip(tr("Previous Page"))
        self.prev_btn.clicked.connect(self._nav_prev)
        
        self.page_spin = QSpinBox(self)
        self.page_spin.setMinimum(1)
        self.page_spin.setMaximum(1)
        self.page_spin.editingFinished.connect(self._jump_to_spin_page)
        
        self.total_lbl = QLabel("/ 0")
        
        self.next_btn = QPushButton("▶")
        self.next_btn.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.next_btn.setAutoDefault(False)
        self.next_btn.setToolTip(tr("Next Page"))
        self.next_btn.clicked.connect(self._nav_next)
        
        # Zoom Controls
        self.zoom_combo = QComboBox(self)
        self.zoom_combo.setEditable(True)
        zoom_presets = ["25%", "50%", "75%", "100%", "125%", "150%", "200%", "300%", tr("Fit width"), tr("Fit height")]
        self.zoom_combo.addItems(zoom_presets)
        self.zoom_combo.setCurrentText(tr("Fit width"))
        self.zoom_combo.setToolTip(tr("Zoom (Control + Mouse Wheel)"))
        self.zoom_combo.activated.connect(self._on_zoom_combo_activated)
        
        self.zoom_slider = QSlider(Qt.Orientation.Horizontal)
        self.zoom_slider.setMinimum(10)
        self.zoom_slider.setMaximum(500)
        self.zoom_slider.setValue(100)
        self.zoom_slider.setFixedWidth(100)
        self.zoom_slider.setToolTip(tr("Zoom (Control + Mouse Wheel)"))
        self.zoom_slider.valueChanged.connect(self._on_zoom_slider_changed)
        
        # Search Controls
        self.search_input = QLineEdit()
        self.search_input.setPlaceholderText(tr("Search..."))
        self.search_input.setMaximumWidth(150)
        self.find_prev_btn = QPushButton(tr("Find Prev"))
        self.find_next_btn = QPushButton(tr("Find Next"))
        self.find_prev_btn.setEnabled(False)
        self.find_next_btn.setEnabled(False)
        
        self.search_input.textChanged.connect(self._on_search_text_changed)
        self.search_input.returnPressed.connect(self._find_next)
        self.find_next_btn.clicked.connect(self._find_next)
        self.find_prev_btn.clicked.connect(self._find_prev)
        
        # Add to layout
        self.toolbar_layout.addWidget(self.toggle_bookmarks_btn)
        self.toolbar_layout.addWidget(self.toggle_dual_btn)
        self.toolbar_layout.addWidget(self.toggle_page_mode_btn)
        self.toolbar_layout.addSpacing(10)
        self.toolbar_layout.addWidget(self.zoom_combo)
        self.toolbar_layout.addSpacing(5)
        self.toolbar_layout.addWidget(self.zoom_slider)
        
        self.toolbar_layout.addStretch()
        
        self.toolbar_layout.addWidget(self.prev_btn)
        self.toolbar_layout.addWidget(self.page_spin)
        self.toolbar_layout.addWidget(self.total_lbl)
        self.toolbar_layout.addWidget(self.next_btn)
        
        self.toolbar_layout.addStretch()
        
        self.toolbar_layout.addWidget(self.search_input)
        self.toolbar_layout.addWidget(self.find_prev_btn)
        self.toolbar_layout.addWidget(self.find_next_btn)
        
        self.layout.addWidget(self.toolbar_widget)
        
        # --- Splitter (Bookmarks + View) ---
        self.splitter = QSplitter(Qt.Orientation.Horizontal, self)
        
        self.bookmark_view = QTreeView(self.splitter)
        self.bookmark_view.setHeaderHidden(True)
        self.bookmark_view.setAlternatingRowColors(True)
        self.bookmark_model = QPdfBookmarkModel(self)
        self.bookmark_model.setDocument(self.doc)
        self.bookmark_view.setModel(self.bookmark_model)
        self.bookmark_view.activated.connect(self._bookmark_activated)
        
        self.splitter.addWidget(self.bookmark_view)
        self.splitter.addWidget(self.views_container)
        
        # Default ratio 1:3
        self.splitter.setStretchFactor(0, 1)
        self.splitter.setStretchFactor(1, 3)
        
        self.layout.addWidget(self.splitter, stretch=1)
        
        # Sync navigation back to UI
        self.nav.currentPageChanged.connect(self._on_page_changed)
        self.view.zoomFactorChanged.connect(self._on_zoom_changed)
        
        self._syncing_scroll = False
        self.view.verticalScrollBar().valueChanged.connect(self._sync_scroll)
        self.view_right.verticalScrollBar().valueChanged.connect(self._sync_scroll)
        
        self.bookmark_view.viewport().installEventFilter(self)
        self.view.viewport().installEventFilter(self)
        self.view_right.viewport().installEventFilter(self)
        self.view.installEventFilter(self)
        self.view_right.installEventFilter(self)

    def eventFilter(self, obj: QObject, event: QEvent) -> bool:
        if not QTPDF_AVAILABLE:
            return super().eventFilter(obj, event)
            
        # 1. Forward bookmark scroll to PDF view
        if obj == self.bookmark_view.viewport():
            if event.type() == QEvent.Type.Wheel:
                # Send a copy to the PDF view
                new_event = QWheelEvent(
                    event.position(), event.globalPosition(), 
                    event.pixelDelta(), event.angleDelta(), 
                    event.buttons(), event.modifiers(), 
                    event.phase(), event.inverted()
                )
                QCoreApplication.postEvent(self.view.viewport(), new_event)
                # DO NOT return True, so bookmark view also scrolls natively
                
            elif event.type() == QEvent.Type.KeyPress:
                key = event.key()
                if key in (Qt.Key.Key_PageUp, Qt.Key.Key_PageDown):
                    new_event = QKeyEvent(
                        QEvent.Type.KeyPress, key, event.modifiers(), event.text()
                    )
                    QCoreApplication.postEvent(self.view.viewport(), new_event)
                    return True
                    
        # 1.5 Control + Wheel for zoom
        if event.type() == QEvent.Type.Wheel and obj in (self.view.viewport(), self.view_right.viewport()):
            if event.modifiers() & Qt.KeyboardModifier.MetaModifier:
                delta = event.angleDelta().y()
                if delta != 0:
                    current_zoom = self.zoom_slider.value()
                    # Calculate new zoom (e.g., +/- 10% per tick)
                    step = 10 if delta > 0 else -10
                    new_zoom = max(self.zoom_slider.minimum(), min(self.zoom_slider.maximum(), current_zoom + step))
                    self.zoom_slider.setValue(new_zoom)
                return True
                
        # 2. Single Page wheel handling
        if hasattr(self, 'toggle_page_mode_btn') and self.toggle_page_mode_btn.isChecked():
            if event.type() == QEvent.Type.Wheel and obj in (self.view.viewport(), self.view_right.viewport()):
                delta = event.angleDelta().y()
                view = self.view if obj == self.view.viewport() else self.view_right
                sb = view.verticalScrollBar()
                
                now = time.time()
                if now - getattr(self, '_last_page_turn', 0) > 0.3:
                    if delta < 0 and sb.value() == sb.maximum():
                        self._nav_next()
                        self._last_page_turn = now
                        return True
                    elif delta > 0 and sb.value() == sb.minimum():
                        self._nav_prev()
                        self._last_page_turn = now
                        return True

        # 3. Forward wheel events from left view to right view in Dual Continuous mode
        if hasattr(self, 'toggle_dual_btn') and self.toggle_dual_btn.isChecked() and not self.toggle_page_mode_btn.isChecked():
            if obj == self.view.viewport() and event.type() == QEvent.Type.Wheel:
                new_event = QWheelEvent(
                    event.position(), event.globalPosition(), 
                    event.pixelDelta(), event.angleDelta(), 
                    event.buttons(), event.modifiers(), 
                    event.phase(), event.inverted()
                )
                QCoreApplication.postEvent(self.view_right.viewport(), new_event)
                return True

        # 4. Handle Keyboard Navigation for Dual View
        if hasattr(self, 'toggle_dual_btn') and self.toggle_dual_btn.isChecked():
            if event.type() == QEvent.Type.KeyPress and obj in (self.view, self.view_right, self.view.viewport(), self.view_right.viewport()):
                key = event.key()
                # In Single Page mode, intercept page flip keys to jump exactly 2 pages
                if hasattr(self, 'toggle_page_mode_btn') and self.toggle_page_mode_btn.isChecked():
                    if key in (Qt.Key.Key_PageDown, Qt.Key.Key_Space):
                        self._nav_next()
                        return True
                    elif key == Qt.Key.Key_PageUp:
                        self._nav_prev()
                        return True
                else:
                    # In Continuous mode, forward keys from left view to right view because left scrollbar is disabled
                    if obj in (self.view, self.view.viewport()) and key in (Qt.Key.Key_PageDown, Qt.Key.Key_PageUp, Qt.Key.Key_Space, Qt.Key.Key_Up, Qt.Key.Key_Down):
                        new_event = QKeyEvent(QEvent.Type.KeyPress, key, event.modifiers(), event.text())
                        QCoreApplication.postEvent(self.view_right, new_event)
                        return True

        return super().eventFilter(obj, event)

    def load(self, filepath: str) -> None:
        self._is_loaded = True
        if not QTPDF_AVAILABLE or not self.doc:
            return
        
        self.doc.load(filepath)
        
        total = self.doc.pageCount()
        self.page_spin.setMaximum(total if total > 0 else 1)
        self.total_lbl.setText(f"/ {total}")
        
        # By default, do not automatically show bookmarks when opening a new file
        self.bookmark_view.hide()
        self.toggle_bookmarks_btn.setChecked(False)
        if self.bookmark_model.rowCount() > 0:
            # expanding all might be too much for large pdfs, just expand level 1
            self.bookmark_view.expandToDepth(0)

    def cleanup(self) -> None:
        if self.doc:
            self.doc.close()
            
    # --- Navigation Slots ---
    def _get_page_step(self) -> int:
        return 2 if (self.toggle_dual_btn.isChecked() and self.toggle_page_mode_btn.isChecked()) else 1

    def _nav_prev(self):
        curr = self.nav.currentPage()
        step = self._get_page_step()
        if curr >= step:
            self.nav.jump(curr - step, QPointF(), self.nav.currentZoom())
        elif curr > 0:
            self.nav.jump(0, QPointF(), self.nav.currentZoom())

    def _nav_next(self):
        curr = self.nav.currentPage()
        step = self._get_page_step()
        if curr + step < self.doc.pageCount():
            self.nav.jump(curr + step, QPointF(), self.nav.currentZoom())
        elif curr < self.doc.pageCount() - 1:
            self.nav.jump(self.doc.pageCount() - 1, QPointF(), self.nav.currentZoom())
            
    def _jump_to_spin_page(self):
        # user enters 1-based page, API uses 0-based
        target = self.page_spin.value() - 1
        if 0 <= target < self.doc.pageCount():
            self.nav.jump(target, QPointF(), self.nav.currentZoom())
            
    def _on_page_changed(self, page: int):
        self.page_spin.blockSignals(True)
        self.page_spin.setValue(page + 1)
        self.page_spin.blockSignals(False)
        self._sync_pages()

    # --- Zoom Slots ---
    def _toggle_page_mode(self) -> None:
        if self.toggle_page_mode_btn.isChecked():
            self.view.setPageMode(QPdfView.PageMode.SinglePage)
            self.view_right.setPageMode(QPdfView.PageMode.SinglePage)
        else:
            self.view.setPageMode(QPdfView.PageMode.MultiPage)
            self.view_right.setPageMode(QPdfView.PageMode.MultiPage)
        self._sync_pages()
        
    def _sync_pages(self) -> None:
        if not hasattr(self, 'toggle_dual_btn') or not self.toggle_dual_btn.isChecked():
            return
        if not hasattr(self, 'toggle_page_mode_btn') or not self.toggle_page_mode_btn.isChecked():
            return
            
        curr = self.nav.currentPage()
        if curr + 1 < self.doc.pageCount():
            self.nav_right.jump(curr + 1, QPointF(), self.nav_right.currentZoom())

    def _toggle_dual_mode(self) -> None:
        if self.toggle_dual_btn.isChecked():
            self.view.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
            self.view_right.show()
            self._syncing_scroll = True
            
            if self.toggle_page_mode_btn.isChecked():
                self._sync_pages()
            else:
                sb_left = self.view.verticalScrollBar()
                sb_right = self.view_right.verticalScrollBar()
                total_h = sb_left.maximum() + self.view.viewport().height()
                page_count = self.doc.pageCount()
                if page_count > 0:
                    page_h = total_h / page_count
                    sb_right.setValue(int(sb_left.value() + page_h))
            self._syncing_scroll = False
        else:
            self.view.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)
            self.view_right.hide()

    def _sync_scroll(self) -> None:
        if self._syncing_scroll or not self.toggle_dual_btn.isChecked() or self.toggle_page_mode_btn.isChecked():
            return
            
        page_count = self.doc.pageCount()
        if page_count <= 0:
            return
            
        self._syncing_scroll = True
        sb_left = self.view.verticalScrollBar()
        sb_right = self.view_right.verticalScrollBar()
        
        total_h = sb_left.maximum() + self.view.viewport().height()
        page_h = total_h / page_count
        
        sender = self.sender()
        if sender == sb_left:
            sb_right.setValue(int(sb_left.value() + page_h))
        elif sender == sb_right:
            sb_left.setValue(int(sb_right.value() - page_h))
            
        self._syncing_scroll = False

    # --- Zoom Slots ---
    def _on_zoom_combo_activated(self, index: int = -1):
        text = self.zoom_combo.currentText().strip()
        if text == tr("Fit width"):
            self.view.setZoomMode(QPdfView.ZoomMode.FitToWidth)
            self.view_right.setZoomMode(QPdfView.ZoomMode.FitToWidth)
        elif text == tr("Fit height"):
            self.view.setZoomMode(QPdfView.ZoomMode.FitInView)
            self.view_right.setZoomMode(QPdfView.ZoomMode.FitInView)
        else:
            try:
                val_str = text.replace('%', '').strip()
                val = float(val_str)
                if val > 0:
                    self.view.setZoomMode(QPdfView.ZoomMode.Custom)
                    self.view.setZoomFactor(val / 100.0)
                    self.view_right.setZoomMode(QPdfView.ZoomMode.Custom)
                    self.view_right.setZoomFactor(val / 100.0)
            except ValueError:
                pass

    def _on_zoom_slider_changed(self, value: int) -> None:
        if self.view.zoomMode() != QPdfView.ZoomMode.Custom:
            self.view.setZoomMode(QPdfView.ZoomMode.Custom)
            self.view_right.setZoomMode(QPdfView.ZoomMode.Custom)
        self.view.setZoomFactor(value / 100.0)
        self.view_right.setZoomFactor(value / 100.0)

    def _on_zoom_changed(self, factor: float):
        if self.view.zoomMode() == QPdfView.ZoomMode.FitToWidth:
            text = tr("Fit width")
        elif self.view.zoomMode() == QPdfView.ZoomMode.FitInView:
            text = tr("Fit height")
        else:
            text = f"{int(factor * 100)}%"
            
        self.zoom_combo.blockSignals(True)
        self.zoom_combo.setCurrentText(text)
        self.zoom_combo.blockSignals(False)
        
        self.zoom_slider.blockSignals(True)
        self.zoom_slider.setValue(int(factor * 100))
        self.zoom_slider.blockSignals(False)
        
    # --- Bookmark Slot ---
    def _bookmark_activated(self, index):
        try:
            page = index.data(int(QPdfBookmarkModel.Role.Page))
            if page is not None and isinstance(page, int):
                self.nav.jump(page, QPointF(), self.nav.currentZoom())
        except Exception as e:
            print("Bookmark jump failed:", e)

    def _toggle_bookmarks(self) -> None:
        if self.toggle_bookmarks_btn.isChecked():
            self.bookmark_view.show()
        else:
            self.bookmark_view.hide()
            
    # --- Search Slots ---
    def _on_search_text_changed(self, text: str) -> None:
        if self.search_model:
            self.search_model.setSearchString(text)
            
    def _find_next(self) -> None:
        pass
        
    def _find_prev(self) -> None:
        pass

    def resizeEvent(self, event: QResizeEvent) -> None:
        super().resizeEvent(event)
        if not QTPDF_AVAILABLE or not getattr(self, 'view', None):
            return
        current_zoom_mode = self.view.zoomMode()
        if current_zoom_mode in (QPdfView.ZoomMode.FitToWidth, QPdfView.ZoomMode.FitInView):
            # Briefly set to custom and back to force a recalculation
            self.view.setZoomMode(QPdfView.ZoomMode.Custom)
            self.view.setZoomMode(current_zoom_mode)
            if hasattr(self, 'view_right'):
                self.view_right.setZoomMode(QPdfView.ZoomMode.Custom)
                self.view_right.setZoomMode(current_zoom_mode)

    def retranslate_ui(self) -> None:
        """Re-apply translations."""
        if hasattr(self, 'toggle_bookmarks_btn'):
            self.toggle_bookmarks_btn.setText(tr("Bookmarks"))
        if hasattr(self, 'toggle_dual_btn'):
            self.toggle_dual_btn.setText(tr("Dual View"))
        if hasattr(self, 'toggle_page_mode_btn'):
            self.toggle_page_mode_btn.setText(tr("Single Page") if self.toggle_page_mode_btn.isChecked() else tr("Single Page"))
        if hasattr(self, 'prev_btn'):
            self.prev_btn.setToolTip(tr("Previous Page"))
        if hasattr(self, 'next_btn'):
            self.next_btn.setToolTip(tr("Next Page"))
        if hasattr(self, 'zoom_combo'):
            self.zoom_combo.setToolTip(tr("Zoom (Control + Mouse Wheel)"))
        if hasattr(self, 'zoom_slider'):
            self.zoom_slider.setToolTip(tr("Zoom (Control + Mouse Wheel)"))
        if hasattr(self, 'search_input'):
            self.search_input.setPlaceholderText(tr("Search..."))
        if hasattr(self, 'find_prev_btn'):
            self.find_prev_btn.setText(tr("Find Prev"))
        if hasattr(self, 'find_next_btn'):
            self.find_next_btn.setText(tr("Find Next"))
