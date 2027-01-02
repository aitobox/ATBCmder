"""CalendarPanel and ContactPanel — events of iCalendar files and contacts of vCard files as cards."""
from __future__ import annotations

from typing import Any, Optional

from PySide6.QtCore import QBuffer, QByteArray, QIODevice, QLocale, QSize, Qt
from PySide6.QtGui import QImageReader, QPixmap
from PySide6.QtWidgets import QLabel, QSplitter, QVBoxLayout, QWidget

from atbcmder.core.file_type_registry import MAX_RENDER_SIZE, PanelId
from atbcmder.core.i18n import tr

from .base_panel import ViewerCapabilities
from .calendar_reader import CalendarEntry, Contact, Moment, Recurrence, read_calendar, read_contacts
from .fact_card import Badge, CardArea, Fact
from .panel_job import JobContext
from .record_table import Column, RecordTable
from .structured_panel import StructuredPanel, ViewerFileError, read_text_file
from .viewer_palette import ViewerPalette

PHOTO_SIDE = 128
MAX_PHOTO_BYTES = 8 * 1024 * 1024
MAX_PHOTO_PIXELS = 50_000_000
_PHOTO_FORMATS = frozenset({b"jpeg", b"jpg", b"png", b"gif", b"bmp", b"webp"})
#: A meeting may have thousands of guests; more than this many are only counted.
MAX_SHOWN_ATTENDEES = 200


def format_moment(moment: Optional[Moment]) -> str:
    """The day, or the day and the local time, in the user's format."""
    if moment is None:
        return ""
    locale, when = QLocale(), moment.when
    day = locale.toString(when.date(), QLocale.FormatType.ShortFormat)
    if moment.all_day:
        return day
    return f"{day} {locale.toString(when.time().replace(tzinfo=None), QLocale.FormatType.ShortFormat)}"


def format_span(entry: CalendarEntry) -> str:
    """Start and end; the day is not repeated for an end on the same day."""
    start, end = entry.start, entry.end
    if start is None or end is None:
        return format_moment(start or end)
    if not end.all_day and not start.all_day and start.when.date() == end.when.date():
        time = QLocale().toString(end.when.time().replace(tzinfo=None), QLocale.FormatType.ShortFormat)
        return f"{format_moment(start)} – {time}"
    return f"{format_moment(start)} – {format_moment(end)}"


def format_recurrence(rule: Optional[Recurrence]) -> str:
    if rule is None:
        return ""
    names = {"DAILY": tr("Daily"), "WEEKLY": tr("Weekly"), "MONTHLY": tr("Monthly"), "YEARLY": tr("Yearly")}
    parts = [names.get(rule.frequency, rule.frequency)]
    if rule.interval > 1:
        parts.append(f"{tr('Interval')}: {rule.interval}")
    if rule.weekdays:
        parts.append(", ".join(QLocale().dayName(day, QLocale.FormatType.ShortFormat) for day in rule.weekdays))
    if rule.count:
        parts.append(f"{tr('Count')}: {rule.count}")
    if rule.until is not None:
        parts.append(f"{tr('Until')}: {format_moment(rule.until)}")
    parts += rule.other
    return " · ".join(parts)


def decode_photo(data: Optional[bytes]) -> QPixmap:
    """A small picture of *data*; a null pixmap when it is not a plain photo."""
    if not data or len(data) > MAX_PHOTO_BYTES:
        return QPixmap()
    buffer = QBuffer()
    buffer.setData(QByteArray(data))
    buffer.open(QIODevice.OpenModeFlag.ReadOnly)
    reader = QImageReader(buffer)
    reader.setDecideFormatFromContent(True)
    if not reader.canRead() or bytes(reader.format().data()) not in _PHOTO_FORMATS:
        return QPixmap()
    size = reader.size()
    if not size.isValid() or size.width() * size.height() > MAX_PHOTO_PIXELS:
        return QPixmap()
    reader.setAutoTransform(True)
    bounds = QSize(PHOTO_SIDE * 2, PHOTO_SIDE * 2)
    if size.width() > bounds.width() or size.height() > bounds.height():
        reader.setScaledSize(size.scaled(bounds, Qt.AspectRatioMode.KeepAspectRatio))
    return QPixmap.fromImage(reader.read())


class _ListAndCard(StructuredPanel):
    """A list of the file's items, hidden when there is only one, and a card for the selected one."""

    CAPABILITIES = ViewerCapabilities.SEARCH | ViewerCapabilities.EDIT_HANDOFF
    COLUMNS: tuple[Column, ...] = ()

    def build_ui(self, content: QWidget) -> None:
        layout = QVBoxLayout(content)
        layout.setContentsMargins(0, 0, 0, 0)
        self.splitter = QSplitter(Qt.Orientation.Vertical, content)
        self.table = RecordTable(self.COLUMNS, self.splitter)
        self.filter_edit = self.table.filter_edit
        self.table.current_changed.connect(self._show_position)
        self.cards = CardArea(1, self.splitter)
        self.splitter.setStretchFactor(0, 2)
        self.splitter.setStretchFactor(1, 3)
        self.splitter.setSizes([200, 300])
        layout.addWidget(self.splitter)

    def parse(self, text: str, ctx: JobContext) -> list[Any]:
        raise NotImplementedError

    def row(self, item: Any) -> tuple[Any, ...]:
        raise NotImplementedError

    def show_item(self, item: Any) -> None:
        raise NotImplementedError

    def read_file(self, ctx: JobContext, filepath: str) -> list[Any]:
        items = self.parse(read_text_file(ctx, filepath, self.MAX_RENDER_SIZE), ctx)
        if not items:
            raise ViewerFileError(tr("No entries found."))
        return items

    def show_result(self, result: list[Any]) -> None:
        self.table.set_rows([self.row(item) for item in result])
        self.table.setVisible(len(result) > 1)
        self.table.view.selectRow(0)
        self._show_position(self.table.model.source_row(0) if self.table.model.rowCount() else 0)

    def _show_position(self, position: int) -> None:
        items = self._result
        if items and 0 <= position < len(items):
            self.cards.verticalScrollBar().setValue(0)
            self.show_item(items[position])

    def clear_content(self) -> None:
        self.table.set_rows([])
        self.cards.clear_cards()

    def show_search_bar(self) -> None:
        if self.table.isVisibleTo(self):
            self.filter_edit.setFocus()
            self.filter_edit.selectAll()

    def apply_palette(self, pal: ViewerPalette) -> None:
        self.table.apply_theme()
        self.cards.apply_palette(pal)

    def focus_content(self) -> None:
        (self.table.view if self.table.isVisibleTo(self) else self.cards).setFocus()

    def retranslate_ui(self) -> None:
        self.table.retranslate_ui()
        super().retranslate_ui()


