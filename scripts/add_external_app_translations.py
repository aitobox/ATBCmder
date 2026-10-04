#!/usr/bin/env python3
"""
Add translations for External App Fallback and File Associations dialogs/settings.
Updates atbcmder.pot, zh_CN atbcmder.po, and zh_TW atbcmder.po.
"""
from __future__ import annotations

from pathlib import Path
from scripts.mine_translations import parse_po, render_po, PoEntry

REPO_ROOT = Path(__file__).parent.parent
LOCALE_DIR = REPO_ROOT / "src" / "atbcmder" / "locale"
POT_FILE = LOCALE_DIR / "atbcmder.pot"
ZH_CN_PO = LOCALE_DIR / "zh_CN" / "LC_MESSAGES" / "atbcmder.po"
ZH_TW_PO = LOCALE_DIR / "zh_TW" / "LC_MESSAGES" / "atbcmder.po"

NEW_ENTRIES_ZH_CN: dict[str, str] = {
    "Edit — No Built-in Editor": "编辑 — 无内置编辑器",
    "View — No Built-in Viewer": "查看 — 无内置查看器",
    'No built-in handler for "%s" files.\n\nFound external application:': '没有适用于 "%s" 文件的内置程序。\n\n找到外部应用程序：',
    'Always use %s for "%s" files': '总是使用 %s 打开 "%s" 文件',
    "Remember this choice so that next time, the file opens directly in %s.": "记住此选择，下次直接使用 %s 打开该文件。",
    "Edit with %s": "使用 %s 编辑",
    "View with %s": "使用 %s 查看",
    "Open with %s": "使用 %s 打开",
    "Open with <b>%s</b>?": "是否使用 <b>%s</b> 打开？",
    "Browse…": "浏览…",
    "Choose a different application": "选择其他应用程序",
    "Open in Hex Mode": "以十六进制模式打开",
    "Open with built-in hex viewer": "使用内置十六进制查看器打开",
    "Open in Text Mode": "以文本模式打开",
    "Open with built-in text viewer": "使用内置文本查看器打开",
    "Open with built-in text editor": "使用内置文本编辑器打开",
    "(no extension)": "(无扩展名)",
    "Edit — No Handler Found": "编辑 — 未找到可用程序",
    "View — No Handler Found": "查看 — 未找到可用程序",
    'No built-in handler or external application found for "%s" files.\n\nYou can choose an application to open it, or use hex mode to inspect the raw binary content.': '未找到适用于 "%s" 文件的内置处理程序或外部应用程序。\n\n您可以自行选择应用程序打开，或使用十六进制模式查看原始二进制内容。',
    "Choose an application to open this file": "选择打开此文件的应用程序",
    "Change…": "更改…",
    "Launch Failed": "启动失败",
    "Failed to launch %s. The application may have been moved or deleted.": "无法启动 %s。该应用程序可能已被移动或删除。",
    "File Associations": "文件关联",
    "Add File Association": "添加文件关联",
    "Edit File Association": "编辑文件关联",
    "Pattern:": "匹配规则:",
    "Mode:": "模式:",
    "Both": "两者",
    "Use internal command": "使用内置命令",
    "Application:": "应用程序:",
    "Path:": "路径:",
    "Parameters:": "参数:",
    "Command:": "命令:",
    "Select Application": "选择应用程序",
    "Applications (*.app);;All Files (*)": "应用程序 (*.app);;所有文件 (*)",
    "Executables (*.exe);;All Files (*)": "可执行文件 (*.exe);;所有文件 (*)",
    "All Files (*)": "所有文件 (*)",
    "e.g. *.ext": "例如 *.ext",
    "Pattern": "规则",
    "Mode": "模式",
    "Application": "应用程序",
    "Command": "命令",
    "Add…": "添加…",
    "Edit…": "编辑…",
    "Delete": "删除",
    "Reset Defaults": "恢复默认",
    "%f = full path, %d = directory, %n = name without ext, %e = extension": "%f = 完整路径, %d = 目录, %n = 无扩展名文件名, %e = 扩展名",
    "(internal)": "(内置)",
    "External": "外部程序",
    "Confirm Delete": "确认删除",
    "Are you sure you want to delete the selected associations?": "您确定要删除选中的文件关联吗？",
    "Confirm Reset": "确认重置",
    "Are you sure you want to restore factory default file associations?": "您确定要恢复出厂默认的文件关联吗？",
}

