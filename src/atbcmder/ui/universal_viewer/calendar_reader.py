"""Events and tasks of iCalendar files, with their times in the user's time zone. Qt-free."""
from __future__ import annotations

import datetime as dt
import re
from dataclasses import dataclass, field
from typing import Callable, Optional
from zoneinfo import ZoneInfo

from .content_lines import Component, ContentLine, parse_components

_SHOWN = ("VEVENT", "VTODO", "VJOURNAL")
_DURATION_RE = re.compile(r"([+-]?)P(?:(\d+)W)?(?:(\d+)D)?(?:T(?:(\d+)H)?(?:(\d+)M)?(?:(\d+)S)?)?")
_OFFSET_RE = re.compile(r"([+-])(\d{2})(\d{2})")


@dataclass(frozen=True)
class Moment:
    """A day, or a time of day; *zone* names a time zone other than the user's."""

    when: dt.datetime
    all_day: bool = False
    zone: str = ""


@dataclass(frozen=True)
class Recurrence:
    frequency: str
    interval: int = 1
    count: int = 0
    until: Optional[Moment] = None
    #: Days of the week, 1 for Monday.
    weekdays: tuple[int, ...] = ()
    #: Rules without a field of their own, as they stand in the file: ``BYDAY=2MO``.
    other: tuple[str, ...] = ()


@dataclass
class CalendarEntry:
    kind: str
    title: str
    start: Optional[Moment] = None
    end: Optional[Moment] = None
    location: str = ""
    organizer: str = ""
    attendees: list[str] = field(default_factory=list)
    recurrence: Optional[Recurrence] = None
    description: str = ""
    status: str = ""
    url: str = ""


class _Zones:
    """Time zones by the names a calendar uses for them."""

    def __init__(self, calendar: Component) -> None:
        self._offsets: dict[str, Optional[dt.timezone]] = {}
        for zone in calendar.children:
            if zone.name == "VTIMEZONE":
                offsets = {part.text("TZOFFSETTO") for part in zone.children} - {""}
                match = _OFFSET_RE.match(next(iter(offsets))) if len(offsets) == 1 else None
                seconds = (int(match[2]) * 3600 + int(match[3]) * 60) * (-1 if match[1] == "-" else 1) if match else 0
                self._offsets[zone.text("TZID")] = (
                    dt.timezone(dt.timedelta(seconds=seconds)) if match and abs(seconds) < 86400 else None)
        self._found: dict[str, Optional[dt.tzinfo]] = {}

    def get(self, name: str) -> Optional[dt.tzinfo]:
        if name not in self._found:
            self._found[name] = self._named(name) or self._offsets.get(name)
        return self._found[name]

    @staticmethod
    def _named(name: str) -> Optional[dt.tzinfo]:
        # Some programs put a path of their own before the usual name.
        parts = name.strip("/").split("/")
        for candidate in (name, "/".join(parts[-2:]), "/".join(parts[-3:]), _iana_name(name)):
            try:
                if candidate:
                    return ZoneInfo(candidate)
            except (ValueError, OSError, LookupError):  # not a zone this system knows; try the next name
                continue
        return None


def _iana_name(windows_name: str) -> str:
    """``Europe/Berlin`` for ``W. Europe Standard Time``, as Outlook writes it."""
    from PySide6.QtCore import QTimeZone
    return QTimeZone.windowsIdToDefaultIanaId(windows_name.encode("utf-8", "replace")).data().decode("ascii", "replace")


def parse_moment(line: Optional[ContentLine], zones: _Zones) -> Optional[Moment]:
    if line is None:
        return None
    value = line.value.strip()
    try:
        if "T" not in value.upper():
            return Moment(dt.datetime.strptime(value[:8], "%Y%m%d").astimezone(), all_day=True)
        moment = dt.datetime.strptime(value[:15].upper(), "%Y%m%dT%H%M%S")
        if value[15:16].upper() == "Z":
            return Moment(moment.replace(tzinfo=dt.timezone.utc).astimezone())
        name = line.params.get("TZID", "")
        zone = zones.get(name) if name else None
        if zone is None:
            return Moment(moment.astimezone(), zone=name)  # a time without a zone is meant locally
        there = moment.replace(tzinfo=zone)
        here = there.astimezone()
        return Moment(here, zone="" if here.utcoffset() == there.utcoffset() else name)
    except (ValueError, OverflowError, OSError):  # a damaged date; the rest of the entry is still shown
        return None


def _parse_duration(value: str) -> Optional[dt.timedelta]:
    match = _DURATION_RE.fullmatch(value.strip().upper())
    if match is None:
        return None
    weeks, days, hours, minutes, seconds = (int(part or 0) for part in match.groups()[1:])
    try:
        length = dt.timedelta(weeks=weeks, days=days, hours=hours, minutes=minutes, seconds=seconds)
    except OverflowError:
        return None
    return -length if match[1] == "-" else length


def _parse_end(component: Component, start: Optional[Moment], zones: _Zones) -> Optional[Moment]:
    end = parse_moment(component.find("DTEND") or component.find("DUE"), zones)
    length = _parse_duration(component.text("DURATION"))
    try:
        if end is None and start is not None and length:
            end = Moment(start.when + length, start.all_day, start.zone)
        if end is not None and end.all_day and component.name == "VEVENT":
            end = Moment(end.when - dt.timedelta(days=1), True)  # the file names the day after the last one
    except OverflowError:
        return None
    return None if end is None or start is not None and end.when <= start.when else end


