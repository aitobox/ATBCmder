"""EPUB path helpers and the ``epub://`` URL scheme registration.

Kept free of ebooklib and widget imports so ``main.py`` can register the
scheme cheaply before the ``QApplication`` exists (Qt WebEngine requires
custom schemes to be registered that early).
"""
from __future__ import annotations

import logging
import os
import posixpath
from urllib.parse import unquote

_log = logging.getLogger(__name__)

EPUB_SCHEME = b"epub"
_registered = False


def resolve_epub_href(href: str, base_href: str = "") -> tuple[str, str]:
    """Resolve *href* (relative to the book item *base_href*) to ``(path, fragment)``.

    Percent-escapes are decoded (CJK and space file names), ``./`` and ``../``
    segments are collapsed and the result never starts with ``/``.  A pure
    ``#fragment`` resolves to *base_href* itself.
    """
    raw, _, fragment = (href or "").partition("#")
    raw = unquote(raw)
    if raw.startswith("/"):
        path = raw
    elif raw:
        path = posixpath.join(posixpath.dirname(base_href), raw) if base_href else raw
    else:
        path = base_href
    path = posixpath.normpath(path) if path else ""
    if path in (".", "/"):
        path = ""
    return path.lstrip("/"), unquote(fragment)


def webengine_enabled() -> bool:
    """True when the WebEngine EPUB reader is opted in and importable."""
    env_flag = os.environ.get("ATBCMDER_ENABLE_WEBENGINE", "").lower()
    if env_flag in ("0", "false", "no"):
        return False
    try:
        from atbcmder.core.config import Config
        force_reader = Config().get("viewer", "force_epub_reader", default=None)
    except Exception:  # Config unavailable this early: fall back to the env flag.
        force_reader = None
    if force_reader == "simple":
        return False
    # Opt-in only: the Chromium engine costs ~100 MB.
    if env_flag not in ("1", "true", "yes") and force_reader != "webengine":
        return False
    try:
        from PySide6.QtWebEngineWidgets import QWebEngineView  # noqa: F401
        from PySide6.QtWebEngineCore import (  # noqa: F401
            QWebEngineUrlSchemeHandler,
            QWebEngineUrlRequestJob,
            QWebEngineProfile,
            QWebEnginePage,
        )
        return True
    except ImportError:
        return False


def register_epub_url_scheme(*, force: bool = False) -> bool:
    """Register ``epub://`` with Qt WebEngine; call before creating QApplication.

    Returns True when the scheme is (now or already) registered.  Without the
    registration Chromium treats ``epub://`` as an unknown, opaque scheme and
    relative resources inside chapters fail to resolve.  *force* skips the
    opt-in check when the caller already decided WebEngine is enabled.
    """
    global _registered
    if _registered:
        return True
    if not force and not webengine_enabled():
        return False
    try:
        from PySide6.QtWebEngineCore import QWebEngineUrlScheme
    except ImportError:
        return False
    scheme = QWebEngineUrlScheme(EPUB_SCHEME)
    scheme.setSyntax(QWebEngineUrlScheme.Syntax.Host)
    scheme.setFlags(
        QWebEngineUrlScheme.Flag.SecureScheme
        | QWebEngineUrlScheme.Flag.LocalScheme
        | QWebEngineUrlScheme.Flag.LocalAccessAllowed
    )
    try:
        QWebEngineUrlScheme.registerScheme(scheme)
    except RuntimeError as exc:  # Too late (QApplication already created).
        _log.debug("epub:// scheme registration skipped: %s", exc)
        return False
    _registered = True
    return True
