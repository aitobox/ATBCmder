"""Single declarative file-type registry with lightweight content sniffing.

This module is the one place that decides which built-in viewer panel renders a
file, whether F4 can edit it, and whether a file is really text. It replaces the
separate tables that used to live in ``file_type_detector``,
``external_app_finder``, the Universal Viewer dialog and Quick View.

It imports nothing from Qt or the UI layer; ``ui/universal_viewer/panel_factory``
maps a :class:`PanelId` to the concrete panel class.
"""
from __future__ import annotations

import codecs
import functools
import importlib.util
import mimetypes
import os
import re
from dataclasses import dataclass
from enum import Enum
from pathlib import Path
from typing import Optional


class PanelId(str, Enum):
    """Built-in viewer panels, independent of their Qt implementation."""

    TEXT = "text"
    IMAGE = "image"
    MEDIA = "media"
    PDF = "pdf"
    EPUB = "epub"
    DOCUMENT = "document"
    SPREADSHEET = "spreadsheet"
    PRESENTATION = "presentation"
    MARKDOWN = "markdown"
    DATA = "data"
    SQLITE = "sqlite"
    ARCHIVE = "archive"
    EMAIL = "email"
    MAILBOX = "mailbox"
    COMIC = "comic"
    FONT = "font"
    NOTEBOOK = "notebook"
    CERTIFICATE = "certificate"
    DIFF = "diff"
    HAR = "har"
    CALENDAR = "calendar"
    CONTACT = "contact"
    SUBTITLE = "subtitle"
    DATASET = "dataset"
    MESH = "mesh"
    EXECUTABLE = "executable"
    TORRENT = "torrent"
    ARRAY = "array"
    MODEL_HEADER = "model_header"
    BYTECODE = "bytecode"
    GEO = "geo"


class EditorKind(str, Enum):
    """Which F4 editor handles a file."""

    TEXT = "text"
    IMAGE = "image"
    OFFICE = "office"
    EXTERNAL_ONLY = "external_only"


class ContentKind(str, Enum):
    """What the first few KB of a file look like."""

    EMPTY = "empty"
    TEXT = "text"
    BINARY = "binary"
    EXECUTABLE = "executable"
    PDF = "pdf"
    SQLITE = "sqlite"
    IMAGE = "image"
    ARCHIVE = "archive"
    MPEG_TS = "mpeg_ts"


@dataclass(frozen=True)
class ContentSniff:
    """Result of :func:`sniff_bytes`; *encoding* is set for text with a BOM or UTF-16 layout."""

    kind: ContentKind
    encoding: Optional[str] = None
    #: The text is divided by ``# %%`` comments, like a notebook.
    has_cells: bool = False

    @property
    def is_text(self) -> bool:
        return self.kind in (ContentKind.TEXT, ContentKind.EMPTY)


@dataclass(frozen=True)
class ViewerResolution:
    """Outcome of :func:`resolve_viewer_panel`.

    ``viewable`` is False for programs and disc images, and when the built-in viewer could only show
    raw hex (installers, unknown binaries); callers such as Enter then prefer the
    system default application.
    """

    panel: PanelId
    viewable: bool
    content: Optional[ContentKind] = None


SNIFF_SIZE: int = 8192

# ---------------------------------------------------------------------------
# Extension tables (all lowercase, with the leading dot)
# ---------------------------------------------------------------------------

AUDIO_EXTENSIONS: frozenset[str] = frozenset({
    ".mp3", ".wav", ".flac", ".ogg", ".m4a", ".aac", ".wma", ".aiff", ".opus", ".ape", ".mp2",
})
# ``.ts`` is deliberately absent: it is TypeScript unless the content is MPEG-TS.
VIDEO_EXTENSIONS: frozenset[str] = frozenset({
    ".mp4", ".mkv", ".avi", ".mov", ".webm", ".flv", ".wmv", ".m4v",
})
IMAGE_EXTENSIONS: frozenset[str] = frozenset({
    ".jpg", ".jpeg", ".jfif", ".png", ".gif", ".bmp", ".webp", ".tiff", ".tif",
    ".svg", ".svgz", ".ico", ".icns", ".heic", ".heif", ".avif", ".psd", ".psb",
    ".cr2", ".nef", ".arw", ".dng", ".raf", ".orf", ".rw2",
})
# Raster formats the F4 image editor can open and write back.
IMAGE_EDITABLE_EXTENSIONS: frozenset[str] = frozenset({
    ".jpg", ".jpeg", ".jfif", ".png", ".gif", ".bmp", ".webp", ".tiff", ".tif",
    ".ico", ".heic", ".psd",
})
# Formats the F4 Office editor opens; the engine still checks the content.
OFFICE_EDITABLE_EXTENSIONS: frozenset[str] = frozenset({
    ".docx", ".docm", ".dotx", ".dotm", ".rtf",
    ".xlsx", ".xlsm", ".xltx", ".xltm", ".xls", ".xlt",
    ".pptx", ".pptm", ".ppsx", ".ppsm", ".potx", ".potm",
})
# Matches ArchiveInspectorPanel; other archive types fall back to the system app.
ARCHIVE_EXTENSIONS: frozenset[str] = frozenset({
    ".zip", ".tar", ".gz", ".tgz", ".bz2", ".tbz2", ".xz", ".txz", ".lzma", ".7z", ".rar",
    ".whl", ".jar", ".apk", ".deb", ".rpm", ".zst", ".tzst", ".lz4", ".tlz4",
})