def _parse_recurrence(line: Optional[ContentLine], zones: _Zones) -> Optional[Recurrence]:
    if line is None:
        return None
    fields = dict(part.partition("=")[::2] for part in line.value.upper().split(";"))

    def number(name: str, default: int) -> int:
        text = fields.get(name, "")
        return int(text[:6]) if text.isdecimal() else default

    days = {"MO": 1, "TU": 2, "WE": 3, "TH": 4, "FR": 5, "SA": 6, "SU": 7}
    until = ContentLine("UNTIL", fields["UNTIL"], line.params) if fields.get("UNTIL") else None
    by_day = fields.get("BYDAY", "")
    simple = all(day in days for day in by_day.split(","))  # not "the second Monday"
    known = {"FREQ", "INTERVAL", "COUNT", "UNTIL", "WKST"} | ({"BYDAY"} if simple else set())
    return Recurrence(
        fields.get("FREQ", ""), number("INTERVAL", 1), number("COUNT", 0), parse_moment(until, zones),
        tuple(days[day] for day in by_day.split(",")) if simple else (),
        tuple(f"{name}={value}" for name, value in fields.items() if name not in known and value))


def _person(line: ContentLine) -> str:
    """``Jo Doe <jo@example.org>``"""
    address = line.value.strip()
    address = address[7:] if address[:7].lower() == "mailto:" else address
    name = line.params.get("CN", "")
    return f"{name} <{address}>" if name and name != address else address


def read_calendar(text: str, *, check: Callable[[], None] = lambda: None) -> list[CalendarEntry]:
    """Events and tasks in order of their start."""
    entries: list[CalendarEntry] = []
    for calendar in parse_components(text, check=check):
        zones = _Zones(calendar)
        components = calendar.children if calendar.name == "VCALENDAR" else [calendar]
        for number, component in enumerate(components):
            if component.name not in _SHOWN:
                continue
            if number % 64 == 0:
                check()
            start = parse_moment(component.find("DTSTART"), zones)
            organizer = component.find("ORGANIZER")
            entries.append(CalendarEntry(
                kind=component.name, title=component.text("SUMMARY"), start=start,
                end=_parse_end(component, start, zones), location=component.text("LOCATION"),
                organizer=_person(organizer) if organizer is not None else "",
                attendees=[_person(line) for line in component.all("ATTENDEE")],
                recurrence=_parse_recurrence(component.find("RRULE"), zones),
                description=component.text("DESCRIPTION"), status=component.text("STATUS"),
                url=component.text("URL")))
    return sorted(entries, key=lambda entry: entry.start.when.timestamp() if entry.start else float("inf"))


@dataclass
class Contact:
    name: str
    organization: str = ""
    job: str = ""
    #: (kind, number or address); the kind is ``home``, ``work``, ``cell``, … or empty.
    phones: list[tuple[str, str]] = field(default_factory=list)
    emails: list[tuple[str, str]] = field(default_factory=list)
    addresses: list[tuple[str, str]] = field(default_factory=list)
    birthday: str = ""
    urls: list[str] = field(default_factory=list)
    note: str = ""
    photo: Optional[bytes] = None


_NOT_A_KIND = frozenset({"pref", "voice", "internet", "x-internet", "quoted-printable", "base64"})


def _kind(line: ContentLine) -> str:
    return ", ".join(kind for kind in line.types if kind not in _NOT_A_KIND)


def _address(line: ContentLine) -> str:
    box, extra, street, city, region, code, country = (line.parts() + [""] * 7)[:7]
    lines = (street, extra, box, " ".join(filter(None, (code, city))), region, country)
    return "\n".join(part.strip() for part in lines if part.strip())


def read_contacts(text: str, *, check: Callable[[], None] = lambda: None) -> list[Contact]:
    """The contacts of a vCard file, in file order."""
    contacts: list[Contact] = []
    for card in parse_components(text, check=check):
        if card.name != "VCARD":
            continue
        structured = card.find("N")
        family, given, middle, prefix, suffix = (
            (structured.parts() if structured is not None else []) + [""] * 5)[:5]
        organization = card.find("ORG")
        photo = card.find("PHOTO")
        full = " ".join(part for part in (prefix, given, middle, family, suffix) if part)
        birthday = card.text("BDAY")
        contacts.append(Contact(
            name=card.text("FN") or full or card.text("NICKNAME"),
            organization=", ".join(filter(None, organization.parts())) if organization is not None else "",
            job=card.text("TITLE") or card.text("ROLE"),
            phones=[(_kind(line), line.text.removeprefix("tel:")) for line in card.all("TEL")],
            emails=[(_kind(line), line.text) for line in card.all("EMAIL")],
            addresses=[(_kind(line), _address(line)) for line in card.all("ADR")],
            birthday=birthday.partition("T")[0], urls=[line.text for line in card.all("URL")],
            note=card.text("NOTE"), photo=photo.data() if photo is not None else None))
        if not contacts[-1].name:
            contacts[-1].name = contacts[-1].organization or next((mail for _kind_, mail in contacts[-1].emails), "")
    return contacts
