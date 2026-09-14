#!/usr/bin/env python3
"""
Add translations for licensing, trial, paywall, and IAP dialogs/tooltips.
Updates atbcmder.pot, zh_CN atbcmder.po, and zh_TW atbcmder.po.
"""
from __future__ import annotations

from pathlib import Path
from scripts.mine_translations import parse_po

REPO_ROOT = Path(__file__).parent.parent
LOCALE_DIR = REPO_ROOT / "src" / "atbcmder" / "locale"
POT_FILE = LOCALE_DIR / "atbcmder.pot"
ZH_CN_PO = LOCALE_DIR / "zh_CN" / "LC_MESSAGES" / "atbcmder.po"
ZH_TW_PO = LOCALE_DIR / "zh_TW" / "LC_MESSAGES" / "atbcmder.po"

NEW_ENTRIES_ZH_CN: dict[str, str] = {
    "Upgrade to ATBCmder Pro": "升级到 ATBCmder Pro",
    "✨ ATBCmder Pro Activated": "✨ 已激活 ATBCmder Pro",
    "🎉 Support ATBCmder Development": "🎉 支持 ATBCmder 开发",
    "You have full lifetime access to ATBCmder Pro.\nThank you for supporting ATBCmder development!": "您已拥有 ATBCmder Pro 的终身使用权限。\n感谢您对 ATBCmder 开发的支持！",
    "You are currently in your 90-day free trial period (%d days remaining).\nUnlock lifetime access now to support ongoing updates!": "您当前处于 90 天免费试用期（剩余 %d 天）。\n现在购买终身授权以支持持续开发！",
    "Your 90-day free trial has expired.\nAll features remain fully functional, but your support allows us to continue building ATBCmder!": "您的 90 天免费试用期已结束。\n所有功能仍可正常使用，您的支持将帮助我们持续改进 ATBCmder！",
    "Lifetime License — Active": "终身授权 — 已激活",
    "Licensed for all your Mac devices on the same Apple ID": "同一 Apple ID 下的所有 Mac 设备均可使用",
    "Lifetime License — One-time Purchase": "终身授权 — 一次性购买",
    "Valid for all your Mac devices on the same Apple ID": "适用于同一 Apple ID 下的所有 Mac 设备",
    "Close dialog": "关闭对话框",
    "Dismiss dialog and continue trial": "关闭对话框并继续试用",
    "Dismiss dialog": "关闭对话框",
    "Restore Purchases": "恢复购买",
    "Buy Lifetime License": "购买终身授权",
    "Purchase lifetime license via Mac App Store": "通过 Mac App Store 购买终身授权",
    "Restore previously purchased license from your Apple ID": "从您的 Apple ID 恢复先前购买的授权",
    "Operation failed. Please try again.": "操作失败，请重试。",
    "Purchase cancelled by user": "用户取消了购买",
    "Product not found": "未找到该商品",
    "Purchase failed. Please check your network connection.": "购买失败，请检查您的网络连接。",
    "An unknown error occurred": "发生未知错误",
    "StoreKit unavailable in this environment": "当前环境中 StoreKit 不可用",
    "&License & Registration...": "授权与注册(&L)...",
    "Pro": "Pro",
    "ATBCmder Pro (Lifetime License) — Click to view": "ATBCmder Pro（终身授权）— 点击查看",
    "Trial: %d days": "试用期：%d 天",
    "Trial Period — Click to buy or manage license": "试用期 — 点击购买或管理授权",
    "Trial Expired - Buy Pro": "试用已过期 - 购买 Pro",
    "Trial Expired — Click to buy license": "试用期已过期 — 点击购买授权",
    "License: ATBCmder Pro (Lifetime)": "授权：ATBCmder Pro（终身）",
    "License: Trial (%d days remaining)": "授权：试用期（剩余 %d 天）",
    "License: Trial Expired": "授权：试用已过期",
    "License: Unregistered": "授权：未注册",
    "Buy Pro...": "购买 Pro...",
    "Click to upgrade or manage ATBCmder Pro license": "点击升级或管理 ATBCmder Pro 授权",
    "Current license status": "当前授权状态",
}

NEW_ENTRIES_ZH_TW: dict[str, str] = {
    "Upgrade to ATBCmder Pro": "升級到 ATBCmder Pro",
    "✨ ATBCmder Pro Activated": "✨ 已啟用 ATBCmder Pro",
    "🎉 Support ATBCmder Development": "🎉 支持 ATBCmder 開發",
    "You have full lifetime access to ATBCmder Pro.\nThank you for supporting ATBCmder development!": "您已擁有 ATBCmder Pro 的終身使用權限。\n感謝您對 ATBCmder 開發的支持！",
    "You are currently in your 90-day free trial period (%d days remaining).\nUnlock lifetime access now to support ongoing updates!": "您目前處於 90 天免費試用期（剩餘 %d 天）。\n現在購買終身授權以支持持續開發！",
    "Your 90-day free trial has expired.\nAll features remain fully functional, but your support allows us to continue building ATBCmder!": "您的 90 天免費試用期已結束。\n所有功能仍可正常使用，您的支持將幫助我們持續改進 ATBCmder！",
    "Lifetime License — Active": "終身授權 — 已啟用",
    "Licensed for all your Mac devices on the same Apple ID": "同一 Apple ID 下的所有 Mac 裝置均可使用",
    "Lifetime License — One-time Purchase": "終身授權 — 一次性購買",
    "Valid for all your Mac devices on the same Apple ID": "適用於同一 Apple ID 下的所有 Mac 裝置",
    "Close dialog": "關閉對話方塊",
    "Dismiss dialog and continue trial": "關閉對話方塊並繼續試用",
    "Dismiss dialog": "關閉對話方塊",
    "Restore Purchases": "回復購買",
    "Buy Lifetime License": "購買終身授權",
    "Purchase lifetime license via Mac App Store": "透過 Mac App Store 購買終身授權",
    "Restore previously purchased license from your Apple ID": "從您的 Apple ID 回復先前購買的授權",
    "Operation failed. Please try again.": "操作失敗，請重試。",
    "Purchase cancelled by user": "使用者取消了購買",
    "Product not found": "找不到該商品",
    "Purchase failed. Please check your network connection.": "購買失敗，請檢查您的網路連線。",
    "An unknown error occurred": "發生未知錯誤",
    "StoreKit unavailable in this environment": "目前環境中 StoreKit 不可用",
    "&License & Registration...": "授權與註冊(&L)...",
    "Pro": "Pro",
    "ATBCmder Pro (Lifetime License) — Click to view": "ATBCmder Pro（終身授權）— 點擊查看",
    "Trial: %d days": "試用期：%d 天",
    "Trial Period — Click to buy or manage license": "試用期 — 點擊購買或管理授權",
    "Trial Expired - Buy Pro": "試用已過期 - 購買 Pro",
    "Trial Expired — Click to buy license": "試用期已過期 — 點擊購買授權",
    "License: ATBCmder Pro (Lifetime)": "授權：ATBCmder Pro（終身）",
    "License: Trial (%d days remaining)": "授權：試用期（剩餘 %d 天）",
    "License: Trial Expired": "授權：試用已過期",
    "License: Unregistered": "授權：未註冊",
    "Buy Pro...": "購買 Pro...",
    "Click to upgrade or manage ATBCmder Pro license": "點擊升級或管理 ATBCmder Pro 授權",
    "Current license status": "目前授權狀態",
}


def format_entry(msgid: str, msgstr: str = "") -> str:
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