# PEM (text) or DER (binary) under the same names: the content decides whether F4 can edit them.
CERTIFICATE_EXTENSIONS: frozenset[str] = frozenset({".pem", ".crt", ".cer", ".der", ".csr", ".p12", ".pfx"})

_PANEL_EXTENSIONS: dict[PanelId, frozenset[str]] = {
    PanelId.IMAGE: IMAGE_EXTENSIONS,
    PanelId.MEDIA: AUDIO_EXTENSIONS | VIDEO_EXTENSIONS,
    PanelId.PDF: frozenset({".pdf"}),
    PanelId.EPUB: frozenset({".epub", ".fb2"}),
    PanelId.DOCUMENT: frozenset({
        ".docx", ".docm", ".dotx", ".dotm", ".doc", ".rtf", ".odt", ".pages",
    }),
    PanelId.SPREADSHEET: frozenset({
        ".csv", ".tsv", ".xlsx", ".xlsm", ".xltx", ".xltm", ".xlsb", ".xls", ".xlt", ".ods", ".numbers",
    }),
    PanelId.PRESENTATION: frozenset({
        ".pptx", ".pptm", ".ppsx", ".ppsm", ".potx", ".potm", ".ppt", ".odp", ".key",
    }),
    PanelId.MARKDOWN: frozenset({".md", ".markdown", ".rst"}),
    PanelId.DATA: frozenset({".json", ".jsonl", ".ndjson", ".toml", ".yaml", ".yml", ".xml", ".plist",
                             ".msgpack", ".mpk", ".cbor", ".bson"}),
    PanelId.SQLITE: frozenset({".sqlite", ".sqlite3", ".db"}),
    PanelId.ARCHIVE: ARCHIVE_EXTENSIONS,
    PanelId.EMAIL: frozenset({".eml", ".emlx", ".msg"}),
    PanelId.MAILBOX: frozenset({".mbox"}),
    PanelId.COMIC: frozenset({".cbz", ".cbr", ".cb7", ".cbt"}),
    PanelId.FONT: frozenset({".ttf", ".otf", ".woff", ".woff2", ".ttc"}),
    PanelId.NOTEBOOK: frozenset({".ipynb"}),
    PanelId.CERTIFICATE: CERTIFICATE_EXTENSIONS,
    PanelId.DIFF: frozenset({".diff", ".patch"}),
    PanelId.HAR: frozenset({".har"}),
    PanelId.CALENDAR: frozenset({".ics", ".ical"}),
    PanelId.CONTACT: frozenset({".vcf", ".vcard"}),
    PanelId.SUBTITLE: frozenset({".srt", ".vtt", ".ass", ".ssa"}),
    PanelId.TORRENT: frozenset({".torrent"}),
    PanelId.ARRAY: frozenset({".npy", ".npz"}),
    PanelId.MODEL_HEADER: frozenset({".safetensors", ".gguf"}),
    PanelId.BYTECODE: frozenset({".pyc", ".pkl", ".pickle"}),
    PanelId.GEO: frozenset({".geojson", ".gpx", ".kml"}),
}

EXTENSION_TO_PANEL: dict[str, PanelId] = {
    ext: panel for panel, exts in _PANEL_EXTENSIONS.items() for ext in exts
}

