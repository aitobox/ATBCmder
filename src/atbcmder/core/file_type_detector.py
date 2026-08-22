"""Multi-layer file type detector for viewer compatibility and system default fallback."""
from __future__ import annotations

import mimetypes
import os
from pathlib import Path

# Layer 2: Fast rejection blacklist for system, binary, package, archive, and proprietary files
KNOWN_BINARY_EXTS: frozenset[str] = frozenset({
    # OS installers & packages
    ".dmg", ".pkg", ".app", ".exe", ".msi", ".deb", ".rpm", ".apk", ".ipa",
    # Disk images & raw containers
    ".iso", ".img", ".vdi", ".vmdk", ".qcow2",
    # System binaries & compiled libraries
    ".dylib", ".so", ".dll", ".bin", ".o", ".a", ".lib", ".class", ".pyc", ".pyd",
    # Archives when opened directly outside VFS
    ".zip", ".tar", ".gz", ".tgz", ".bz2", ".tbz2", ".xz", ".txz", ".7z", ".rar", ".zst",
    # Proprietary office & design formats without built-in viewer support
    ".pages", ".numbers", ".key", ".pptx", ".ppt", ".xlsx", ".xls", ".vsd",
    ".sketch", ".psd", ".ai", ".blend", ".max", ".3ds",
    # Fonts
    ".ttf", ".otf", ".woff", ".woff2", ".eot",
})

# Layer 3: Known programming, markup, and configuration extensions
KNOWN_TEXT_EXTS: frozenset[str] = frozenset({
    # Plain text & docs
    ".txt", ".text", ".md", ".markdown", ".mdown", ".mkd", ".rst", ".log",
    ".csv", ".tsv", ".diff", ".patch",
    # Programming languages
    ".py", ".pyw", ".c", ".h", ".cpp", ".hpp", ".cc", ".cxx", ".hh", ".cs",
    ".java", ".kt", ".kts", ".swift", ".go", ".rs", ".rb", ".php", ".pl", ".pm",
    ".lua", ".pas", ".pp", ".inc", ".d", ".dart", ".scala", ".groovy", ".r",
    # Web & UI
    ".js", ".jsx", ".mjs", ".cjs", ".ts", ".tsx", ".vue", ".svelte",
    ".html", ".htm", ".xhtml", ".css", ".scss", ".sass", ".less",
    # Config & serialization
    ".json", ".yaml", ".yml", ".toml", ".ini", ".cfg", ".conf", ".xml",
    ".plist", ".properties", ".env", ".proto", ".graphql", ".gql",
    # Shell & scripts
    ".sh", ".bash", ".zsh", ".fish", ".bat", ".cmd", ".ps1", ".psm1",
    # Database & build
    ".sql", ".dockerfile", ".cmake", ".makefile", ".mak", ".gradle",
})


def is_known_binary_extension(ext: str) -> bool:
    """Return True if *ext* is in the explicit binary/unsupported blacklist."""
    return ext.lower() in KNOWN_BINARY_EXTS


def is_known_text_extension(ext: str) -> bool:
    """Return True if *ext* is in the recognized text/source code whitelist."""
    return ext.lower() in KNOWN_TEXT_EXTS


def is_viewer_supported(filepath: str) -> bool:
    """Determine whether *filepath* can be rendered by ATBCmder's built-in viewers.

    Evaluation follows 5 layers:
    1. Dedicated viewer panel extensions (Image, Media, PDF, EPUB, DOCX, JSON)
    2. Fast binary / installer / package blacklist
    3. Known text and source code extensions whitelist
    4. MIME type detection (text/*, image/*, audio/*, video/*)
    5. Content sniffing (reading first 8KB to check for null bytes & control chars)
    """
    if not filepath:
        return False

    ext = Path(filepath).suffix.lower()

    # Layer 1: Dedicated panel format checks
    try:
        from atbcmder.ui.universal_viewer.image_panel import ImagePanel
        if ext in ImagePanel.SUPPORTED_EXTENSIONS:
            return True
    except ImportError:
        pass

    try:
        from atbcmder.ui.universal_viewer.media_panel import MediaPanel
        if ext in MediaPanel.SUPPORTED_EXTENSIONS:
            return True
    except ImportError:
        pass

    try:
        from atbcmder.ui.universal_viewer.pdf_panel import PdfPanel
        if ext in PdfPanel.SUPPORTED_EXTENSIONS:
            try:
                from PySide6.QtPdfWidgets import QPdfView  # noqa: F401
                return True
            except ImportError:
                return False
    except ImportError:
        pass

    try:
        from atbcmder.ui.universal_viewer.epub_panel import EpubPanel
        if ext in EpubPanel.SUPPORTED_EXTENSIONS:
            return True
    except ImportError:
        pass

    try:
        from atbcmder.ui.universal_viewer.document_panel import DocumentPanel
        if ext in DocumentPanel.SUPPORTED_EXTENSIONS:
            try:
                import docx  # noqa: F401
                return True
            except ImportError:
                return False
    except ImportError:
        pass

    try:
        from atbcmder.ui.universal_viewer.data_panel import DataPanel
        if ext in DataPanel.SUPPORTED_EXTENSIONS:
            return True
    except ImportError:
        pass

    # Layer 2: Fast rejection blacklist
    if is_known_binary_extension(ext):
        return False

    # Layer 3: Known text & source code whitelist
    if is_known_text_extension(ext):
        return True

    # Layer 4: MIME type detection
    mime_type, _ = mimetypes.guess_type(filepath)
    if mime_type:
        main_type = mime_type.split("/", 1)[0].lower()
        if main_type in ("text", "image", "audio", "video"):
            return True

    # Layer 5: Safe content sniffing (first 8KB)
    if os.path.isfile(filepath):
        try:
            with open(filepath, "rb") as f:
                sample = f.read(8192)
            if not sample:
                return True  # Empty file is safe to view as text
            if b"\x00" in sample:
                return False  # Null bytes indicate binary
            # Check for excessive non-printable control characters
            control_chars = sum(
                1 for b in sample
                if b < 32 and b not in (9, 10, 13)  # \t, \n, \r are allowed
            )
            if control_chars / len(sample) > 0.30:
                return False
            # Check if text decodable (try UTF-8 first, fallback to common encodings)
            try:
                sample.decode("utf-8")
                return True
            except UnicodeDecodeError:
                # If control chars are very low (<=5%), it's text in other encodings (GBK, Latin-1, etc.)
                if control_chars / len(sample) <= 0.05:
                    return True
                return False
        except OSError:
            return False

    return False