class CalendarPanel(_ListAndCard):
    """Events and tasks with their times in the user's time zone."""

    SUPPORTED_EXTENSIONS = frozenset({".ics", ".ical"})
    MAX_RENDER_SIZE: int = MAX_RENDER_SIZE[PanelId.CALENDAR]
    COLUMNS = (
        Column(lambda: tr("Start"), text=lambda value: format_moment(value.moment)),
        Column(lambda: tr("Title"), stretch=True),
        Column(lambda: tr("Location")),
        Column(lambda: tr("Repeats")),
    )

    def parse(self, text: str, ctx: JobContext) -> list[CalendarEntry]:
        return read_calendar(text, check=ctx.check)

    def row(self, item: CalendarEntry) -> tuple[Any, ...]:
        return (_Start(item.start), item.title, item.location.replace("\n", ", "), format_recurrence(item.recurrence))

    def show_item(self, item: CalendarEntry) -> None:
        zones = dict.fromkeys(moment.zone for moment in (item.start, item.end) if moment is not None and moment.zone)
        people = item.attendees[:MAX_SHOWN_ATTENDEES]
        if len(item.attendees) > len(people):
            people.append(f"… ({len(item.attendees):,})")
        badges = []
        if item.status:
            tone = {"CONFIRMED": "ok", "COMPLETED": "ok", "CANCELLED": "error"}.get(item.status.upper(), "info")
            badges.append(Badge(item.status.capitalize(), tone))
        self.cards.set_card(0, item.title or tr("Untitled"), [
            Fact(tr("Date"), format_span(item)),
            Fact(tr("Time Zone"), ", ".join(zones)),
            Fact(tr("Repeats"), format_recurrence(item.recurrence)),
            Fact(tr("Location"), item.location, copyable=True),
            Fact(tr("Organizer"), item.organizer, copyable=True),
            Fact(tr("Attendees"), "\n".join(people)),
            Fact("URL", item.url, copyable=True),
            Fact(tr("Description"), item.description),
        ], badges)


class _Start:
    """Start of an event in the list: sorts by time and shows the local day and time."""

    def __init__(self, moment: Optional[Moment]) -> None:
        self.moment = moment

    def __str__(self) -> str:
        return self.moment.when.isoformat() if self.moment is not None else "~"


class ContactPanel(_ListAndCard):
    """Contacts with their photo, numbers and addresses."""

    SUPPORTED_EXTENSIONS = frozenset({".vcf", ".vcard"})
    MAX_RENDER_SIZE: int = MAX_RENDER_SIZE[PanelId.CONTACT]
    COLUMNS = (
        Column(lambda: tr("Name"), stretch=True),
        Column(lambda: tr("Organization")),
        Column(lambda: tr("Phone")),
        Column(lambda: tr("E-mail")),
    )

    def build_ui(self, content: QWidget) -> None:
        super().build_ui(content)
        self.photo = QLabel(self.cards.widget())
        self.photo.hide()
        self.cards.column.insertWidget(0, self.photo)

    def parse(self, text: str, ctx: JobContext) -> list[Contact]:
        return read_contacts(text, check=ctx.check)

    def row(self, item: Contact) -> tuple[Any, ...]:
        return (item.name, item.organization, ", ".join(number for _kind, number in item.phones),
                ", ".join(address for _kind, address in item.emails))

    def show_item(self, item: Contact) -> None:
        picture = decode_photo(item.photo)
        if not picture.isNull():
            ratio = self.devicePixelRatioF()
            side = round(PHOTO_SIDE * ratio)
            picture = picture.scaled(side, side, Qt.AspectRatioMode.KeepAspectRatio,
                                     Qt.TransformationMode.SmoothTransformation)
            picture.setDevicePixelRatio(ratio)
        self.photo.setPixmap(picture)
        self.photo.setVisible(not picture.isNull())

        def facts(label: str, values: list[tuple[str, str]]) -> list[Fact]:
            return [Fact(f"{label} ({kind})" if kind else label, value, copyable=True) for kind, value in values]

        self.cards.set_card(0, item.name or tr("Untitled"), [
            Fact(tr("Organization"), item.organization),
            Fact(tr("Title"), item.job),
            *facts(tr("Phone"), item.phones),
            *facts(tr("E-mail"), item.emails),
            *facts(tr("Address"), item.addresses),
            Fact(tr("Birthday"), item.birthday),
            *(Fact("URL", url, copyable=True) for url in item.urls),
            Fact(tr("Note"), item.note),
        ])

    def clear_content(self) -> None:
        super().clear_content()
        self.photo.clear()
        self.photo.hide()