#: Formats that need an optional package: the panel, and the module that reads them.
OPTIONAL_FORMATS: dict[str, tuple[PanelId, str]] = {
    **dict.fromkeys((".parquet", ".arrow", ".feather"), (PanelId.DATASET, "pyarrow")),
    **dict.fromkeys((".h5", ".hdf5"), (PanelId.DATASET, "h5py")),
    ".duckdb": (PanelId.DATASET, "duckdb"),
    ".iso": (PanelId.ARCHIVE, "pycdlib"),
    **dict.fromkeys((".stl", ".obj", ".ply", ".glb", ".gltf"), (PanelId.MESH, "trimesh")),
    **dict.fromkeys((".mobi", ".azw3"), (PanelId.EPUB, "mobi")),
}

# Text, source code, markup and configuration files (viewed in TextPanel, edited in F4).
TEXT_EXTENSIONS: frozenset[str] = frozenset({
    # Plain text & docs
    ".txt", ".text", ".log", ".out", ".err", ".trace", ".syslog",
    ".md", ".markdown", ".mdown", ".mkd", ".rst", ".fb2", ".adoc", ".asciidoc",
    ".ics", ".ical", ".vcf", ".vcard", ".srt", ".vtt", ".ass", ".ssa",
    ".tex", ".latex", ".bib", ".org", ".csv", ".tsv", ".diff", ".patch",
    # Programming languages
    ".py", ".pyw", ".pyi", ".pyx",
    ".js", ".jsx", ".ts", ".tsx", ".mts", ".cts", ".mjs", ".cjs",
    ".c", ".h", ".cpp", ".hpp", ".cc", ".hh", ".cxx", ".hxx",
    ".java", ".kt", ".kts", ".scala", ".go", ".rs", ".rb", ".php", ".pl", ".pm",
    ".swift", ".m", ".mm", ".r", ".jl", ".lua", ".tcl", ".awk", ".sed",
    ".pas", ".pp", ".lpr", ".dpr", ".inc", ".cs", ".fs", ".fsx",
    ".zig", ".nim", ".v", ".d", ".dart", ".groovy", ".clj", ".cljs",
    ".erl", ".ex", ".exs", ".hs", ".ml", ".mli", ".elm",
    # Web & UI
    ".html", ".htm", ".xhtml", ".css", ".scss", ".sass", ".less", ".styl",
    ".vue", ".svelte", ".astro",
    # Shell & scripts
    ".sh", ".bash", ".zsh", ".fish", ".ps1", ".psm1", ".bat", ".cmd",
    # Config & serialization
    ".json", ".jsonl", ".ndjson", ".jsonc", ".json5", ".har", ".geojson", ".yaml", ".yml", ".toml",
    ".xml", ".xsl", ".xslt", ".xsd", ".dtd", ".plist", ".gpx", ".kml",
    ".ini", ".cfg", ".conf", ".properties", ".env", ".envrc",
    ".proto", ".graphql", ".gql",
    # Database & build
    ".sql", ".makefile", ".mk", ".mak", ".cmake", ".gradle", ".sbt", ".dockerfile",
    # Dotfiles that also look like suffixes
    ".gitignore", ".gitattributes", ".gitmodules", ".editorconfig", ".htaccess",
})

# Text files the F4 editor opens even though a richer viewer exists for them.
TEXT_EDITABLE_EXTENSIONS: frozenset[str] = TEXT_EXTENSIONS | frozenset({".svg"})

TEXT_FILENAMES: frozenset[str] = frozenset({
    "Makefile", "makefile", "GNUmakefile", "Dockerfile", "Containerfile", "Vagrantfile",
    "Gemfile", "Rakefile", "Procfile", "Brewfile", "Podfile", "Jenkinsfile",
    "CMakeLists.txt", "LICENSE", "README", "CHANGELOG", "AUTHORS", "CONTRIBUTORS",
    "TODO", "COPYING", "NOTICE", "INSTALL",
    ".gitignore", ".gitattributes", ".gitmodules", ".editorconfig",
    ".dockerignore", ".npmrc", ".yarnrc", ".bashrc", ".zshrc", ".profile",
})

# Files that are never worth rendering: installers, disk images, compiled code,
# and proprietary formats the built-in viewer cannot decode.
KNOWN_BINARY_EXTENSIONS: frozenset[str] = frozenset({
    ".dmg", ".pkg", ".app", ".exe", ".msi", ".ipa",
    ".iso", ".img", ".vdi", ".vmdk", ".qcow2",
    ".dylib", ".so", ".dll", ".bin", ".o", ".a", ".lib", ".class", ".pyd",
    ".cab", ".cpio",
    ".vsd", ".sketch", ".ai", ".blend", ".max", ".3ds",
    ".eot",
})

