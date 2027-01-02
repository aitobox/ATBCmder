"""Events of iCalendar files and contacts of vCard files."""
from __future__ import annotations

import base64
import datetime as dt
import time

import pytest
from PySide6.QtCore import QBuffer, QIODevice
from PySide6.QtGui import QColor, QImage

from atbcmder.core.file_type_registry import EditorKind, resolve_editor_kind
from atbcmder.ui.universal_viewer.calendar_reader import read_calendar, read_contacts
from atbcmder.ui.universal_viewer.content_lines import parse_components, parse_line, split_value
from atbcmder.ui.universal_viewer.panel_factory import panel_class_for_file
from atbcmder.ui.universal_viewer.people_panel import (
    CalendarPanel,
    ContactPanel,
    decode_photo,
    format_recurrence,
    format_span,
)
from tests.viewer._loading import wait_loaded

MEETING = """BEGIN:VEVENT
SUMMARY:Planning\\, part 2
DTSTART;TZID=America/New_York:20240610T090000
DTEND;TZID=America/New_York:20240610T103000
LOCATION:Room 5
ORGANIZER;CN="Doe: Jo":mailto:jo@example.org
ATTENDEE;CN=Al;PARTSTAT=ACCEPTED:mailto:al@example.org
ATTENDEE:mailto:bo@example.org
RRULE:FREQ=WEEKLY;INTERVAL=2;BYDAY=MO,WE;COUNT=6
DESCRIPTION:First line\\nsecond li
 ne
STATUS:CONFIRMED
BEGIN:VALARM
SUMMARY:not this
END:VALARM
END:VEVENT"""


def _calendar(*components: str) -> str:
    return "\r\n".join(["BEGIN:VCALENDAR", *"\n".join(components).split("\n"), "END:VCALENDAR", ""])


def _event(*lines: str) -> str:
    return "\n".join(("BEGIN:VEVENT", *lines, "END:VEVENT"))


@pytest.fixture
def berlin(monkeypatch):
    monkeypatch.setenv("TZ", "Europe/Berlin")
    time.tzset()
    yield
    monkeypatch.undo()
    time.tzset()


def test_content_line_syntax():
    line = parse_line('ATTENDEE;CN="Doe: Jo; x";TYPE=a,B;PREF:mailto:x@y')
    assert line is not None
    assert (line.name, line.value, line.params, line.types) == (
        "ATTENDEE", "mailto:x@y", {"CN": "Doe: Jo; x"}, ("a", "b", "pref"))
    assert split_value(r"a\;b;;c;", ";") == [r"a\;b", "", "c", ""]
    assert parse_line("no colon") is None and parse_line(":x") is None


def test_event_details(berlin):
    entry, = read_calendar(_calendar(MEETING))
    assert entry.title == "Planning, part 2"
    assert entry.start.when.isoformat() == "2024-06-10T15:00:00+02:00"
    assert entry.end.when.hour == 16 and entry.start.zone == "America/New_York"
    assert entry.organizer == "Doe: Jo <jo@example.org>"
    assert entry.attendees == ["Al <al@example.org>", "bo@example.org"]
    assert entry.description == "First line\nsecond line"
    text = format_recurrence(entry.recurrence)
    assert "Weekly" in text and "2" in text and "Mon" in text and "6" in text


@pytest.mark.parametrize("zone", [
    "W. Europe Standard Time", "/example.org/Olson_1/Europe/Berlin", "Europe/Berlin",
])
def test_time_zone_names(berlin, zone):
    entry, = read_calendar(_calendar(_event(f"DTSTART;TZID={zone}:20240110T090000")))
    assert entry.start.when.isoformat() == "2024-01-10T09:00:00+01:00" and entry.start.zone == ""


def test_time_zone_that_the_file_defines(berlin):
    zone = "BEGIN:VTIMEZONE\nTZID:Mine\nBEGIN:STANDARD\nTZOFFSETTO:+0530\nEND:STANDARD\nEND:VTIMEZONE"
    known, unknown = read_calendar(_calendar(
        zone, _event("DTSTART;TZID=Mine:20240110T090000"), _event("DTSTART;TZID=Nowhere:20240110T090000")))
    assert known.start.when.isoformat() == "2024-01-10T04:30:00+01:00"
    assert unknown.start.when.hour == 9 and unknown.start.zone == "Nowhere"  # shown as it stands, with its zone


def test_days_durations_and_order(berlin):
    entries = read_calendar(_calendar(
        _event("SUMMARY:c", "DTSTART:20240301T100000Z", "DURATION:PT1H30M"),
        _event("SUMMARY:b", "DTSTART;VALUE=DATE:20240210", "DTEND;VALUE=DATE:20240213"),
        _event("SUMMARY:a", "DTSTART;VALUE=DATE:20240105", "DTEND;VALUE=DATE:20240106"),
        _event("SUMMARY:z"), "BEGIN:VTODO\nSUMMARY:todo\nDUE:20240401T080000Z\nEND:VTODO"))
    assert [entry.title for entry in entries][:3] == ["a", "b", "c"]
    one_day, days, timed = entries[:3]
    assert one_day.end is None  # the file names the day after the last one
    assert days.end.when.day == 12 and days.end.all_day
    assert timed.end.when.isoformat() == "2024-03-01T12:30:00+01:00"
    assert format_span(timed).count("2024") + format_span(timed).count("24") <= 2


def test_rules_that_need_more_words_are_shown_as_they_are():
    entry, = read_calendar(_calendar(_event("DTSTART:20240101", "RRULE:FREQ=MONTHLY;BYDAY=2MO;WKST=MO")))
    assert entry.recurrence.weekdays == () and "BYDAY=2MO" in format_recurrence(entry.recurrence)


