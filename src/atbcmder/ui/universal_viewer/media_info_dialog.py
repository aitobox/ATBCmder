"""MediaInfoDialog — Structured metadata and track inspector for MediaPanel."""
from __future__ import annotations

import logging
import os
from collections.abc import Sequence
from typing import Any, Optional

from PySide6.QtCore import QLocale, QSize
from PySide6.QtGui import QColor, QFont, QGuiApplication
from PySide6.QtMultimedia import QMediaMetaData, QMediaPlayer
from PySide6.QtWidgets import (
    QDialog,
    QHBoxLayout,
    QHeaderView,
    QPushButton,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from atbcmder.core.i18n import ptr, safe_tr, tr
from atbcmder.core.image_metadata import format_file_size
from atbcmder.core.media_chapters import Chapter
from atbcmder.core.theme_metrics import insets, space
from atbcmder.ui.utils import _is_dark_mode
from .video_osd_overlay import format_time_ms

logger = logging.getLogger(__name__)

try:
    import mutagen
    MUTAGEN_AVAILABLE = True
except ImportError:
    MUTAGEN_AVAILABLE = False


def format_track_label(meta: Any, index: int, fallback_prefix: str) -> str:
    """Build a human-readable label for a ``QMediaMetaData`` audio or subtitle track."""
    parts: list[str] = []
    if meta is not None and hasattr(meta, "value"):
        try:
            title = meta.value(QMediaMetaData.Key.Title)
            if title:
                parts.append(str(title).strip())
        except (RuntimeError, TypeError, ValueError) as exc:
            logger.debug("Could not read track title metadata: %s", exc)
        try:
            lang = meta.value(QMediaMetaData.Key.Language)
            if isinstance(lang, QLocale.Language):
                if lang != QLocale.Language.AnyLanguage and lang != QLocale.Language.C:
                    lang_name = QLocale.languageToString(lang)
                    if lang_name and lang_name not in parts:
                        parts.append(lang_name)
            elif lang:
                lang_str = str(lang).strip()
                if lang_str and lang_str not in parts:
                    parts.append(lang_str)
        except (RuntimeError, TypeError, ValueError) as exc:
            logger.debug("Could not read track language metadata: %s", exc)
    if parts:
        return f"{index + 1}. {' — '.join(parts)}"
    return safe_tr("%s %d", fallback_prefix, index + 1)


def _format_bitrate(raw: Any) -> str:
    try:
        bps = int(raw)
        if bps <= 0:
            return ""
        if bps >= 1_000_000:
            return f"{bps / 1_000_000:.2f} Mbps"
        return f"{bps // 1000} kbps"
    except (TypeError, ValueError):
        return str(raw) if raw else ""


def _meta_value(meta: Any, key: QMediaMetaData.Key) -> Any:
    if meta is None or not hasattr(meta, "value"):
        return None
    try:
        return meta.value(key)
    except Exception:  # unsupported QMediaMetaData key on this backend; treat as absent
        return None


def _meta_string(meta: Any, key: QMediaMetaData.Key) -> str:
    if meta is None:
        return ""
    try:
        if hasattr(meta, "stringValue"):
            s = str(meta.stringValue(key) or "").strip()
            if s:
                return s
    except (RuntimeError, TypeError, ValueError) as exc:
        logger.debug("stringValue failed for key %s: %s", key, exc)
    val = _meta_value(meta, key)
    return str(val).strip() if val is not None else ""


def collect_media_info(
    filepath: str,
    player: Optional[QMediaPlayer] = None,
    external_subtitles: Optional[list[str]] = None,
    *,
    hardware: Optional[bool] = None,
    chapters: Sequence[Chapter] = (),
) -> list[tuple[str, list[tuple[str, str]]]]:
    """Collect categorized media metadata from file stats, ``QMediaPlayer``, and ``mutagen``."""
    sections: list[tuple[str, list[tuple[str, str]]]] = []

    meta = player.metaData() if player is not None else None

    # 1. File section
    file_rows: list[tuple[str, str]] = []
    if filepath:
        file_rows.append((tr("File Name"), os.path.basename(filepath)))
        file_rows.append((tr("Path"), filepath))
        try:
            file_rows.append((tr("File Size"), format_file_size(os.path.getsize(filepath))))
        except OSError:  # file disappeared or inaccessible; omit file size row
            pass
    fmt = _meta_string(meta, QMediaMetaData.Key.FileFormat)
    if not fmt and filepath:
        fmt = os.path.splitext(filepath)[1].lstrip(".").upper()
    if fmt:
        file_rows.append((tr("Container / Format"), fmt))

    dur_ms = 0
    if player is not None:
        try:
            dur_ms = int(player.duration())
        except Exception:
            dur_ms = 0
    if dur_ms <= 0:
        raw_dur = _meta_value(meta, QMediaMetaData.Key.Duration)
        try:
            dur_ms = int(raw_dur) if raw_dur else 0
        except (TypeError, ValueError):
            dur_ms = 0
    if dur_ms > 0:
        file_rows.append((tr("Duration"), format_time_ms(dur_ms)))

    for key, label in (
        (QMediaMetaData.Key.Title, tr("Title")),
        (QMediaMetaData.Key.ContributingArtist, tr("Artist")),
        (QMediaMetaData.Key.AlbumTitle, tr("Album")),
        (QMediaMetaData.Key.Date, tr("Date")),
    ):
        val = _meta_string(meta, key)
        if val:
            file_rows.append((label, val))

    if file_rows:
        sections.append((tr("General"), file_rows))

    # 2. Video section
    video_rows: list[tuple[str, str]] = []
    v_codec = _meta_string(meta, QMediaMetaData.Key.VideoCodec)
    if v_codec:
        video_rows.append((tr("Video Codec"), v_codec))
    res = _meta_value(meta, QMediaMetaData.Key.Resolution)
    if isinstance(res, QSize) and res.width() > 0 and res.height() > 0:
        video_rows.append((tr("Resolution"), f"{res.width()} × {res.height()}"))
    elif res:
        video_rows.append((tr("Resolution"), str(res)))
    fps = _meta_value(meta, QMediaMetaData.Key.VideoFrameRate)
    try:
        fps_f = float(fps) if fps is not None else 0.0
    except (TypeError, ValueError):
        fps_f = 0.0
    if fps_f > 0:
        video_rows.append((tr("Frame Rate"), f"{fps_f:.3f}".rstrip("0").rstrip(".") + " fps"))
    v_br = _format_bitrate(_meta_value(meta, QMediaMetaData.Key.VideoBitRate))
    if v_br:
        video_rows.append((tr("Video Bitrate"), v_br))
    hdr = _meta_value(meta, QMediaMetaData.Key.HasHdrContent)
    if hdr is True:
        video_rows.append((tr("HDR"), tr("Yes")))
    if hardware is not None:
        video_rows.append((tr("Hardware Decoding"), tr("Yes") if hardware else tr("No")))
    if video_rows:
        sections.append((tr("Video"), video_rows))

    # 3. Audio section (QMediaMetaData + optional mutagen enrichment)
    audio_rows: list[tuple[str, str]] = []
    a_codec = _meta_string(meta, QMediaMetaData.Key.AudioCodec)
    if a_codec:
        audio_rows.append((tr("Audio Codec"), a_codec))
    a_br = _format_bitrate(_meta_value(meta, QMediaMetaData.Key.AudioBitRate))

    sample_rate_str = ""
    channels_str = ""
    if MUTAGEN_AVAILABLE and filepath and os.path.isfile(filepath):
        try:
            mf = mutagen.File(filepath)
            if mf is not None and getattr(mf, "info", None) is not None:
                info = mf.info
                if not a_br:
                    br = getattr(info, "bitrate", 0)
                    if br and br > 0:
                        a_br = _format_bitrate(br)
                sr = getattr(info, "sample_rate", 0)
                if sr and sr > 0:
                    sample_rate_str = f"{sr:,} Hz"
                ch = getattr(info, "channels", 0)
                if ch == 1:
                    channels_str = tr("Mono (1)")
                elif ch == 2:
                    channels_str = tr("Stereo (2)")
                elif ch > 2:
                    channels_str = f"{ch}"
        except Exception as exc:  # optional mutagen enrichment failed; continue with Qt metadata
            logger.debug("mutagen info probe failed for %s: %s", filepath, exc)

    if a_br:
        audio_rows.append((tr("Audio Bitrate"), a_br))
    if sample_rate_str:
        audio_rows.append((tr("Sample Rate"), sample_rate_str))
    if channels_str:
        audio_rows.append((tr("Channels"), channels_str))
    if audio_rows:
        sections.append((tr("Audio"), audio_rows))

    # 4. Tracks section
    track_rows: list[tuple[str, str]] = []
    if player is not None:
        try:
            audio_tracks = list(player.audioTracks())
        except Exception:
            audio_tracks = []
        active_audio = -1
        try:
            active_audio = int(player.activeAudioTrack())
        except (RuntimeError, TypeError, ValueError) as exc:
            logger.debug("Could not query active audio track: %s", exc)
        for idx, tmeta in enumerate(audio_tracks):
            lbl = format_track_label(tmeta, idx, tr("Audio Track"))
            if idx == active_audio:
                lbl = f"{lbl} ({ptr('media_track', 'Active')})"
            track_rows.append((safe_tr("Audio #%d", idx + 1), lbl))

        try:
            sub_tracks = list(player.subtitleTracks())
        except Exception:
            sub_tracks = []
        active_sub = -1
        try:
            active_sub = int(player.activeSubtitleTrack())
        except (RuntimeError, TypeError, ValueError) as exc:
            logger.debug("Could not query active subtitle track: %s", exc)
        for idx, tmeta in enumerate(sub_tracks):
            lbl = format_track_label(tmeta, idx, tr("Subtitle Track"))
            if idx == active_sub:
                lbl = f"{lbl} ({ptr('media_track', 'Active')})"
            track_rows.append((safe_tr("Subtitle #%d", idx + 1), lbl))

    for idx, sub_path in enumerate(external_subtitles or ()):
        track_rows.append((safe_tr("External Subtitle #%d", idx + 1), os.path.basename(sub_path)))

    if track_rows:
        sections.append((tr("Tracks"), track_rows))
    if chapters:
        sections.append((tr("Chapters"), [
            (format_time_ms(chapter.start_ms), chapter.title) for chapter in chapters]))

    return sections


def playback_facts(
    player: QMediaPlayer, *, is_video: bool, hardware: Optional[bool], subtitle: str) -> tuple[str, str]:
    """Codecs, bit rates and tracks that are playing: in one short line, and explained line by line."""
    meta = player.metaData()
    short: list[str] = []
    lines: list[str] = []

    def add(label: str, value: str, brief: str = "") -> None:
        if value:
            short.append(brief or value)
            lines.append(f"{label}: {value}")

    if is_video:
        codec = _meta_string(meta, QMediaMetaData.Key.VideoCodec)
        add(tr("Video Codec"), codec, codec + {True: " (HW)", False: " (SW)"}.get(hardware, ""))
        if codec and hardware is not None:
            lines.append(f"{tr('Hardware Decoding')}: {tr('Yes') if hardware else tr('No')}")
    add(tr("Audio Codec"), _meta_string(meta, QMediaMetaData.Key.AudioCodec))
    add(tr("Audio Bitrate"), _format_bitrate(_meta_value(meta, QMediaMetaData.Key.AudioBitRate)))
    tracks, active = player.audioTracks(), player.activeAudioTrack()
    if len(tracks) > 1 and 0 <= active < len(tracks):
        add(tr("Audio Track"), format_track_label(tracks[active], active, tr("Audio Track")))
    add(tr("Subtitle Track"), subtitle, subtitle if len(subtitle) <= 24 else subtitle[:23] + "…")
    return "  •  ".join(short), "\n".join(lines)


class MediaInfoDialog(QDialog):
    """Modal dialog showing detailed technical metadata and track listing for a media file."""

    def __init__(
        self,
        sections: list[tuple[str, list[tuple[str, str]]]],
        parent: Optional[QWidget] = None,
    ) -> None:
        super().__init__(parent)
        self._sections = sections
        self.setWindowTitle(tr("Media Information"))
        self.resize(520, 480)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(*insets("md"))
        layout.setSpacing(space("sm"))

        self.table = QTableWidget(self)
        self.table.setColumnCount(2)
        self.table.setHorizontalHeaderLabels([tr("Property"), tr("Value")])
        self.table.verticalHeader().setVisible(False)
        self.table.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeMode.ResizeToContents)
        self.table.horizontalHeader().setSectionResizeMode(1, QHeaderView.ResizeMode.Stretch)
        self.table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self.table.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        layout.addWidget(self.table, 1)

        btn_row = QHBoxLayout()
        self.btn_copy = QPushButton(tr("Copy All"), self)
        self.btn_copy.clicked.connect(self._copy_all)
        self.btn_close = QPushButton(tr("Close"), self)
        self.btn_close.clicked.connect(self.accept)
        btn_row.addWidget(self.btn_copy)
        btn_row.addStretch()
        btn_row.addWidget(self.btn_close)
        layout.addLayout(btn_row)

        self._populate()

    def _populate(self) -> None:
        self.table.setRowCount(0)
        dark = _is_dark_mode()
        sec_bg = QColor("#2C2C2E") if dark else QColor("#E5E5EA")
        sec_fg = QColor("#F5F5F7") if dark else QColor("#1C1C1E")
        bold = QFont()
        bold.setBold(True)

        row = 0
        for sec_title, rows in self._sections:
            self.table.insertRow(row)
            hdr = QTableWidgetItem(sec_title)
            hdr.setFont(bold)
            hdr.setBackground(sec_bg)
            hdr.setForeground(sec_fg)
            blank = QTableWidgetItem("")
            blank.setBackground(sec_bg)
            self.table.setItem(row, 0, hdr)
            self.table.setItem(row, 1, blank)
            self.table.setSpan(row, 0, 1, 2)
            row += 1

            for key, val in rows:
                self.table.insertRow(row)
                self.table.setItem(row, 0, QTableWidgetItem(key))
                val_item = QTableWidgetItem(val)
                val_item.setToolTip(val)
                self.table.setItem(row, 1, val_item)
                row += 1

    def _copy_all(self) -> None:
        lines: list[str] = []
        for sec_title, rows in self._sections:
            lines.append(f"[{sec_title}]")
            for k, v in rows:
                lines.append(f"{k}: {v}")
            lines.append("")
        cb = QGuiApplication.clipboard()
        if cb is not None:
            cb.setText("\n".join(lines).strip())
