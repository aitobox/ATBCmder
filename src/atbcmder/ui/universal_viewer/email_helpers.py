"""Helper utilities, lazy email parser, async worker, and FlowLayout for EmailPanel."""
from __future__ import annotations

from dataclasses import dataclass, field
import email
from email.header import decode_header, make_header
import email.policy
from html.parser import HTMLParser
import logging
import os
import re
import shutil
import tempfile
from typing import Any, Optional

from PySide6.QtCore import QObject, QPoint, QRect, QRunnable, QSize, Qt, Signal
from PySide6.QtWidgets import QLayout, QLayoutItem, QSizePolicy, QStyle, QWidget

from .html_sanitizer import sanitize_html
from .mail_source import MessageSpan, read_message

_log = logging.getLogger(__name__)

#: Maximum raw source characters materialized into the Raw Source code viewer.
MAX_RAW_SOURCE_CHARS: int = 512 * 1024


@dataclass(frozen=True)
class AttachmentInfo:
    """Lightweight metadata for a lazily decoded email attachment."""

    filename: str
    content_type: str
    part_index: int
    estimated_size: int

    def __getitem__(self, index: int) -> Any:
        """Provide legacy tuple-like indexing: (filename, estimated_size, content_type, part_index)."""
        return (self.filename, self.estimated_size, self.content_type, self.part_index)[index]


@dataclass
class ParsedEmail:
    """Structured result of parsing an .eml file without decoding attachment payloads."""

    subject: str = ""
    sender: str = ""
    to: str = ""
    cc: str = ""
    reply_to: str = ""
    date: str = ""
    html_body: Optional[str] = None
    plain_body: Optional[str] = None
    raw_source: str = ""
    inline_images: list[tuple[str, bytes]] = field(default_factory=list)
    attachments: list[AttachmentInfo] = field(default_factory=list)


def decode_header_str(raw_header: Any) -> str:
    """Decode MIME RFC 2047 encoded header value safely."""
    if raw_header is None:
        return ""
    text = str(raw_header).strip()
    if not text:
        return ""
    if "=?" not in text:
        return text
    try:
        return str(make_header(decode_header(text))).strip()
    except Exception:  # Malformed header: return best-effort string.
        return text


def sanitize_attachment_filename(raw_name: Optional[str]) -> str:
    """Strip directory components and control characters from attachment filenames."""
    name = str(raw_name or "").replace("\\", "/")
    name = os.path.basename(name)
    name = re.sub(r"[\x00-\x1f\x7f]", "", name).strip()
    if name in ("", ".", ".."):
        return "attachment.bin"
    return name


def format_size(size_bytes: int) -> str:
    """Format byte size into a compact human-readable string."""
    size = max(0, int(size_bytes))
    if size < 1024:
        return f"{size} B"
    value = float(size)
    for unit in ("KB", "MB", "GB"):
        value /= 1024.0
        if value < 1024.0 or unit == "GB":
            return f"{value:.1f} {unit}"
    return f"{value:.1f} TB"