#: Read piece by piece, so these have no size limit.
UNCAPPED_EXTENSIONS: frozenset[str] = frozenset({".jsonl", ".ndjson"})

# Size caps for panels that hold the whole parsed file in memory; larger files fall
# back to TextPanel, which loads in chunks. Panels take their cap from this table.
MAX_RENDER_SIZE: dict[PanelId, int] = {
    PanelId.DOCUMENT: 10 * 1024 * 1024,
    PanelId.PRESENTATION: 50 * 1024 * 1024,
    PanelId.NOTEBOOK: 20 * 1024 * 1024,
    PanelId.MARKDOWN: 10 * 1024 * 1024,
    PanelId.DATA: 20 * 1024 * 1024,
    PanelId.EMAIL: 25 * 1024 * 1024,
    PanelId.IMAGE: 50 * 1024 * 1024,
    PanelId.DIFF: 20 * 1024 * 1024,
    PanelId.HAR: 100 * 1024 * 1024,
    PanelId.CALENDAR: 50 * 1024 * 1024,
    PanelId.CONTACT: 50 * 1024 * 1024,
    PanelId.SUBTITLE: 20 * 1024 * 1024,
    PanelId.GEO: 100 * 1024 * 1024,
    PanelId.MESH: 200 * 1024 * 1024,
}

_CONTENT_TO_PANEL: dict[ContentKind, PanelId] = {
    ContentKind.PDF: PanelId.PDF,
    ContentKind.SQLITE: PanelId.SQLITE,
    ContentKind.IMAGE: PanelId.IMAGE,
}

# ---------------------------------------------------------------------------
# Content sniffing
# ---------------------------------------------------------------------------

_BOMS: tuple[tuple[bytes, str], ...] = (
    (codecs.BOM_UTF32_LE, "utf-32"),  # before UTF-16 LE: shares the FF FE prefix
    (codecs.BOM_UTF32_BE, "utf-32"),
    (codecs.BOM_UTF8, "utf-8-sig"),
    (codecs.BOM_UTF16_LE, "utf-16"),
    (codecs.BOM_UTF16_BE, "utf-16"),
)

_EXECUTABLE_MAGICS: tuple[bytes, ...] = (
    b"\x7fELF",
    b"\xfe\xed\xfa\xce", b"\xfe\xed\xfa\xcf",  # Mach-O big-endian
    b"\xce\xfa\xed\xfe", b"\xcf\xfa\xed\xfe",  # Mach-O little-endian
    b"MZ\x90\x00",  # PE / DOS executable
    b"\x00asm",  # WebAssembly
)

_ARCHIVE_MAGICS: tuple[bytes, ...] = (
    b"PK\x03\x04", b"PK\x05\x06", b"PK\x07\x08",
    b"7z\xbc\xaf\x27\x1c",
    b"Rar!\x1a\x07",
    b"\x1f\x8b",
    b"\xfd7zXZ\x00",
    b"\x28\xb5\x2f\xfd",  # Zstandard
    b"\x04\x22\x4d\x18",  # LZ4
    b"\xed\xab\xee\xdb",  # RPM
)

_IMAGE_MAGICS: tuple[bytes, ...] = (
    b"\x89PNG\r\n\x1a\n",
    b"\xff\xd8\xff",
    b"GIF87a", b"GIF89a",
    b"II*\x00", b"MM\x00*",
    b"8BPS",
)

_CELL_MARKER_RE = re.compile(rb"^#[ \t]*%%+(?:[ \t\r\n]|$)", re.MULTILINE)

_HEIF_BRANDS: frozenset[bytes] = frozenset({b"heic", b"heix", b"hevc", b"heif", b"mif1", b"msf1", b"avif", b"avis"})


def _is_executable(head: bytes) -> bool:
    """Programs and libraries of any system."""
    if head.startswith(_EXECUTABLE_MAGICS):
        return True
    if head[:4] in (b"\xca\xfe\xba\xbe", b"\xca\xfe\xba\xbf"):
        # Universal Mach-O files hold a few programs; Java classes have a version from 43 here.
        return 0 < int.from_bytes(head[4:8], "big") < 43
    if head[:2] == b"MZ" and len(head) >= 64:  # other linkers, and UEFI
        header = int.from_bytes(head[60:64], "little")
        return head[header:header + 4] == b"PE\x00\x00"
    return False


def _is_mpeg_ts(head: bytes) -> bool:
    """MPEG transport streams repeat a 0x47 sync byte every 188 (or 192) bytes."""
    for packet, offset in ((188, 0), (192, 4)):
        positions = range(offset, len(head), packet)
        if len(positions) >= 3 and all(head[i] == 0x47 for i in positions):
            return True
    return False


