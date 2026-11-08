#!/usr/bin/env python3
"""Add issue #187 sandbox cloud-drive strings to the .pot and all locales, then recompile .mo files."""
from __future__ import annotations

from pathlib import Path

from scripts.compile_mo import compile_po_to_mo
import scripts.update_issue125_i18n as base

REF = "#: src/atbcmder/ui/file_panel.py"

IDS = [
    "Access required",
    "Select to grant ATBCmder access to this cloud drive.",
    "Access to %s was not granted.",
]

TRANSLATIONS: dict[str, list[str]] = {
    "ar": ["يلزم منح الإذن", "اختر هذا العنصر لمنح ATBCmder إذن الوصول إلى محرك السحابة هذا.", "لم يُمنح إذن الوصول إلى %s."],
    "be": ["Патрэбны доступ", "Выберыце, каб даць ATBCmder доступ да гэтага воблачнага дыска.", "Доступ да %s не дадзены."],
    "bg": ["Изисква се достъп", "Изберете, за да дадете на ATBCmder достъп до този облачен диск.", "Достъпът до %s не беше разрешен."],
    "ca": ["Cal accés", "Seleccioneu-lo per donar a ATBCmder accés a aquesta unitat al núvol.", "No s'ha concedit l'accés a %s."],
    "cs": ["Vyžaduje přístup", "Vyberte, chcete-li aplikaci ATBCmder udělit přístup k tomuto cloudovému disku.", "Přístup k %s nebyl udělen."],
    "da": ["Adgang kræves", "Vælg for at give ATBCmder adgang til dette cloud-drev.", "Der blev ikke givet adgang til %s."],
    "de": ["Zugriff erforderlich", "Auswählen, um ATBCmder Zugriff auf dieses Cloud-Laufwerk zu gewähren.", "Der Zugriff auf %s wurde nicht gewährt."],
    "el": ["Απαιτείται πρόσβαση", "Επιλέξτε για να παραχωρήσετε στο ATBCmder πρόσβαση σε αυτόν τον δίσκο cloud.", "Δεν παραχωρήθηκε πρόσβαση στο %s."],
    "es": ["Se requiere acceso", "Selecciónelo para conceder a ATBCmder acceso a esta unidad en la nube.", "No se concedió el acceso a %s."],
    "fr": ["Accès requis", "Sélectionnez pour autoriser ATBCmder à accéder à ce lecteur cloud.", "L'accès à %s n'a pas été accordé."],
    "hr": ["Potreban je pristup", "Odaberite kako biste ATBCmderu dopustili pristup ovom pogonu u oblaku.", "Pristup za %s nije odobren."],
    "hu": ["Hozzáférés szükséges", "Válassza ki, hogy az ATBCmder hozzáférést kapjon ehhez a felhőmeghajtóhoz.", "A(z) %s elérése nem lett engedélyezve."],
    "it": ["Accesso richiesto", "Seleziona per consentire ad ATBCmder di accedere a questa unità cloud.", "L'accesso a %s non è stato concesso."],
    "ja": ["アクセス許可が必要", "選択すると、ATBCmder にこのクラウドドライブへのアクセスを許可できます。", "%s へのアクセスは許可されませんでした。"],
    "ko": ["접근 권한 필요", "선택하면 ATBCmder에 이 클라우드 드라이브에 대한 접근 권한을 부여합니다.", "%s에 대한 접근 권한이 부여되지 않았습니다."],
    "nb": ["Tilgang kreves", "Velg for å gi ATBCmder tilgang til denne skystasjonen.", "Tilgang til %s ble ikke gitt."],
    "nl": ["Toegang vereist", "Selecteer om ATBCmder toegang te geven tot deze cloudschijf.", "Toegang tot %s is niet verleend."],
    "nn": ["Tilgang krevst", "Vel for å gje ATBCmder tilgang til denne skystasjonen.", "Tilgang til %s vart ikkje gjeven."],
    "pl": ["Wymagany dostęp", "Wybierz, aby przyznać ATBCmder dostęp do tego dysku w chmurze.", "Nie przyznano dostępu do %s."],
    "pt": ["Acesso necessário", "Selecione para conceder ao ATBCmder acesso a esta unidade na nuvem.", "O acesso a %s não foi concedido."],
    "pt_BR": ["Acesso necessário", "Selecione para permitir que o ATBCmder acesse esta unidade na nuvem.", "O acesso a %s não foi concedido."],
    "ro": ["Acces necesar", "Selectați pentru a acorda ATBCmder acces la această unitate cloud.", "Accesul la %s nu a fost acordat."],
    "ru": ["Требуется доступ", "Выберите, чтобы предоставить ATBCmder доступ к этому облачному диску.", "Доступ к %s не предоставлен."],
    "sk": ["Vyžaduje sa prístup", "Vyberte, ak chcete aplikácii ATBCmder udeliť prístup k tomuto cloudovému disku.", "Prístup k %s nebol udelený."],
    "sl": ["Potreben je dostop", "Izberite, da ATBCmderju omogočite dostop do tega pogona v oblaku.", "Dostop do %s ni bil odobren."],
    "sr": ["Потребан је приступ", "Изаберите да бисте програму ATBCmder дозволили приступ овом диску у облаку.", "Приступ за %s није одобрен."],
    "sr@latin": ["Potreban je pristup", "Izaberite da biste programu ATBCmder dozvolili pristup ovom disku u oblaku.", "Pristup za %s nije odobren."],
    "tr": ["Erişim gerekli", "ATBCmder'a bu bulut sürücüsüne erişim izni vermek için seçin.", "%s için erişim izni verilmedi."],
    "uk": ["Потрібен доступ", "Виберіть, щоб надати ATBCmder доступ до цього хмарного диска.", "Доступ до %s не надано."],
    "zh_CN": ["需要授权", "选择此项即可授权 ATBCmder 访问该云盘。", "未获得 %s 的访问权限。"],
    "zh_TW": ["需要授權", "選擇此項即可授權 ATBCmder 存取此雲端硬碟。", "未獲得 %s 的存取權限。"],
}


def main() -> None:
    base.REF = REF  # reuse the upsert helper with this issue's source reference
    locale_dir = Path("src/atbcmder/locale")
    for lang, strs in TRANSLATIONS.items():
        assert len(strs) == len(IDS), lang
        for msgid, msgstr in zip(IDS, strs):
            assert msgstr.count("%s") == msgid.count("%s"), (lang, msgstr)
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
