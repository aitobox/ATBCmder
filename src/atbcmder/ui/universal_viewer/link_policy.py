"""Shared link policy for QTextBrowser-based viewer panels.

``install_link_policy`` turns off QTextBrowser's own link following (which
would open ``file://`` targets or load arbitrary local files as the page) and
routes every click through :func:`classify_link`:

* ``#anchor`` scrolls within the document;
* relative Markdown links that stay inside the document's folder open in the
  viewer itself (``..`` escapes are refused);
* ``http``, ``https`` and ``mailto`` open in the default application; a tooltip on
  hover names the real host, and warns when the link text shows another one;
* other local files ask for confirmation first, and executables, bundles and
  scripts are always blocked.
"""
from __future__ import annotations

import enum
import html
import os
import re
import stat
import weakref
from dataclasses import dataclass
from typing import Callable, Optional

from PySide6.QtCore import QPoint, QPointF, Qt, QUrl
from PySide6.QtGui import QCursor, QDesktopServices
from PySide6.QtWidgets import QMessageBox, QTextBrowser, QToolTip, QWidget

from atbcmder.core.i18n import safe_tr, tr

WEB_SCHEMES = frozenset({"http", "https", "mailto"})
_ASCII_HOST = QUrl.ComponentFormattingOption.EncodeUnicode
_MAX_SHOWN_URL = 300
#: A link text that is itself an address: ``https://example.com/…``, ``www.example.com``, ``example.com``.
_ADDRESS_RE = re.compile(r"(?:https?://)?((?:[\w-]+\.)+[^\W\d_]{2,})(?=[/:?#]|$)", re.IGNORECASE)
MARKDOWN_EXTENSIONS = frozenset({".md", ".markdown", ".mdown", ".mkd", ".mkdn", ".rst"})

#: Extensions that launch code when "opened"; never opened from a document link.
EXECUTABLE_EXTENSIONS = frozenset({
    ".app", ".command", ".tool", ".sh", ".bash", ".zsh", ".csh", ".fish", ".py", ".pyw",
    ".pl", ".rb", ".php", ".js", ".jar", ".scpt", ".scptd", ".applescript", ".workflow",
    ".action", ".terminal", ".pkg", ".mpkg", ".dmg", ".exe", ".bat", ".cmd", ".com",
    ".msi", ".ps1", ".vbs", ".prefpane", ".kext", ".plugin", ".webloc", ".inetloc",
    ".fileloc", ".url", ".desktop",
})


class LinkAction(enum.Enum):
    ANCHOR = "anchor"            # scroll within the current document
    OPEN_IN_VIEWER = "viewer"    # open a sibling document in the viewer
    OPEN_EXTERNAL = "external"   # web / mail link
    CONFIRM_LOCAL = "confirm"    # local file: ask before handing it to the OS
    BLOCKED = "blocked"          # refused (script schemes, executables, escapes)


@dataclass(frozen=True)
class LinkDecision:
    action: LinkAction
    target: str = ""             # anchor name, local path or URL string


def _is_executable(path: str) -> bool:
    ext = os.path.splitext(path)[1].lower()
    if ext in EXECUTABLE_EXTENSIONS:
        return True
    try:
        st = os.stat(path)
    except OSError:  # Missing target: not executable (it cannot be opened anyway).
        return False
    if stat.S_ISDIR(st.st_mode):
        return True  # Folders (and .app bundles) are launched, not viewed.
    return bool(st.st_mode & (stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH))


def _within(path: str, root: str) -> bool:
    try:
        return os.path.commonpath([os.path.realpath(path), os.path.realpath(root)]) == os.path.realpath(root)
    except ValueError:
        return False


def classify_link(url: QUrl, document_path: str = "", *,
                  allow_viewer_navigation: bool = False) -> LinkDecision:
    """Decide what clicking *url* inside the document at *document_path* does."""
    scheme = url.scheme().lower()
    if scheme in WEB_SCHEMES:
        return LinkDecision(LinkAction.OPEN_EXTERNAL, url.toString())
    if scheme not in ("", "file"):
        return LinkDecision(LinkAction.BLOCKED, url.toString())

    raw_path = url.toLocalFile() if scheme == "file" else url.path()
    doc_abs = os.path.abspath(document_path) if document_path else ""
    if url.hasFragment() and (not raw_path or (doc_abs and os.path.abspath(
            raw_path if os.path.isabs(raw_path) else os.path.join(os.path.dirname(doc_abs), raw_path)
    ) == doc_abs)):
        return LinkDecision(LinkAction.ANCHOR, url.fragment())
    if not raw_path:
        return LinkDecision(LinkAction.BLOCKED, url.toString())

    base_dir = os.path.dirname(doc_abs) if doc_abs else ""
    if os.path.isabs(raw_path) or not base_dir:
        local = os.path.normpath(raw_path)
        relative_inside = False
    else:
        local = os.path.normpath(os.path.join(base_dir, raw_path))
        relative_inside = _within(local, base_dir)

    if _is_executable(local):
        return LinkDecision(LinkAction.BLOCKED, local)
    if (allow_viewer_navigation and scheme == "" and relative_inside
            and os.path.splitext(local)[1].lower() in MARKDOWN_EXTENSIONS):
        return LinkDecision(LinkAction.OPEN_IN_VIEWER, local)
    if not relative_inside and scheme == "" and not os.path.isabs(raw_path):
        return LinkDecision(LinkAction.BLOCKED, local)  # ../ escape out of the document folder
    return LinkDecision(LinkAction.CONFIRM_LOCAL, local)