@pytest.mark.parametrize("line", [
    "DTSTART:garbage", "DTSTART:99999999T999999", "DTSTART;TZID=../../etc/passwd:20240101T000000",
    "DTSTART:00010101T000000Z", "DURATION:P999999999999W", "RRULE:;;=;BYDAY=,", "RRULE:FREQ=DAILY;UNTIL=x",
])
def test_damaged_values_do_not_stop_the_rest(line):
    entries = read_calendar(_calendar(_event("SUMMARY:bad", line), _event("SUMMARY:good", "DTSTART:20240101")))
    assert {entry.title for entry in entries} == {"bad", "good"}
    for entry in entries:
        format_span(entry), format_recurrence(entry.recurrence)


def test_a_missing_end_does_not_swallow_the_rest():
    root, = parse_components("BEGIN:VCALENDAR\nBEGIN:VEVENT\nSUMMARY:x\nEND:VCALENDAR\n")
    assert root.children[0].text("SUMMARY") == "x"
    parse_components("BEGIN:A\n" * 5000)


def _photo(width: int = 40, height: int = 20) -> bytes:
    image = QImage(width, height, QImage.Format.Format_RGB32)
    image.fill(QColor("red"))
    buffer = QBuffer()
    buffer.open(QIODevice.OpenModeFlag.WriteOnly)
    image.save(buffer, "PNG")  # type: ignore[call-overload]
    return bytes(buffer.data().data())


def _card(photo: bytes) -> str:
    encoded = base64.b64encode(photo).decode()
    folded = "\r\n ".join(encoded[at:at + 60] for at in range(0, len(encoded), 60))
    return "\r\n".join((
        "BEGIN:VCARD", "VERSION:3.0", "N:Doe;Jo;;Dr.;", "FN:Dr. Jo Doe", "ORG:Example\\, Inc.;Research",
        "TITLE:Director", "item1.TEL;TYPE=CELL,VOICE:+1 555 0100", "TEL;type=WORK;type=pref:+1 555 0199",
        "EMAIL;TYPE=INTERNET:jo@example.org", "ADR;TYPE=HOME:;;1 Main St;Springfield;IL;62701;USA",
        "BDAY:1980-02-03", "URL:https://example.org", "NOTE:Likes\\ntea", f"PHOTO;ENCODING=b;TYPE=PNG:{folded}",
        "END:VCARD", ""))


def test_contact_details():
    contact, old = read_contacts(
        _card(_photo()) + "BEGIN:VCARD\nVERSION:2.1\nN;CHARSET=ISO-8859-1;ENCODING=QUOTED-PRINTABLE:M=FCller;J=\n=F6rg\n"
        "TEL;HOME;VOICE:030 1\nEND:VCARD\n")
    assert contact.name == "Dr. Jo Doe" and contact.organization == "Example, Inc., Research"
    assert contact.phones == [("cell", "+1 555 0100"), ("work", "+1 555 0199")]
    assert contact.emails == [("", "jo@example.org")]
    assert contact.addresses == [("home", "1 Main St\n62701 Springfield\nIL\nUSA")]
    assert contact.note == "Likes\ntea" and contact.photo == _photo()
    assert old.name == "Jörg Müller" and old.phones == [("home", "030 1")]


def test_photos_are_decoded_safely(qapp):
    assert decode_photo(_photo()).width() == 40
    assert decode_photo(_photo(2000, 1000)).width() == 256
    assert decode_photo(b"<svg xmlns='http://www.w3.org/2000/svg' width='9' height='9'/>").isNull()
    assert decode_photo(b"\x89PNG\r\n\x1a\nbroken").isNull() and decode_photo(None).isNull()
    linked, = read_contacts("BEGIN:VCARD\nFN:x\nPHOTO;VALUE=uri:https://example.org/me.png\nEND:VCARD")
    assert linked.photo is None


def test_calendar_panel(qapp, tmp_path):
    path = tmp_path / "team.ics"
    path.write_text(_calendar(MEETING, _event("SUMMARY:Lunch", "DTSTART:20240101T110000Z")))
    assert panel_class_for_file(str(path)) is CalendarPanel
    assert resolve_editor_kind(str(path)) is EditorKind.TEXT
    panel = CalendarPanel()
    panel.show()
    panel.load(str(path))
    wait_loaded(panel)
    assert panel.table.isVisible() and panel.cards.cards[0].title == "Lunch"
    panel.filter_edit.setText("room 5")
    panel.table._apply_filter()
    assert panel.table.model.rowCount() == 1
    panel.table.select_source_row(1)
    assert panel.cards.cards[0].title == "Planning, part 2"
    assert "America/New_York" in panel.cards.as_text() or dt.datetime.now().astimezone().tzname() in ("EST", "EDT")
    panel.retranslate_ui()
    panel.cleanup()


def test_contact_panel_shows_one_card_without_a_list(qapp, tmp_path):
    path = tmp_path / "jo.vcf"
    path.write_text(_card(_photo()))
    assert panel_class_for_file(str(path)) is ContactPanel
    panel = ContactPanel()
    panel.show()
    panel.load(str(path))
    wait_loaded(panel)
    assert not panel.table.isVisible() and panel.photo.isVisible()
    assert "+1 555 0100" in panel.cards.as_text()
    path.write_text("BEGIN:VCARD\nFN:No Photo\nEND:VCARD")
    panel.load(str(path))
    wait_loaded(panel)
    assert not panel.photo.isVisible()
    path.write_text("something else")
    panel.load(str(path))
    wait_loaded(panel)
    assert panel.banner.isVisible()
    panel.cleanup()
