"""Read HTTP Archive (``.har``) files into request records."""
from __future__ import annotations

import base64
import binascii
import datetime as dt
from dataclasses import dataclass
from typing import Any, Optional
from urllib.parse import urlsplit

from atbcmder.core.i18n import tr
from atbcmder.utils import fast_json

from .panel_job import JobContext
from .structured_panel import ViewerFileError

#: Order in which the phases of a request follow each other (HAR 1.2).
TIMING_PHASES = ("blocked", "dns", "connect", "ssl", "send", "wait", "receive")
#: Bodies longer than this are cut before they are formatted and shown.
MAX_BODY_CHARS = 1_000_000


@dataclass(slots=True)
class HarEntry:
    """One request with the values the table needs; *raw* holds the rest."""

    method: str
    url: str
    host: str
    path: str
    status: int
    mime: str
    size: int
    #: Milliseconds since the first request started, and until this one finished.
    start: float
    duration: float
    raw: dict[str, Any]


def read_har(data: bytes, ctx: Optional[JobContext] = None) -> list[HarEntry]:
    """Parse *data*; raises :class:`ViewerFileError` when it is no HAR document."""
    root = fast_json.loads(data)
    log = root.get("log") if isinstance(root, dict) else None
    raw_entries = log.get("entries") if isinstance(log, dict) else None
    if not isinstance(raw_entries, list):
        raise ViewerFileError(tr("This JSON file is not an HTTP archive."))
    entries: list[HarEntry] = []
    starts: list[Optional[float]] = []
    for number, raw in enumerate(raw_entries):
        if ctx is not None and number % 500 == 0:
            ctx.check()
        if isinstance(raw, dict):
            entries.append(_entry(raw))
            starts.append(_timestamp(raw.get("startedDateTime")))
    known = [value for value in starts if value is not None]
    origin = min(known, default=0.0)
    for entry, started in zip(entries, starts, strict=True):
        entry.start = (started - origin) * 1000 if started is not None else 0.0
    return entries


def _entry(raw: dict[str, Any]) -> HarEntry:
    request, response = _dict(raw.get("request")), _dict(raw.get("response"))
    content = _dict(response.get("content"))
    url = str(request.get("url") or "")
    try:
        parts = urlsplit(url)
        host = parts.netloc.rpartition("@")[2]
        path = (parts.path or "/") + (f"?{parts.query}" if parts.query else "")
    except ValueError:  # malformed IPv6 host
        host, path = "", url
    if url.startswith("data:"):
        host, path = "", url[:100]
    transferred = _number(response.get("_transferSize"))
    if transferred <= 0:
        transferred = max(0.0, _number(response.get("bodySize"))) + max(0.0, _number(response.get("headersSize")))
    return HarEntry(
        method=str(request.get("method") or "").upper(),
        url=url,
        host=host,
        path=path,
        status=int(_number(response.get("status"))),
        mime=str(content.get("mimeType") or "").split(";", 1)[0].strip(),
        size=int(transferred or max(0.0, _number(content.get("size")))),
        start=0.0,
        duration=max(0.0, _number(raw.get("time"))),
        raw=raw,
    )


def _dict(value: Any) -> dict[str, Any]:
    return value if isinstance(value, dict) else {}


def _number(value: Any) -> float:
    """A finite number, or 0 for anything else."""
    if isinstance(value, (int, float)) and not isinstance(value, bool) and abs(value) < 1e15:
        return float(value)
    return 0.0


def _timestamp(value: Any) -> Optional[float]:
    try:
        return dt.datetime.fromisoformat(str(value).replace("Z", "+00:00")).timestamp()
    except (ValueError, OverflowError, OSError):  # entries without a usable time are allowed
        return None


def name_value_pairs(raw: dict[str, Any], side: str, key: str) -> list[tuple[str, str]]:
    """Headers, query parameters or cookies of the request or response."""
    items = _dict(raw.get(side)).get(key)
    if not isinstance(items, list):
        return []
    return [(str(item.get("name", "")), str(item.get("value", ""))) for item in items if isinstance(item, dict)]


def timings(raw: dict[str, Any]) -> list[tuple[str, float]]:
    """Measured phases in milliseconds; ``-1`` means a phase did not apply."""
    values = _dict(raw.get("timings"))
    return [(phase, _number(values.get(phase))) for phase in TIMING_PHASES if _number(values.get(phase)) >= 0
            and phase in values]


def body(raw: dict[str, Any], side: str) -> tuple[str, str]:
    """Readable text of a body and its MIME type; binary bodies give an empty text."""
    if side == "request":
        post = _dict(raw.get("request")).get("postData")
        content = _dict(post)
        text = str(content.get("text") or "")
        if not text:
            params = content.get("params")
            if isinstance(params, list):
                text = "\n".join(f"{p.get('name', '')}={p.get('value', '')}" for p in params if isinstance(p, dict))
    else:
        content = _dict(_dict(raw.get("response")).get("content"))
        text = str(content.get("text") or "")
        if content.get("encoding") == "base64" and text:
            text = _decode_base64(text)
    mime = str(content.get("mimeType") or "")
    return _format_body(text, mime), mime


def _decode_base64(text: str) -> str:
    try:
        data = base64.b64decode(text[: MAX_BODY_CHARS * 4 // 3 // 4 * 4], validate=False)
        return data.decode("utf-8", "strict" if len(text) < MAX_BODY_CHARS else "ignore")
    except (binascii.Error, ValueError):
        return ""


def _format_body(text: str, mime: str) -> str:
    if len(text) > MAX_BODY_CHARS:
        return text[:MAX_BODY_CHARS] + "\n…"
    if "json" in mime or text[:1] in ("{", "["):
        try:
            return fast_json.reformat(text)
        except ValueError:
            return text
    return text
