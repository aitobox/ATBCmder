#!/usr/bin/env python3
"""
Add translations for macOS filesystem permission onboarding and drag-to-grant panel.
Updates atbcmder.pot, zh_CN atbcmder.po, and zh_TW atbcmder.po.
"""
from __future__ import annotations

import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT / "src"))
sys.path.insert(0, str(REPO_ROOT))

from scripts.mine_translations import parse_po

LOCALE_DIR = REPO_ROOT / "src" / "atbcmder" / "locale"
POT_FILE = LOCALE_DIR / "atbcmder.pot"
ZH_CN_PO = LOCALE_DIR / "zh_CN" / "LC_MESSAGES" / "atbcmder.po"
ZH_TW_PO = LOCALE_DIR / "zh_TW" / "LC_MESSAGES" / "atbcmder.po"

NEW_ENTRIES_ZH_CN: dict[str, str] = {
    "Drag Icon to Grant Full Disk Access…": "拖拽图标以授予“完全磁盘访问权限”…",
    "Opens a floating panel with the ATBCmder icon.\nDrag the icon into the Full Disk Access list in System Settings\nto grant permission without clicking [+].": "打开带有 ATBCmder 图标的悬浮面板。\n将图标拖入“系统设置”的“完全磁盘访问权限”列表中，\n无需点击 [+] 按钮即可快速授权。",
    "Full Disk Access Granted ✓": "完全磁盘访问权限已授予 ✓",
    "<i>✓ Full Disk Access is already granted. If ATBCmder still cannot read some folders, try quitting and restarting the app.</i>": "<i>✓ 已授予完全磁盘访问权限。若 ATBCmder 仍无法读取某些文件夹，请尝试退出并重新打开应用。</i>",
    "<i>Full Disk Access is a macOS permission for protected user data. After enabling it in System Settings, <b>quit and relaunch ATBCmder</b> for the permission to take effect.</i>": "<i>“完全磁盘访问权限”是 macOS 保护用户数据的一项安全机制。在“系统设置”中开启后，<b>请退出并重新打开 ATBCmder</b> 以使权限生效。</i>",
    "Restart ATBCmder Now": "立即重启 ATBCmder",
    "<i>✓ Full Disk Access granted! Please restart ATBCmder for changes to take full effect.</i>": "<i>✓ 已授予完全磁盘访问权限！请重启 ATBCmder 以使更改生效。</i>",
    "Grant Full Disk Access": "授予完全磁盘访问权限",
    "System Settings has been opened.\n\nSteps:\n  1. In the Full Disk Access list, find ATBCmder.\n     (If it is not listed, click the [+] button and add it manually.)\n  2. Toggle the switch next to ATBCmder to ON.\n  3. Close System Settings.\n  4. Quit ATBCmder completely and relaunch it.\n\nFull Disk Access takes effect only after restarting the app.": "已为您打开“系统设置”。\n\n操作步骤：\n  1. 在“完全磁盘访问权限”列表中找到 ATBCmder。\n     （如果列表中没有，请点击 [+] 按钮手动添加。）\n  2. 将 ATBCmder 旁边的开关切换为开启。\n  3. 关闭“系统设置”。\n  4. 完全退出 ATBCmder 并重新打开它。\n\n完全磁盘访问权限仅在重启应用后生效。",
    "Drag “ATBCmder” into the list\nabove to complete authorization": "将“ATBCmder”拖入上方列表中\n即可完成授权",
    "Drag anywhere to authorize": "按住任意位置拖拽以授权",
}

