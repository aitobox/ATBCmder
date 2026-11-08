#!/usr/bin/env python3
"""Add issue #180 tab-locking strings to the .pot and all locales, then recompile .mo files."""
from __future__ import annotations

from pathlib import Path

from scripts.compile_mo import compile_po_to_mo
import scripts.update_issue125_i18n as base

REF = "#: src/atbcmder/ui/file_panel.py"

IDS = [
    "Unlock tab",
    "Lock this tab",
    "Locked, but directory changes allowed",
    "This tab is locked; directory changes are disabled.",
]

TRANSLATIONS: dict[str, list[str]] = {
    "ar": ["إلغاء قفل اللسان", "قفل هذا اللسان", "مقفل، مع السماح بتغيير المجلد", "هذا اللسان مقفل؛ تغيير المجلد غير مسموح."],
    "be": ["Разблакіраваць укладку", "Заблакіраваць гэту ўкладку", "Заблакіравана, але змена каталога дазволена", "Укладка заблакіравана: змяняць каталог нельга."],
    "bg": ["Отключване на раздела", "Заключване на този раздел", "Заключен, но смяната на папката е разрешена", "Разделът е заключен; смяната на папката е забранена."],
    "ca": ["Desbloca la pestanya", "Bloca aquesta pestanya", "Blocada, però es permet canviar de carpeta", "Aquesta pestanya està blocada; no es pot canviar de carpeta."],
    "cs": ["Odemknout kartu", "Zamknout tuto kartu", "Zamčená, ale se změnou složky", "Tato karta je zamčená; změna složky není povolena."],
    "da": ["Lås fanen op", "Lås denne fane", "Låst, men mappeskift tilladt", "Fanen er låst; mappeskift er slået fra."],
    "de": ["Tab entsperren", "Diesen Tab sperren", "Gesperrt, Verzeichniswechsel erlaubt", "Dieser Tab ist gesperrt; Verzeichniswechsel sind nicht möglich."],
    "el": ["Ξεκλείδωμα καρτέλας", "Κλείδωμα αυτής της καρτέλας", "Κλειδωμένη, αλλά επιτρέπεται η αλλαγή φακέλου", "Η καρτέλα είναι κλειδωμένη· η αλλαγή φακέλου δεν επιτρέπεται."],
    "es": ["Desbloquear pestaña", "Bloquear esta pestaña", "Bloqueada, pero se permite cambiar de carpeta", "Esta pestaña está bloqueada; no se puede cambiar de carpeta."],
    "fr": ["Déverrouiller l'onglet", "Verrouiller cet onglet", "Verrouillé, mais changement de dossier autorisé", "Cet onglet est verrouillé ; impossible de changer de dossier."],
    "hr": ["Otključaj karticu", "Zaključaj ovu karticu", "Zaključana, ali je promjena mape dopuštena", "Kartica je zaključana; promjena mape nije dopuštena."],
    "hu": ["Fül feloldása", "Fül zárolása", "Zárolt, de a mappaváltás engedélyezett", "A fül zárolva van; a mappaváltás le van tiltva."],
    "it": ["Sblocca scheda", "Blocca questa scheda", "Bloccata, ma con cambio cartella consentito", "Questa scheda è bloccata; non è possibile cambiare cartella."],
    "ja": ["タブのロックを解除", "このタブをロック", "ロック (フォルダー移動は可能)", "このタブはロックされているため、フォルダーを移動できません。"],
    "ko": ["탭 잠금 해제", "이 탭 잠그기", "잠금 (폴더 이동 허용)", "이 탭은 잠겨 있어 폴더를 이동할 수 없습니다."],
    "nb": ["Lås opp fanen", "Lås denne fanen", "Låst, men mappebytte tillatt", "Fanen er låst; mappebytte er slått av."],
    "nl": ["Tabblad ontgrendelen", "Dit tabblad vergrendelen", "Vergrendeld, maar van map wisselen toegestaan", "Dit tabblad is vergrendeld; van map wisselen is uitgeschakeld."],
    "nn": ["Lås opp fana", "Lås denne fana", "Låst, men mappebyte er tillate", "Fana er låst; mappebyte er slått av."],
    "pl": ["Odblokuj kartę", "Zablokuj tę kartę", "Zablokowana, ale ze zmianą folderu", "Ta karta jest zablokowana; zmiana folderu jest wyłączona."],
    "pt": ["Desbloquear separador", "Bloquear este separador", "Bloqueado, mas permite mudar de pasta", "Este separador está bloqueado; não é possível mudar de pasta."],
    "pt_BR": ["Desbloquear aba", "Bloquear esta aba", "Bloqueada, mas permite trocar de pasta", "Esta aba está bloqueada; não é possível trocar de pasta."],
    "ro": ["Deblochează fila", "Blochează această filă", "Blocată, dar cu schimbarea dosarului permisă", "Această filă este blocată; schimbarea dosarului este dezactivată."],
    "ru": ["Разблокировать вкладку", "Заблокировать эту вкладку", "Заблокирована, но смена каталога разрешена", "Вкладка заблокирована: менять каталог нельзя."],
    "sk": ["Odomknúť kartu", "Zamknúť túto kartu", "Zamknutá, ale so zmenou priečinka", "Táto karta je zamknutá; zmena priečinka nie je povolená."],
    "sl": ["Odkleni zavihek", "Zakleni ta zavihek", "Zaklenjen, vendar je menjava mape dovoljena", "Zavihek je zaklenjen; menjava mape ni dovoljena."],
    "sr": ["Откључај картицу", "Закључај ову картицу", "Закључана, али је промена фасцикле дозвољена", "Картица је закључана; промена фасцикле није дозвољена."],
    "sr@latin": ["Otključaj karticu", "Zaključaj ovu karticu", "Zaključana, ali je promena fascikle dozvoljena", "Kartica je zaključana; promena fascikle nije dozvoljena."],
    "tr": ["Sekmenin kilidini aç", "Bu sekmeyi kilitle", "Kilitli, ancak klasör değiştirilebilir", "Bu sekme kilitli; klasör değiştirilemez."],
    "uk": ["Розблокувати вкладку", "Заблокувати цю вкладку", "Заблоковано, але зміна теки дозволена", "Вкладку заблоковано: змінювати теку не можна."],
    "zh_CN": ["解锁此标签", "锁定此标签", "锁定此标签(可更改文件夹)", "此标签已锁定，无法切换文件夹。"],
    "zh_TW": ["解除鎖定此分頁", "鎖定此分頁", "鎖定此分頁(可變更資料夾)", "此分頁已鎖定，無法切換資料夾。"],
}


def main() -> None:
    base.REF = REF  # reuse the upsert helper with this issue's source reference
    locale_dir = Path("src/atbcmder/locale")
    for lang, strs in TRANSLATIONS.items():
        assert len(strs) == len(IDS), lang
    print(f"[pot     ] added {base._upsert(locale_dir / 'atbcmder.pot', [(i, '') for i in IDS])}")
    for lang, strs in sorted(TRANSLATIONS.items()):
        po_path = locale_dir / lang / "LC_MESSAGES" / "atbcmder.po"
        if not po_path.exists():
            print(f"[{lang:8}] missing, skipped")
            continue
        n = base._upsert(po_path, list(zip(IDS, strs)))
        count = compile_po_to_mo(po_path, po_path.with_suffix(".mo"))
        print(f"[{lang:8}] updated {n}, compiled {count}")


if __name__ == "__main__":
    main()