NEW_ENTRIES_ZH_TW: dict[str, str] = {
    "Edit — No Built-in Editor": "編輯 — 無內建編輯器",
    "View — No Built-in Viewer": "檢視 — 無內建檢視器",
    'No built-in handler for "%s" files.\n\nFound external application:': '沒有適用於 "%s" 檔案的內建程式。\n\n找到外部應用程式：',
    'Always use %s for "%s" files': '一律使用 %s 開啟 "%s" 檔案',
    "Remember this choice so that next time, the file opens directly in %s.": "記住此選擇，下次直接使用 %s 開啟該檔案。",
    "Edit with %s": "使用 %s 編輯",
    "View with %s": "使用 %s 檢視",
    "Open with %s": "使用 %s 開啟",
    "Open with <b>%s</b>?": "是否使用 <b>%s</b> 開啟？",
    "Browse…": "瀏覽…",
    "Choose a different application": "選擇其他應用程式",
    "Open in Hex Mode": "以十六進位模式開啟",
    "Open with built-in hex viewer": "使用內建十六進位檢視器開啟",
    "Open in Text Mode": "以文字模式開啟",
    "Open with built-in text viewer": "使用內建文字檢視器開啟",
    "Open with built-in text editor": "使用內建文字編輯器開啟",
    "(no extension)": "(無副檔名)",
    "Edit — No Handler Found": "編輯 — 找不到可用程式",
    "View — No Handler Found": "檢視 — 找不到可用程式",
    'No built-in handler or external application found for "%s" files.\n\nYou can choose an application to open it, or use hex mode to inspect the raw binary content.': '找不到適用於 "%s" 檔案的內建處理程式或外部應用程式。\n\n您可以自行選擇應用程式開啟，或使用十六進位模式檢視原始二進位內容。',
    "Choose an application to open this file": "選擇開啟此檔案的應用程式",
    "Change…": "變更…",
    "Launch Failed": "啟動失敗",
    "Failed to launch %s. The application may have been moved or deleted.": "無法啟動 %s。該應用程式可能已被移動或刪除。",
    "File Associations": "檔案關聯",
    "Add File Association": "新增檔案關聯",
    "Edit File Association": "編輯檔案關聯",
    "Pattern:": "比對規則:",
    "Mode:": "模式:",
    "Both": "兩者",
    "Use internal command": "使用內建指令",
    "Application:": "應用程式:",
    "Path:": "路徑:",
    "Parameters:": "參數:",
    "Command:": "指令:",
    "Select Application": "選擇應用程式",
    "Applications (*.app);;All Files (*)": "應用程式 (*.app);;所有檔案 (*)",
    "Executables (*.exe);;All Files (*)": "可執行檔 (*.exe);;所有檔案 (*)",
    "All Files (*)": "所有檔案 (*)",
    "e.g. *.ext": "例如 *.ext",
    "Pattern": "規則",
    "Mode": "模式",
    "Application": "應用程式",
    "Command": "指令",
    "Add…": "新增…",
    "Edit…": "編輯…",
    "Delete": "刪除",
    "Reset Defaults": "還原預設",
    "%f = full path, %d = directory, %n = name without ext, %e = extension": "%f = 完整路徑, %d = 目錄, %n = 無副檔名檔名, %e = 副檔名",
    "(internal)": "(內建)",
    "External": "外部程式",
    "Confirm Delete": "確認刪除",
    "Are you sure you want to delete the selected associations?": "您確定要刪除選取的檔案關聯嗎？",
    "Confirm Reset": "確認重設",
    "Are you sure you want to restore factory default file associations?": "您確定要還原原廠預設的檔案關聯嗎？",
}


def update_catalog(path: Path, new_translations: dict[str, str], is_pot: bool = False) -> None:
    if not path.exists():
        print(f"Skipping non-existent {path}")
        return

    entries = parse_po(path)
    updated_count = 0
    added_count = 0

    for msgid, msgstr in new_translations.items():
        if msgid in entries:
            if not is_pot and (not entries[msgid].msgstr or entries[msgid].msgstr != msgstr):
                entries[msgid].msgstr = msgstr
                updated_count += 1
        else:
            entry = PoEntry(
                msgid=msgid,
                msgstr="" if is_pot else msgstr,
            )
            entries[msgid] = entry
            added_count += 1

    entry_list = list(entries.values())
    lang = ""
    if "zh_CN" in str(path):
        lang = "zh_CN"
    elif "zh_TW" in str(path):
        lang = "zh_TW"
    path.write_text(render_po(entry_list, language=lang), encoding="utf-8")
    print(f"Updated {path}: added {added_count}, updated {updated_count} entries.")


def main() -> None:
    # 1. Update atbcmder.pot
    pot_dict = {k: "" for k in NEW_ENTRIES_ZH_CN}
    update_catalog(POT_FILE, pot_dict, is_pot=True)

    # 2. Update zh_CN
    update_catalog(ZH_CN_PO, NEW_ENTRIES_ZH_CN, is_pot=False)

    # 3. Update zh_TW
    update_catalog(ZH_TW_PO, NEW_ENTRIES_ZH_TW, is_pot=False)


if __name__ == "__main__":
    main()
