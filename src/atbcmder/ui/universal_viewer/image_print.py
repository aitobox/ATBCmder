"""Print a picture on one page, as large as the margins allow."""
from __future__ import annotations

from PySide6.QtCore import QMarginsF, QRectF, QSizeF, Qt
from PySide6.QtGui import QImage, QPageLayout, QPainter, QTransform
from PySide6.QtSvg import QSvgRenderer
from PySide6.QtWidgets import QDialog, QWidget
from PySide6.QtPrintSupport import QPrintDialog, QPrinter

_MARGIN_MM = 10.0


def fit_rect(size: QSizeF, page: QRectF) -> QRectF:
    """The largest rectangle with the shape of *size* in the middle of *page*."""
    fitted = size.scaled(page.size(), Qt.AspectRatioMode.KeepAspectRatio)
    return QRectF(
        page.x() + (page.width() - fitted.width()) / 2, page.y() + (page.height() - fitted.height()) / 2,
        fitted.width(), fitted.height())


def prepare_printer(size: QSizeF, title: str) -> QPrinter:
    """A printer with the page turned to suit a picture of *size*."""
    printer = QPrinter(QPrinter.PrinterMode.HighResolution)
    printer.setDocName(title)
    printer.setPageOrientation(
        QPageLayout.Orientation.Landscape if size.width() > size.height() else QPageLayout.Orientation.Portrait)
    printer.setPageMargins(QMarginsF(*[_MARGIN_MM] * 4), QPageLayout.Unit.Millimeter)
    return printer


def paint_page(printer: QPrinter, image: QImage, vector: QSvgRenderer | None, view: QTransform) -> bool:
    """Draw the picture as *view* (rotation and flips) shows it; an SVG stays sharp."""
    source = QSizeF(vector.defaultSize()) if vector is not None else QSizeF(image.size())
    turned = view.mapRect(QRectF(0, 0, source.width(), source.height())).size()
    target = fit_rect(turned, QRectF(0, 0, *_page_size(printer)))
    if target.isEmpty():
        return False
    painter = QPainter()
    if not painter.begin(printer):
        return False
    try:
        painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        painter.translate(target.center())
        scale = target.width() / turned.width()
        painter.scale(scale, scale)
        painter.setTransform(view, True)
        area = QRectF(-source.width() / 2, -source.height() / 2, source.width(), source.height())
        if vector is not None:
            vector.render(painter, area)
        else:
            painter.drawImage(area, image)
    finally:
        painter.end()
    return True


def _page_size(printer: QPrinter) -> tuple[float, float]:
    rect = printer.pageRect(QPrinter.Unit.DevicePixel)
    return rect.width(), rect.height()


def print_picture(
    parent: QWidget, title: str, image: QImage, vector: QSvgRenderer | None, view: QTransform,
) -> bool | None:
    """Ask for a printer and print. None if the person changed their mind, False if printing failed."""
    source = vector.defaultSize() if vector is not None else image.size()
    printer = prepare_printer(view.mapRect(QRectF(0, 0, source.width(), source.height())).size(), title)
    if QPrintDialog(printer, parent).exec() != QDialog.DialogCode.Accepted:
        return None
    return paint_page(printer, image, vector, view)
