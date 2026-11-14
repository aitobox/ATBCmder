#!/usr/bin/env python3
"""Issue #206: translate msgids missing from de / zh_CN / zh_TW and the untranslated identical de entries.

Run after ``scripts.sync_catalogs`` (which appends the missing msgids as empty entries)::

    PYTHONPATH=src:. conda run -n ATBCmder python -m scripts.update_issue206_i18n
"""
from __future__ import annotations

from scripts.mine_translations import parse_po
from scripts.sync_catalogs import LOCALE_DIR, POT_PATH, sync_catalog

# Strings missing from every catalog.
_COMMON_IDS = [
    " / %d items",
    "%d selected",
    "'%s' already exists. Overwrite it?",
    "Cleaned",
    "Cleanup failed",
    "Cleanup incomplete (%1 failed). Scan again before retrying.",
    "Downloading Remote File",
    "Encoding:",
    "Overwrite File",
    "Show all files",
    "Show custom files (by mask)",
    "The output file must not be one of the split parts: %s",
    "Uploading Remote File",
]

ZH_CN = dict(zip(_COMMON_IDS, [
    " / 共 %d 项",
    "已选 %d 项",
    "“%s”已存在，要覆盖吗？",
    "已清理",
    "清理失败",
    "清理未完成（%1 项失败）。请重新扫描后再试。",
    "正在下载远程文件",
    "编码：",
    "覆盖文件",
    "显示所有文件",
    "显示自定义文件（按掩码）",
    "输出文件不能是拆分片段之一：%s",
    "正在上传远程文件",
]))

ZH_TW = dict(zip(_COMMON_IDS, [
    " / 共 %d 項",
    "已選 %d 項",
    "「%s」已存在，要覆蓋嗎？",
    "已清理",
    "清理失敗",
    "清理未完成（%1 項失敗）。請重新掃描後再試。",
    "正在下載遠端檔案",
    "編碼：",
    "覆蓋檔案",
    "顯示所有檔案",
    "顯示自訂檔案（依遮罩）",
    "輸出檔案不能是分割片段之一：%s",
    "正在上傳遠端檔案",
]))

DE = dict(zip(_COMMON_IDS, [
    " / %d Elemente",
    "%d ausgewählt",
    "„%s“ ist bereits vorhanden. Überschreiben?",
    "Bereinigt",
    "Bereinigung fehlgeschlagen",
    "Bereinigung unvollständig (%1 fehlgeschlagen). Bitte vor einem neuen Versuch erneut scannen.",
    "Remote-Datei wird heruntergeladen",
    "Kodierung:",
    "Datei überschreiben",
    "Alle Dateien anzeigen",
    "Benutzerdefinierte Dateien anzeigen (nach Maske)",
    "Die Ausgabedatei darf keiner der geteilten Teile sein: %s",
    "Remote-Datei wird hochgeladen",
]))

# Editor toolbar labels and tooltips (src/atbcmder/ui/editor/window.py), both shortcut styles.
for _mac, _pc, _de in [
    ("Save (⌘S)", "Save (Ctrl+S)", "Speichern ({})"),
    ("Save file (⌘S)", "Save file (Ctrl+S)", "Datei speichern ({})"),
    ("Save As (⇧⌘S)", "Save As (Ctrl+Shift+S)", "Speichern unter ({})"),
    ("Save file as (⇧⌘S)", "Save file as (Ctrl+Shift+S)", "Datei speichern unter ({})"),
    ("Reload (⌘R)", "Reload (Ctrl+R)", "Neu laden ({})"),
    ("Reload / revert from disk (⌘R)", "Reload / revert from disk (Ctrl+R)",
     "Neu laden / von Datenträger wiederherstellen ({})"),
    ("Undo (⌘Z)", "Undo (Ctrl+Z)", "Rückgängig ({})"),
    ("Undo last edit (⌘Z)", "Undo last edit (Ctrl+Z)", "Letzte Änderung rückgängig machen ({})"),
    ("Redo (⇧⌘Z)", "Redo (Ctrl+Y)", "Wiederholen ({})"),
    ("Redo last edit (⇧⌘Z)", "Redo last edit (Ctrl+Y)", "Letzte Änderung wiederholen ({})"),
    ("Find (⌘F)", "Find (Ctrl+F)", "Suchen ({})"),
    ("Find text (⌘F)", "Find text (Ctrl+F)", "Text suchen ({})"),
    ("Replace (⌥⌘F)", "Replace (Ctrl+H)", "Ersetzen ({})"),
    ("Find and replace text (⌥⌘F)", "Find and replace text (Ctrl+H)", "Text suchen und ersetzen ({})"),
    ("Zoom In (⌘+)", "Zoom In (Ctrl++)", "Vergrößern ({})"),
    ("Increase font size (⌘+)", "Increase font size (Ctrl++)", "Schrift vergrößern ({})"),
    ("Zoom Out (⌘-)", "Zoom Out (Ctrl+-)", "Verkleinern ({})"),
    ("Decrease font size (⌘-)", "Decrease font size (Ctrl+-)", "Schrift verkleinern ({})"),
    ("Reset Zoom (⌘0)", "Reset Zoom (Ctrl+0)", "Zoom zurücksetzen ({})"),
    ("Reset font size to default (⌘0)", "Reset font size to default (Ctrl+0)",
     "Schriftgröße auf Standard zurücksetzen ({})"),
]:
    for _src in (_mac, _pc):
        _keys = _src[_src.rindex("(") + 1:-1]
        # Keep the shortcut verbatim: enhance_tooltip_with_dual_shortcuts() only
        # recognises English modifier names when expanding tooltips.
        DE[_src] = _de.format(_keys)

# Identical de entries that were genuinely untranslated English. The other identical
# entries are command identifiers, units, product names or words German shares with English
# ("Tools" / "&Tools" stay as upstream Double Commander German has them; see test_tools_menu_i18n).
DE.update({
    "Log": "Protokoll",
    "Mark": "Markieren",
    "Top": "Oben",
    "Tooltip": "Kurzinfo",
    "Mount Point": "Einhängepunkt",
    "Timeout:": "Zeitlimit:",
    "N/A": "k. A.",
    "ETA: N/A": "Restzeit: k. A.",
    "GPU: N/A": "GPU: k. A.",
    "Hashing: %s": "Prüfsumme wird berechnet: %s",
    "Tail (F5)": "Dateiende verfolgen (F5)",
    "F7 Mkdir": "F7 Neuer Ordner",
    "Path to private key (~/.ssh/id_rsa, optional)": "Pfad zum privaten Schlüssel (~/.ssh/id_rsa, optional)",
    "⏳ Loading... (%0.1f MB)": "⏳ Wird geladen … (%0.1f MB)",
    "Offset: %.1f MB / %.1f MB": "Position: %.1f MB / %.1f MB",
})

TRANSLATIONS: dict[str, dict[str, str]] = {"de": DE, "zh_CN": ZH_CN, "zh_TW": ZH_TW}


def main() -> None:
    """Fill the translations above into their catalogs and recompile the .mo files."""
    template = parse_po(POT_PATH)
    template.pop("", None)
    for lang, mapping in TRANSLATIONS.items():
        for msgid, msgstr in mapping.items():
            for ph in ("%s", "%d", "%1", "%0.1f", "%.1f"):
                assert msgstr.count(ph) == msgid.count(ph), (lang, msgid, msgstr)
        po_path = LOCALE_DIR / lang / "LC_MESSAGES" / "atbcmder.po"
        print(f"[{lang:8}] filled {sync_catalog(po_path, template, mapping)}")


if __name__ == "__main__":
    main()
