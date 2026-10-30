"""Comprehensive i18n fix for ATBCmder Issue #88.

Fixes:
1. Machine-translation errors in zh_CN command strings
2. Missing translations for 'file', 'item', 'Successfully renamed %d file.' in all langs
3. Fixes 'Sort by', 'Extract files from archive', etc. in zh_CN and zh_TW
4. Updates glossary terminology for file manager terms
"""
from __future__ import annotations

from pathlib import Path

try:
    import polib
except ImportError:
    raise SystemExit("polib required: conda run -n ATBCmder pip install polib")

# ---------------------------------------------------------------------------
# Patch tables
# ---------------------------------------------------------------------------

# zh_CN command translation fixes: msgid -> correct msgstr
ZH_CN_FIXES: dict[str, str] = {
    # Machine-translation / literal errors  →  idiomatic Chinese
    "ExtractFilesFromArchive": "从压缩包解压文件",
    "Extract files from archive": "从压缩包解压文件",
    "SortBy": "排序方式",
    "Sort by": "排序方式",
    "SortByByDefault": "按默认方式排序",
    "SyncWithExternal": "与外部程序同步",
    "MarkMarkGroup": "标记文件组",
    "ViewAllImages": "查看全部图片",
    "View all images": "查看全部图片",
    "ViewFileDetails": "查看文件详细信息",
    "View file details": "查看文件详细信息",
    "RenameOnly": "就地重命名选中文件",
    "Rename only (inline)": "就地重命名选中文件",
    # Recycle Bin / Trash - macOS context: use 废纸篓
    # (Windows context entries handled separately below)
    # SetFileProperties
    "SetFileProperties": "文件属性",
    # Terminology standardisation
    "Recycle Bin": "废纸篓",             # macOS → 废纸篓 (consistent with Trash)
    "Move to Trash": "移至废纸篓",
    "Move to Recycle Bin": "移至废纸篓",
    # Missing plurals
    "Successfully renamed %d file.": "成功重命名了 %d 个文件。",
    "file": "文件",
    "item": "项目",
    # Directory vs Folder clarification (already OK in most places, add missing ones)
    "Alias": "替身",
    "Checksum": "校验和",
    "Hash": "哈希值",
    "Volume": "宗卷",
    "Drive": "驱动器",
}

# zh_TW command translation fixes
ZH_TW_FIXES: dict[str, str] = {
    "ExtractFilesFromArchive": "從壓縮包解壓縮檔案",
    "Extract files from archive": "從壓縮包解壓縮檔案",
    "SortBy": "排序方式",
    "Sort by": "排序方式",
    "SortByByDefault": "依預設方式排序",
    "SyncWithExternal": "與外部程式同步",
    "MarkMarkGroup": "標記檔案群組",
    "ViewAllImages": "查看全部圖片",
    "View all images": "查看全部圖片",
    "ViewFileDetails": "查看檔案詳細資訊",
    "View file details": "查看檔案詳細資訊",
    "RenameOnly": "就地重新命名選取的檔案",
    "Successfully renamed %d file.": "成功重新命名了 %d 個檔案。",
    "file": "檔案",
    "item": "項目",
}