def _utf16_layout(head: bytes) -> Optional[str]:
    """Detect BOM-less UTF-16 text by the zero bytes in every other position."""
    sample = head[: len(head) - (len(head) % 2)]
    if len(sample) < 4:
        return None
    even, odd = sample[0::2], sample[1::2]
    even_zero = even.count(0) / len(even)
    odd_zero = odd.count(0) / len(odd)
    if odd_zero > 0.4 and even_zero < 0.05:
        encoding = "utf-16-le"
    elif even_zero > 0.4 and odd_zero < 0.05:
        encoding = "utf-16-be"
    else:
        return None
    try:
        text = sample.decode(encoding)
    except UnicodeDecodeError:
        return None
    controls = sum(1 for ch in text if ord(ch) < 32 and ch not in "\t\n\r\f")
    return encoding if controls <= len(text) * 0.05 else None


def sniff_bytes(head: bytes) -> ContentSniff:
    """Classify a file from its first few KB."""
    if not head:
        return ContentSniff(ContentKind.EMPTY)

    for bom, encoding in _BOMS:
        if head.startswith(bom):
            return ContentSniff(ContentKind.TEXT, encoding)

    if head.startswith(b"%PDF-"):
        return ContentSniff(ContentKind.PDF)
    if head.startswith(b"SQLite format 3\x00"):
        return ContentSniff(ContentKind.SQLITE)
    if head.startswith(_IMAGE_MAGICS) or (head[:4] == b"RIFF" and head[8:12] == b"WEBP"):
        return ContentSniff(ContentKind.IMAGE)
    if head[4:8] == b"ftyp" and head[8:12] in _HEIF_BRANDS:
        return ContentSniff(ContentKind.IMAGE)
    if head.startswith(_ARCHIVE_MAGICS) or (head[:3] == b"BZh" and head[4:10] == b"1AY&SY"):
        return ContentSniff(ContentKind.ARCHIVE)
    if _is_executable(head):
        return ContentSniff(ContentKind.EXECUTABLE)
    if head.startswith(b"#!"):
        return ContentSniff(ContentKind.TEXT, has_cells=_CELL_MARKER_RE.search(head) is not None)
    if _is_mpeg_ts(head):
        return ContentSniff(ContentKind.MPEG_TS)

    if b"\x00" in head:
        encoding = _utf16_layout(head)
        if encoding:
            return ContentSniff(ContentKind.TEXT, encoding)
        return ContentSniff(ContentKind.BINARY)

    controls = sum(1 for b in head if b < 32 and b not in (9, 10, 12, 13, 27))
    if controls / len(head) > 0.30:
        return ContentSniff(ContentKind.BINARY)
    try:
        # final=False tolerates a multi-byte character cut off at the sample end.
        codecs.getincrementaldecoder("utf-8")().decode(head, final=False)
        return ContentSniff(ContentKind.TEXT, has_cells=_CELL_MARKER_RE.search(head) is not None)
    except UnicodeDecodeError:
        # Legacy 8-bit text (GBK, Latin-1, ...) has almost no control bytes.
        if controls / len(head) <= 0.05:
            return ContentSniff(ContentKind.TEXT)
        return ContentSniff(ContentKind.BINARY)


def sniff_file(filepath: str, size: int = SNIFF_SIZE) -> Optional[ContentSniff]:
    """Sniff a regular local file; ``None`` if it is missing, not a file, or unreadable."""
    try:
        if not os.path.isfile(filepath):
            return None
        with open(filepath, "rb") as fh:
            return sniff_bytes(fh.read(size))
    except OSError:
        return None


# ---------------------------------------------------------------------------
# Query API
# ---------------------------------------------------------------------------

def _suffix(filepath: str) -> str:
    return Path(filepath).suffix.lower()


def is_text_name(filepath: str) -> bool:
    """True when the file name or extension alone marks the file as text."""
    name = os.path.basename(filepath)
    return name in TEXT_FILENAMES or _suffix(filepath) in TEXT_EXTENSIONS


@functools.lru_cache(maxsize=None)
def is_installed(module: str) -> bool:
    """Whether the optional *module* can be imported; it is not loaded for this."""
    try:
        return importlib.util.find_spec(module) is not None
    except (ImportError, ValueError):
        return False