NEW_ENTRIES_ZH_TW: dict[str, str] = {
    "Drag Icon to Grant Full Disk Access…": "拖曳圖示以授予「完全磁碟取用權限」…",
    "Opens a floating panel with the ATBCmder icon.\nDrag the icon into the Full Disk Access list in System Settings\nto grant permission without clicking [+].": "開啟帶有 ATBCmder 圖示的懸浮面板。\n將圖示拖入「系統設定」中的「完全磁碟取用權限」列表，\n無需點擊 [+] 按鈕即可快速授權。",
    "Full Disk Access Granted ✓": "完全磁碟取用權限已授予 ✓",
    "<i>✓ Full Disk Access is already granted. If ATBCmder still cannot read some folders, try quitting and restarting the app.</i>": "<i>✓ 已授予完全磁碟取用權限。若 ATBCmder 仍無法讀取某些資料夾，請嘗試結束並重新打開應用程式。</i>",
    "<i>Full Disk Access is a macOS permission for protected user data. After enabling it in System Settings, <b>quit and relaunch ATBCmder</b> for the permission to take effect.</i>": "<i>「完全磁碟取用權限」是 macOS 保護使用者資料的一項安全機制。在「系統設定」中開啟後，<b>請結束並重新打開 ATBCmder</b> 以使權限生效。</i>",
    "Restart ATBCmder Now": "立即重開 ATBCmder",
    "<i>✓ Full Disk Access granted! Please restart ATBCmder for changes to take full effect.</i>": "<i>✓ 已授予完全磁碟取用權限！請重開 ATBCmder 以使變更生效。</i>",
    "Grant Full Disk Access": "授予完全磁碟取用權限",
    "System Settings has been opened.\n\nSteps:\n  1. In the Full Disk Access list, find ATBCmder.\n     (If it is not listed, click the [+] button and add it manually.)\n  2. Toggle the switch next to ATBCmder to ON.\n  3. Close System Settings.\n  4. Quit ATBCmder completely and relaunch it.\n\nFull Disk Access takes effect only after restarting the app.": "已為您開啟「系統設定」。\n\n操作步驟：\n  1. 在「完全磁碟取用權限」列表中找到 ATBCmder。\n     （若列表中沒有，請點擊 [+] 按鈕手動加入。）\n  2. 將 ATBCmder 旁邊的開關切換為開啟。\n  3. 關閉「系統設定」。\n  4. 完全結束 ATBCmder 並重新打開它。\n\n完全磁碟取用權限僅在重開應用程式後生效。",
    "Drag “ATBCmder” into the list\nabove to complete authorization": "將「ATBCmder」拖入上方列表中\n即可完成授權",
    "Drag anywhere to authorize": "按住任意位置拖曳以授權",
}


def format_entry(msgid: str, msgstr: str) -> str:
    def format_val(prefix: str, val: str) -> str:
        if "\n" in val:
            lines = val.split("\n")
            parts = [f'{prefix} ""']
            for idx, line in enumerate(lines):
                suffix = "\\n" if idx < len(lines) - 1 else ""
                escaped = line.replace("\\", "\\\\").replace('"', '\\"')
                parts.append(f'"{escaped}{suffix}"')
            return "\n".join(parts)
        else:
            escaped = val.replace("\\", "\\\\").replace('"', '\\"')
            return f'{prefix} "{escaped}"'

    return f"{format_val('msgid', msgid)}\n{format_val('msgstr', msgstr)}\n\n"


def append_missing(path: Path, new_translations: dict[str, str], is_pot: bool = False) -> None:
    if not path.exists():
        print(f"Skipping non-existent {path}")
        return

    entries = parse_po(path)
    to_append = []

    for msgid, msgstr in new_translations.items():
        if msgid not in entries:
            to_append.append((msgid, "" if is_pot else msgstr))

    if to_append:
        with open(path, "a", encoding="utf-8") as f:
            for msgid, val in to_append:
                f.write(format_entry(msgid, val))
        print(f"Appended {len(to_append)} entries to {path}")
    else:
        print(f"No new entries needed for {path}")


def main() -> None:
    # 1. Update atbcmder.pot
    pot_dict = {k: "" for k in NEW_ENTRIES_ZH_CN}
    append_missing(POT_FILE, pot_dict, is_pot=True)

    # 2. Update zh_CN
    append_missing(ZH_CN_PO, NEW_ENTRIES_ZH_CN, is_pot=False)

    # 3. Update zh_TW
    append_missing(ZH_TW_PO, NEW_ENTRIES_ZH_TW, is_pot=False)


if __name__ == "__main__":
    main()