def estimate_part_size(part: email.message.Message) -> int:
    """Estimate decoded attachment size WITHOUT calling ``get_payload(decode=True)``."""
    size_param = part.get_param("size", header="Content-Disposition")
    if isinstance(size_param, str) and size_param.strip().isdecimal():
        return max(0, int(size_param.strip()))

    raw_payload = part.get_payload(decode=False)
    if raw_payload is None:
        return 0
    if isinstance(raw_payload, bytes):
        raw_bytes_len = len(raw_payload)
        raw_str = ""
    elif isinstance(raw_payload, str):
        raw_str = raw_payload
        raw_bytes_len = len(raw_str.encode("utf-8", errors="ignore"))
    else:
        return 0

    cte = str(part.get("Content-Transfer-Encoding", "")).strip().lower()
    if cte == "base64":
        compact = "".join(raw_str.split()) if raw_str else ""
        if not compact:
            return (raw_bytes_len * 3) // 4
        padding = 2 if compact.endswith("==") else (1 if compact.endswith("=") else 0)
        return max(0, (len(compact) * 3) // 4 - padding)
    if cte == "quoted-printable" and raw_str:
        soft_breaks = raw_str.count("=\r\n") + raw_str.count("=\n")
        encoded_triplets = len(re.findall(r"=[0-9A-Fa-f]{2}", raw_str))
        return max(0, len(raw_str.encode("latin-1", errors="ignore")) - soft_breaks * 2 - encoded_triplets * 2)
    return raw_bytes_len


def _decode_text_part(part: email.message.Message) -> str:
    """Decode a text/plain or text/html MIME part cleanly."""
    payload = part.get_payload(decode=True)
    if payload is None:
        raw = part.get_payload(decode=False)
        return raw if isinstance(raw, str) else ""
    charset = part.get_content_charset() or "utf-8"
    try:
        return payload.decode(charset, errors="replace")
    except (LookupError, UnicodeDecodeError):
        return payload.decode("utf-8", errors="replace")


def _extract_part_bytes(part: email.message.Message) -> bytes:
    """Decode raw bytes for a single MIME part on demand."""
    payload = part.get_payload(decode=True)
    if isinstance(payload, (bytes, bytearray)):
        return bytes(payload)
    try:
        content = part.get_content()
        if isinstance(content, (bytes, bytearray)):
            return bytes(content)
        if isinstance(content, str):
            return content.encode("utf-8", errors="replace")
    except Exception as exc:  # Fallback to raw undecoded payload when get_content() fails.
        _log.debug("MIME part get_content() fallback: %s", exc)
    raw = part.get_payload(decode=False)
    if isinstance(raw, str):
        return raw.encode("utf-8", errors="replace")
    if isinstance(raw, (bytes, bytearray)):
        return bytes(raw)
    return b""


class _HtmlToTextParser(HTMLParser):
    """Lightweight HTML-to-plain-text converter for HTML-only emails."""

    _BLOCK_TAGS = frozenset({"p", "div", "br", "li", "tr", "h1", "h2", "h3", "h4", "h5", "h6", "blockquote", "pre", "hr"})

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self._parts: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, Optional[str]]]) -> None:
        if tag.lower() == "br":
            self._parts.append("\n")
        elif tag.lower() == "li":
            self._parts.append("\n• ")

    def handle_endtag(self, tag: str) -> None:
        if tag.lower() in self._BLOCK_TAGS:
            self._parts.append("\n")

    def handle_data(self, data: str) -> None:
        self._parts.append(data)

    def get_text(self) -> str:
        raw = "".join(self._parts)
        return re.sub(r"\n{3,}", "\n\n", raw).strip()


def html_to_plain_fallback(html_markup: str) -> str:
    """Extract readable plain text from sanitized HTML."""
    if not html_markup:
        return ""
    parser = _HtmlToTextParser()
    parser.feed(html_markup)
    parser.close()
    return parser.get_text()


def parse_email_bytes(raw: bytes, *, max_raw_source_chars: int = MAX_RAW_SOURCE_CHARS) -> ParsedEmail:
    """Parse raw .eml bytes using ``email.policy.default`` with lazy attachment metadata."""
    msg = email.message_from_bytes(raw, policy=email.policy.default)

    parsed = ParsedEmail(
        subject=decode_header_str(msg.get("subject")),
        sender=decode_header_str(msg.get("from")),
        to=decode_header_str(msg.get("to")),
        cc=decode_header_str(msg.get("cc")),
        reply_to=decode_header_str(msg.get("reply-to")),
        date=decode_header_str(msg.get("date")),
    )

    if len(raw) > max_raw_source_chars:
        snippet = raw[:max_raw_source_chars].decode("utf-8", errors="replace")
        parsed.raw_source = f"{snippet}\n\n... [Truncated raw source: {format_size(len(raw))}]"
    else:
        parsed.raw_source = raw.decode("utf-8", errors="replace")

    html_raw: Optional[str] = None
    plain_raw: Optional[str] = None

    for part_index, part in enumerate(msg.walk()):
        if part.is_multipart():
            continue

        content_disposition = str(part.get("Content-Disposition", "") or "")
        disp_lower = content_disposition.lower()
        filename = part.get_filename()
        if filename:
            filename = decode_header_str(filename)
        content_type = part.get_content_type()

        cid = part.get("Content-ID")
        clean_cid = str(cid).strip("<> \r\n") if cid else ""

        is_attachment = (
            "attachment" in disp_lower
            or (bool(filename) and "inline" not in disp_lower and not clean_cid)
        )

        if is_attachment:
            safe_fn = sanitize_attachment_filename(filename)
            est_size = estimate_part_size(part)
            parsed.attachments.append(
                AttachmentInfo(
                    filename=safe_fn,
                    content_type=content_type,
                    part_index=part_index,
                    estimated_size=est_size,
                )
            )
        elif content_type.startswith("image/") and clean_cid:
            img_bytes = _extract_part_bytes(part)
            if img_bytes:
                parsed.inline_images.append((f"cid:{clean_cid}", img_bytes))
        elif content_type == "text/html" and html_raw is None:
            html_raw = _decode_text_part(part)
        elif content_type == "text/plain" and plain_raw is None:
            plain_raw = _decode_text_part(part)

    if html_raw is not None:
        parsed.html_body = sanitize_html(html_raw)
    if plain_raw is not None:
        parsed.plain_body = plain_raw

    return parsed