def panel_for_extension(ext: str) -> Optional[PanelId]:
    """Dedicated (non-text) panel for *ext*, ignoring file content."""
    return EXTENSION_TO_PANEL.get(ext.lower())


def resolve_viewer_panel(filepath: str, *, sniff: bool = True) -> ViewerResolution:
    """Pick the built-in viewer panel for *filepath*.

    The extension decides when it is unambiguous; ``.ts`` and unknown or
    missing extensions are settled by the file content when *sniff* is True.
    """
    ext = _suffix(filepath)
    content = sniff_file(filepath) if sniff else None
    kind = content.kind if content else None

    if os.path.basename(filepath) in TEXT_FILENAMES:
        return ViewerResolution(PanelId.TEXT, True, kind)

    if ext == ".ts":
        if kind == ContentKind.MPEG_TS:
            return ViewerResolution(PanelId.MEDIA, True, kind)
        return ViewerResolution(PanelId.TEXT, True, kind)

    panel = EXTENSION_TO_PANEL.get(ext)
    if panel is not None:
        return ViewerResolution(panel, True, kind)
    optional = OPTIONAL_FORMATS.get(ext)
    if optional is not None and not (ext == ".obj" and kind is ContentKind.BINARY):  # compiled code
        # Without the package, F3 names it and Enter opens the system's application. Enter
        # always does so for disc images, to mount them.
        panel, module = optional
        viewable = ext != ".iso" and (is_installed(module) or kind is ContentKind.TEXT)
        return ViewerResolution(panel, viewable, kind)
    if kind is ContentKind.EXECUTABLE and ext not in TEXT_EXTENSIONS:
        # F3 explains the file; Enter must go on treating it as a program.
        return ViewerResolution(PanelId.EXECUTABLE, False, kind)
    if ext in KNOWN_BINARY_EXTENSIONS:
        return ViewerResolution(PanelId.TEXT, False, kind)
    if ext == ".py" and content is not None and content.has_cells:
        return ViewerResolution(PanelId.NOTEBOOK, True, kind)
    if ext in TEXT_EXTENSIONS:
        return ViewerResolution(PanelId.TEXT, True, kind)

    if content is not None:
        sniffed_panel = _CONTENT_TO_PANEL.get(content.kind)
        if sniffed_panel is not None:
            return ViewerResolution(sniffed_panel, True, kind)
        return ViewerResolution(PanelId.TEXT, content.is_text, kind)

    # Not readable (or not sniffed): fall back to the name.
    if not ext:
        return ViewerResolution(PanelId.TEXT, True, kind)
    mime_type, _ = mimetypes.guess_type(filepath)
    if mime_type and mime_type.split("/", 1)[0] in ("text", "image", "audio", "video"):
        return ViewerResolution(PanelId.TEXT, mime_type.startswith("text/"), kind)
    return ViewerResolution(PanelId.TEXT, False, kind)


def resolve_editor_kind(filepath: str, *, sniff: bool = True) -> EditorKind:
    """Pick the F4 editor for *filepath*.

    A missing file is a new file and opens in the text editor when its name
    is text-like or extensionless.
    """
    ext = _suffix(filepath)
    if ext in IMAGE_EDITABLE_EXTENSIONS:
        return EditorKind.IMAGE
    if ext in OFFICE_EDITABLE_EXTENSIONS:
        return EditorKind.OFFICE
    if os.path.basename(filepath) in TEXT_FILENAMES or ext in TEXT_EDITABLE_EXTENSIONS:
        # ``a.out`` and friends: a text-looking name over compiled code.
        content = sniff_file(filepath) if sniff else None
        if content is not None and content.kind is ContentKind.EXECUTABLE:
            return EditorKind.EXTERNAL_ONLY
        return EditorKind.TEXT
    if (ext in EXTENSION_TO_PANEL and ext not in CERTIFICATE_EXTENSIONS) or ext in KNOWN_BINARY_EXTENSIONS:
        return EditorKind.EXTERNAL_ONLY

    content = sniff_file(filepath) if sniff else None
    if content is not None:
        return EditorKind.TEXT if content.is_text else EditorKind.EXTERNAL_ONLY
    return EditorKind.TEXT if not ext else EditorKind.EXTERNAL_ONLY


def is_audio_player_eligible(filepath: str) -> bool:
    """True for audio files the standalone audio player can queue."""
    return _suffix(filepath) in AUDIO_EXTENSIONS


def max_render_size(panel: PanelId) -> Optional[int]:
    """Default size cap for *panel*, or ``None`` if it streams large files."""
    return MAX_RENDER_SIZE.get(panel)