def _shown_host(text: str) -> str:
    """The host that *text* claims to lead to, if it looks like a web address."""
    match = _ADDRESS_RE.match(text.strip())
    return QUrl(f"https://{match.group(1)}").host(_ASCII_HOST).lower() if match is not None else ""


def describe_destination(url: QUrl, link_text: str = "") -> str:
    """Rich text naming where *url* really leads; the host comes first and in bold.

    Hosts with foreign letters appear in their ASCII form, which shows look-alikes.
    A warning follows when *link_text* is the address of another site.
    """
    host = url.host(_ASCII_HOST).lower()
    if not host:  # mailto:
        return f"<p>{html.escape(url.toString()[:_MAX_SHOWN_URL])}</p>"
    lines = [f"<b>{html.escape(host)}</b>", html.escape(url.toString()[:_MAX_SHOWN_URL])]
    shown = _shown_host(link_text)
    if shown and shown.removeprefix("www.") != host.removeprefix("www."):
        lines.append("⚠️ " + html.escape(safe_tr("The link text shows a different address: %s", shown)))
    return "<p>" + "<br/>".join(lines) + "</p>"


def _link_text(browser: QTextBrowser, position: QPoint) -> str:
    """The text of the link at *position* in the viewport."""
    offset = browser.document().documentLayout().hitTest(
        QPointF(position.x() + browser.horizontalScrollBar().value(),
                position.y() + browser.verticalScrollBar().value()),
        Qt.HitTestAccuracy.ExactHit)
    if offset < 0:
        return ""
    block = browser.document().findBlock(offset)
    text, href, hit = "", "", False
    fragments = block.begin()
    while not fragments.atEnd():
        fragment = fragments.fragment()
        target = fragment.charFormat().anchorHref()
        if target != href:
            if hit:
                break
            text, href = "", target
        if target:
            text += fragment.text()
            hit = hit or fragment.contains(offset)
        fragments += 1
    return text if hit else ""


class LinkPolicy:
    """Connects a QTextBrowser to the shared link policy."""

    def __init__(self, browser: QTextBrowser, document_path: Callable[[], str], *,
                 open_in_viewer: Optional[Callable[[str], bool]] = None,
                 on_anchor: Optional[Callable[[str], bool]] = None) -> None:
        """*on_anchor* gets the name of a clicked anchor, and returns True to prevent scrolling to it."""
        self._on_anchor = on_anchor
        self._browser: Optional[QTextBrowser] = browser
        self._document_path: Optional[Callable[[], str]] = document_path
        self._open_in_viewer: Optional[Callable[[str], bool]] = open_in_viewer
        browser.setOpenExternalLinks(False)
        browser.setOpenLinks(False)
        browser.anchorClicked.connect(self.handle)
        browser.highlighted.connect(self._show_hover)
        self_ref = weakref.ref(self)
        browser.destroyed.connect(lambda *_: (lp := self_ref()) is not None and lp.cleanup())

    def cleanup(self) -> None:
        """Drop widget and panel callback references when the browser is destroyed."""
        self._browser = None
        self._document_path = None
        self._open_in_viewer = None
        self._on_anchor = None

    def _show_hover(self, url: QUrl) -> None:
        if self._browser is None:
            return
        if url.isEmpty() or url.scheme().lower() not in WEB_SCHEMES:
            QToolTip.hideText()
            return
        position = self._browser.viewport().mapFromGlobal(QCursor.pos())
        QToolTip.showText(
            QCursor.pos(), describe_destination(url, _link_text(self._browser, position)), self._browser)

    def handle(self, url: QUrl) -> LinkDecision:
        if self._browser is None or self._document_path is None:
            return LinkDecision(LinkAction.BLOCKED, url.toString())
        decision = classify_link(url, self._document_path(),
                                 allow_viewer_navigation=self._open_in_viewer is not None)
        parent: QWidget = self._browser
        if decision.action is LinkAction.ANCHOR:
            if self._on_anchor is None or not self._on_anchor(decision.target):
                self._browser.scrollToAnchor(decision.target)
        elif decision.action is LinkAction.OPEN_EXTERNAL:
            QDesktopServices.openUrl(QUrl(decision.target))
        elif decision.action is LinkAction.OPEN_IN_VIEWER:
            if not os.path.isfile(decision.target):
                return decision
            if self._open_in_viewer is not None and self._open_in_viewer(decision.target):
                return decision
            # No viewer host (e.g. Quick View): treat it like any local file.
            self._confirm_and_open(decision.target)
        elif decision.action is LinkAction.CONFIRM_LOCAL:
            if os.path.exists(decision.target):
                self._confirm_and_open(decision.target)
        else:
            QMessageBox.warning(
                parent,
                tr("Link Blocked"),
                safe_tr("For your safety this link was not opened:\n%s", decision.target),
            )
        return decision

    def _confirm_and_open(self, path: str) -> None:
        answer = QMessageBox.question(
            self._browser,
            tr("Open Local File?"),
            safe_tr("This document links to a file on your Mac:\n%s\n\n"
                    "Open it with its default application?", path),
            QMessageBox.StandardButton.Open | QMessageBox.StandardButton.Cancel,
            QMessageBox.StandardButton.Cancel,
        )
        if answer == QMessageBox.StandardButton.Open:
            QDesktopServices.openUrl(QUrl.fromLocalFile(path))