def parse_email_file(filepath: str, span: Optional[MessageSpan] = None) -> ParsedEmail:
    """Read and parse a message file, or the message at *span* of a mailbox, lazily.

    Attachment payloads stay undecoded.
    """
    return parse_email_bytes(read_message(filepath, span))


def _read_mime(filepath: str, span: Optional[MessageSpan]) -> email.message.Message:
    return email.message_from_bytes(read_message(filepath, span), policy=email.policy.default)


def extract_attachment_bytes(filepath: str, part_index: int, span: Optional[MessageSpan] = None) -> bytes:
    """Decode and return raw bytes for a single attachment part on demand."""
    msg = _read_mime(filepath, span)
    for idx, part in enumerate(msg.walk()):
        if idx == part_index:
            return _extract_part_bytes(part)
    raise IndexError(f"Attachment part index {part_index} not found in {filepath}")


def resolve_unique_path(dest_dir: str, filename: str) -> str:
    """Return a safe, collision-free file path strictly inside *dest_dir*."""
    safe_fn = sanitize_attachment_filename(filename)
    root_real = os.path.realpath(dest_dir)
    stem, ext = os.path.splitext(safe_fn)

    counter = 0
    while True:
        candidate_name = safe_fn if counter == 0 else f"{stem} ({counter}){ext}"
        candidate = os.path.join(root_real, candidate_name)
        cand_real = os.path.realpath(candidate)
        if os.path.commonpath([root_real, cand_real]) != root_real:
            raise ValueError(f"Blocked unsafe destination path: {filename!r}")
        if not os.path.exists(cand_real):
            return cand_real
        counter += 1


def extract_attachment_to_temp(
    filepath: str, att: AttachmentInfo, span: Optional[MessageSpan] = None
) -> tuple[str, str]:
    """Extract a single attachment to a fresh temp directory with filename sanitization."""
    data = extract_attachment_bytes(filepath, att.part_index, span)
    temp_dir = tempfile.mkdtemp(prefix="atbcmder_eml_")
    try:
        dest_path = resolve_unique_path(temp_dir, att.filename)
        with open(dest_path, "wb") as out:
            out.write(data)
        return temp_dir, dest_path
    except Exception:
        shutil.rmtree(temp_dir, ignore_errors=True)
        raise


def extract_all_attachments(
    filepath: str,
    attachments: list[AttachmentInfo],
    dest_dir: str,
    span: Optional[MessageSpan] = None,
) -> list[str]:
    """Decode and extract all listed attachments into *dest_dir* with traversal & collision safety."""
    if not attachments:
        return []
    target_indices = {att.part_index: att for att in attachments}
    written: list[str] = []

    msg = _read_mime(filepath, span)
    for idx, part in enumerate(msg.walk()):
        att = target_indices.get(idx)
        if att is None:
            continue
        data = _extract_part_bytes(part)
        dest_path = resolve_unique_path(dest_dir, att.filename)
        with open(dest_path, "wb") as out:
            out.write(data)
        written.append(dest_path)
    return written


class EmailParseSignals(QObject):
    """Signals emitted by :class:`EmailParseRunnable`."""

    finished = Signal(int, object)  # (generation, ParsedEmail)
    failed = Signal(int, str, str)  # (generation, error_kind, detail)