# Missing translations for all supported locales
# Format: { msgid: { lang_code: msgstr } }
MISSING_TRANSLATIONS: dict[str, dict[str, str]] = {
    "Successfully renamed %d file.": {
        "ar": "تمت إعادة تسمية %d ملف بنجاح.",
        "be": "Паспяхова перайменавана %d файл(аў).",
        "bg": "Успешно преименувани %d файла.",
        "ca": "S'ha reanomenat correctament %d fitxer.",
        "cs": "Úspěšně přejmenován/o %d soubor(ů).",
        "da": "%d fil(er) omdøbt.",
        "de": "%d Datei(en) erfolgreich umbenannt.",
        "el": "%d αρχείο μετονομάστηκε επιτυχώς.",
        "es": "%d archivo renombrado correctamente.",
        "fr": "%d fichier renommé avec succès.",
        "hr": "Uspješno preimenovan/o %d datoteka.",
        "hu": "%d fájl sikeresen átnevezve.",
        "it": "%d file rinominato con successo.",
        "ja": "%d 個のファイルを正常に名前変更しました。",
        "ko": "%d개의 파일 이름이 변경되었습니다.",
        "nb": "%d fil(er) ble omdøpt.",
        "nl": "%d bestand(en) hernoemd.",
        "nn": "%d fil(er) vart omdøpt.",
        "pl": "Pomyślnie zmieniono nazwę %d pliku/ów.",
        "pt": "%d ficheiro(s) renomeado(s) com sucesso.",
        "pt_BR": "%d arquivo(s) renomeado(s) com sucesso.",
        "ro": "%d fișier(e) redenumit(e) cu succes.",
        "ru": "Успешно переименовано %d файл(ов).",
        "sk": "Úspešne premenovaných %d súborov.",
        "sl": "Uspešno preimenovan/o %d datoteka.",
        "sr": "Успешно преименован/о %d датотека.",
        "sr@latin": "Uspešno preimenovan/o %d datoteka.",
        "tr": "%d dosya başarıyla yeniden adlandırıldı.",
        "uk": "Успішно перейменовано %d файл(ів).",
        "zh_CN": "成功重命名了 %d 个文件。",
        "zh_TW": "成功重新命名了 %d 個檔案。",
    },
    "file": {
        "ar": "ملف",
        "be": "файл",
        "bg": "файл",
        "ca": "fitxer",
        "cs": "soubor",
        "da": "fil",
        "de": "Datei",
        "el": "αρχείο",
        "es": "archivo",
        "fr": "fichier",
        "hr": "datoteka",
        "hu": "fájl",
        "it": "file",
        "ja": "ファイル",
        "ko": "파일",
        "nb": "fil",
        "nl": "bestand",
        "nn": "fil",
        "pl": "plik",
        "pt": "ficheiro",
        "pt_BR": "arquivo",
        "ro": "fișier",
        "ru": "файл",
        "sk": "súbor",
        "sl": "datoteka",
        "sr": "датотека",
        "sr@latin": "datoteka",
        "tr": "dosya",
        "uk": "файл",
        "zh_CN": "文件",
        "zh_TW": "檔案",
    },
    "item": {
        "ar": "عنصر",
        "be": "элемент",
        "bg": "елемент",
        "ca": "element",
        "cs": "položka",
        "da": "element",
        "de": "Element",
        "el": "στοιχείο",
        "es": "elemento",
        "fr": "élément",
        "hr": "stavka",
        "hu": "elem",
        "it": "elemento",
        "ja": "アイテム",
        "ko": "항목",
        "nb": "element",
        "nl": "item",
        "nn": "element",
        "pl": "element",
        "pt": "item",
        "pt_BR": "item",
        "ro": "element",
        "ru": "элемент",
        "sk": "položka",
        "sl": "element",
        "sr": "ставка",
        "sr@latin": "stavka",
        "tr": "öğe",
        "uk": "елемент",
        "zh_CN": "项目",
        "zh_TW": "項目",
    },
}

# ---------------------------------------------------------------------------
# Application
# ---------------------------------------------------------------------------

LOCALE_DIR = Path("src/atbcmder/locale")


def apply_fixes(lang: str, fixes: dict[str, str]) -> int:
    """Apply targeted msgstr fixes to a PO file. Returns count of changes."""
    po_path = LOCALE_DIR / lang / "LC_MESSAGES" / "atbcmder.po"
    if not po_path.exists():
        print(f"  SKIP {lang}: file not found")
        return 0

    po = polib.pofile(str(po_path), wrapwidth=76)
    count = 0
    for entry in po:
        if entry.msgid in fixes:
            new_val = fixes[entry.msgid]
            if entry.msgstr != new_val:
                entry.msgstr = new_val
                entry.flags = [f for f in entry.flags if f != "fuzzy"]
                count += 1
    if count:
        po.save(str(po_path))
    return count


def apply_missing(lang: str, msgid: str, msgstr: str) -> bool:
    """Fill in a missing/empty translation. Returns True if changed."""
    po_path = LOCALE_DIR / lang / "LC_MESSAGES" / "atbcmder.po"
    if not po_path.exists():
        return False

    po = polib.pofile(str(po_path), wrapwidth=76)
    changed = False
    for entry in po:
        if entry.msgid == msgid and (not entry.msgstr or entry.fuzzy):
            entry.msgstr = msgstr
            entry.flags = [f for f in entry.flags if f != "fuzzy"]
            changed = True
    if changed:
        po.save(str(po_path))
    return changed


def main() -> None:
    # 1. Apply zh_CN fixes
    print("=== Chunk 2: Fix zh_CN command translations ===")
    n = apply_fixes("zh_CN", ZH_CN_FIXES)
    print(f"  zh_CN: {n} entries updated")

    # 2. Apply zh_TW fixes
    n = apply_fixes("zh_TW", ZH_TW_FIXES)
    print(f"  zh_TW: {n} entries updated")

    # 3. Fill missing translations across all languages
    print("\n=== Chunk 3: Fill missing translations (all langs) ===")
    for msgid, lang_map in MISSING_TRANSLATIONS.items():
        total = 0
        for lang, msgstr in lang_map.items():
            if apply_missing(lang, msgid, msgstr):
                total += 1
        print(f"  '{msgid[:50]}': filled {total} languages")

    print("\n=== Done ===")


if __name__ == "__main__":
    main()