class EmailParseRunnable(QRunnable):
    """Background runnable that parses a message off the GUI thread."""

    def __init__(self, generation: int, filepath: str, span: Optional[MessageSpan] = None) -> None:
        super().__init__()
        self.setAutoDelete(True)
        self._generation = generation
        self._filepath = filepath
        self._span = span
        self._cancelled = False
        self.signals = EmailParseSignals()

    def cancel(self) -> None:
        self._cancelled = True

    def run(self) -> None:
        if self._cancelled:
            return
        try:
            parsed = parse_email_file(self._filepath, self._span)
            if not self._cancelled:
                self.signals.finished.emit(self._generation, parsed)
        except Exception as exc:
            if not self._cancelled:
                self.signals.failed.emit(self._generation, "read_error", str(exc))


class FlowLayout(QLayout):
    """Standard Qt wrapping flow layout for responsive attachment chips."""

    def __init__(
        self,
        parent: Optional[QWidget] = None,
        margin: int = -1,
        h_spacing: int = 6,
        v_spacing: int = 6,
    ) -> None:
        super().__init__(parent)
        if margin >= 0:
            self.setContentsMargins(margin, margin, margin, margin)
        self._h_space = h_spacing
        self._v_space = v_spacing
        self._item_list: list[QLayoutItem] = []

    def __del__(self) -> None:
        while self.count():
            self.takeAt(0)

    def addItem(self, item: QLayoutItem) -> None:
        self._item_list.append(item)

    def horizontalSpacing(self) -> int:
        if self._h_space >= 0:
            return self._h_space
        return self._smart_spacing(QStyle.PixelMetric.PM_LayoutHorizontalSpacing)

    def verticalSpacing(self) -> int:
        if self._v_space >= 0:
            return self._v_space
        return self._smart_spacing(QStyle.PixelMetric.PM_LayoutVerticalSpacing)

    def count(self) -> int:
        return len(self._item_list)

    def itemAt(self, index: int) -> Optional[QLayoutItem]:
        if 0 <= index < len(self._item_list):
            return self._item_list[index]
        return None

    def takeAt(self, index: int) -> Optional[QLayoutItem]:
        if 0 <= index < len(self._item_list):
            return self._item_list.pop(index)
        return None

    def expandingDirections(self) -> Qt.Orientation:
        return Qt.Orientation(0)

    def hasHeightForWidth(self) -> bool:
        return True

    def heightForWidth(self, width: int) -> int:
        return self._do_layout(QRect(0, 0, width, 0), test_only=True)

    def setGeometry(self, rect: QRect) -> None:
        super().setGeometry(rect)
        self._do_layout(rect, test_only=False)

    def sizeHint(self) -> QSize:
        return self.minimumSize()

    def minimumSize(self) -> QSize:
        size = QSize()
        for item in self._item_list:
            size = size.expandedTo(item.minimumSize())
        margins = self.contentsMargins()
        size += QSize(margins.left() + margins.right(), margins.top() + margins.bottom())
        return size

    def _do_layout(self, rect: QRect, *, test_only: bool) -> int:
        margins = self.contentsMargins()
        effective = rect.adjusted(margins.left(), margins.top(), -margins.right(), -margins.bottom())
        x = effective.x()
        y = effective.y()
        line_height = 0

        for item in self._item_list:
            wid = item.widget()
            space_x = self.horizontalSpacing()
            if space_x == -1 and wid is not None:
                space_x = wid.style().layoutSpacing(
                    QSizePolicy.ControlType.PushButton,
                    QSizePolicy.ControlType.PushButton,
                    Qt.Orientation.Horizontal,
                )
            space_y = self.verticalSpacing()
            if space_y == -1 and wid is not None:
                space_y = wid.style().layoutSpacing(
                    QSizePolicy.ControlType.PushButton,
                    QSizePolicy.ControlType.PushButton,
                    Qt.Orientation.Vertical,
                )

            item_size = item.sizeHint()
            next_x = x + item_size.width() + space_x
            if next_x - space_x > effective.right() and line_height > 0:
                x = effective.x()
                y = y + line_height + space_y
                next_x = x + item_size.width() + space_x
                line_height = 0

            if not test_only:
                item.setGeometry(QRect(QPoint(x, y), item_size))

            x = next_x
            line_height = max(line_height, item_size.height())

        return y + line_height - rect.y() + margins.bottom()

    def _smart_spacing(self, pm: QStyle.PixelMetric) -> int:
        parent = self.parent()
        if parent is None:
            return -1
        if isinstance(parent, QWidget):
            return parent.style().pixelMetric(pm, None, parent)
        if isinstance(parent, QLayout):
            return parent.spacing()
        return -1
