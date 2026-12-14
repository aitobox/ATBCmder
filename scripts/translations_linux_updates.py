"""Curated translations for the Linux self-update strings (Epic #420, #433-#434) in every catalog.

Run ``python -m scripts.translations_linux_updates`` after ``scripts.sync_catalogs`` to write these
msgstrs into each ``.po`` file and recompile the ``.mo`` catalogs. Only empty msgstrs are filled;
existing translations are never overwritten. ``sr@latin`` is transliterated from ``sr``.
"""
from __future__ import annotations

import re
from pathlib import Path

from scripts.translations_rar_support import _ENTRY_RE, _decode

MSGIDS = (
    "The update archive is not valid.",
    "The update location is not writable.",
    "The update's signature could not be verified.",
    "This update cannot be installed automatically on this system.",
)

ROWS: dict[str, tuple[str, ...]] = {
    "ar": (
        "أرشيف التحديث غير صالح.",
        "لا يمكن الكتابة في موقع التحديث.",
        "تعذّر التحقق من توقيع التحديث.",
        "لا يمكن تثبيت هذا التحديث تلقائيًا على هذا النظام.",
    ),
    "be": (
        "Архіў абнаўлення несапраўдны.",
        "Немагчыма запісаць у месца абнаўлення.",
        "Не ўдалося праверыць подпіс абнаўлення.",
        "Гэта абнаўленне немагчыма ўсталяваць аўтаматычна ў гэтай сістэме.",
    ),
    "bg": (
        "Архивът на актуализацията не е валиден.",
        "Мястото на актуализацията не позволява запис.",
        "Подписът на актуализацията не можа да бъде проверен.",
        "Тази актуализация не може да се инсталира автоматично на тази система.",
    ),
    "ca": (
        "L'arxiu de l'actualització no és vàlid.",
        "No es pot escriure a la ubicació de l'actualització.",
        "No s'ha pogut verificar la signatura de l'actualització.",
        "Aquesta actualització no es pot instal·lar automàticament en aquest sistema.",
    ),
    "cs": (
        "Archiv aktualizace není platný.",
        "Do umístění aktualizace nelze zapisovat.",
        "Podpis aktualizace se nepodařilo ověřit.",
        "Tuto aktualizaci nelze v tomto systému nainstalovat automaticky.",
    ),
    "da": (
        "Opdateringsarkivet er ugyldigt.",
        "Der kan ikke skrives til opdateringens placering.",
        "Opdateringens signatur kunne ikke bekræftes.",
        "Denne opdatering kan ikke installeres automatisk på dette system.",
    ),
    "de": (
        "Das Update-Archiv ist ungültig.",
        "Der Speicherort des Updates ist nicht beschreibbar.",
        "Die Signatur des Updates konnte nicht überprüft werden.",
        "Dieses Update kann auf diesem System nicht automatisch installiert werden.",
    ),
    "el": (
        "Το αρχείο της ενημέρωσης δεν είναι έγκυρο.",
        "Δεν είναι δυνατή η εγγραφή στη θέση της ενημέρωσης.",
        "Δεν ήταν δυνατή η επαλήθευση της υπογραφής της ενημέρωσης.",
        "Αυτή η ενημέρωση δεν μπορεί να εγκατασταθεί αυτόματα σε αυτό το σύστημα.",
    ),
    "es": (
        "El archivo de la actualización no es válido.",
        "No se puede escribir en la ubicación de la actualización.",
        "No se pudo verificar la firma de la actualización.",
        "Esta actualización no se puede instalar automáticamente en este sistema.",
    ),
    "fr": (
        "L'archive de la mise à jour n'est pas valide.",
        "L'emplacement de la mise à jour n'est pas accessible en écriture.",
        "La signature de la mise à jour n'a pas pu être vérifiée.",
        "Cette mise à jour ne peut pas être installée automatiquement sur ce système.",
    ),
    "hr": (
        "Arhiva ažuriranja nije valjana.",
        "U lokaciju ažuriranja nije moguće pisati.",
        "Potpis ažuriranja nije moguće provjeriti.",
        "Ovo ažuriranje nije moguće automatski instalirati na ovom sustavu.",
    ),
    "hu": (
        "A frissítés archívuma érvénytelen.",
        "A frissítés helye nem írható.",
        "A frissítés aláírását nem sikerült ellenőrizni.",
        "Ez a frissítés ezen a rendszeren nem telepíthető automatikusan.",
    ),
    "it": (
        "L'archivio dell'aggiornamento non è valido.",
        "Impossibile scrivere nella posizione dell'aggiornamento.",
        "Impossibile verificare la firma dell'aggiornamento.",
        "Questo aggiornamento non può essere installato automaticamente su questo sistema.",
    ),
    "ja": (
        "アップデートのアーカイブが無効です。",
        "アップデートの保存先に書き込めません。",
        "アップデートの署名を検証できませんでした。",
        "このシステムではこのアップデートを自動でインストールできません。",
    ),
    "ko": (
        "업데이트 아카이브가 올바르지 않습니다.",
        "업데이트 위치에 쓸 수 없습니다.",
        "업데이트 서명을 확인할 수 없습니다.",
        "이 시스템에서는 이 업데이트를 자동으로 설치할 수 없습니다.",
    ),
    "nb": (
        "Oppdateringsarkivet er ugyldig.",
        "Kan ikke skrive til plasseringen for oppdateringen.",
        "Signaturen til oppdateringen kunne ikke bekreftes.",
        "Denne oppdateringen kan ikke installeres automatisk på dette systemet.",
    ),
    "nl": (
        "Het update-archief is ongeldig.",
        "Er kan niet worden geschreven naar de locatie van de update.",
        "De handtekening van de update kon niet worden geverifieerd.",
        "Deze update kan op dit systeem niet automatisch worden geïnstalleerd.",
    ),
    "nn": (
        "Oppdateringsarkivet er ugyldig.",
        "Kan ikkje skrive til plasseringa for oppdateringa.",
        "Signaturen til oppdateringa kunne ikkje stadfestast.",
        "Denne oppdateringa kan ikkje installerast automatisk på dette systemet.",
    ),
    "pl": (
        "Archiwum aktualizacji jest nieprawidłowe.",
        "Nie można zapisywać w lokalizacji aktualizacji.",
        "Nie udało się zweryfikować podpisu aktualizacji.",
        "Tej aktualizacji nie można zainstalować automatycznie w tym systemie.",
    ),
    "pt": (
        "O arquivo da atualização não é válido.",
        "Não é possível escrever na localização da atualização.",
        "Não foi possível verificar a assinatura da atualização.",
        "Esta atualização não pode ser instalada automaticamente neste sistema.",
    ),
    "pt_BR": (
        "O arquivo da atualização não é válido.",
        "Não é possível gravar no local da atualização.",
        "Não foi possível verificar a assinatura da atualização.",
        "Esta atualização não pode ser instalada automaticamente neste sistema.",
    ),
    "ro": (
        "Arhiva actualizării nu este validă.",
        "Nu se poate scrie în locația actualizării.",
        "Semnătura actualizării nu a putut fi verificată.",
        "Această actualizare nu poate fi instalată automat pe acest sistem.",
    ),
    "ru": (
        "Архив обновления недействителен.",
        "Невозможно записать в расположение обновления.",
        "Не удалось проверить подпись обновления.",
        "Это обновление невозможно установить автоматически в этой системе.",
    ),
    "sk": (
        "Archív aktualizácie nie je platný.",
        "Do umiestnenia aktualizácie nie je možné zapisovať.",
        "Podpis aktualizácie sa nepodarilo overiť.",
        "Túto aktualizáciu nie je možné v tomto systéme nainštalovať automaticky.",
    ),
    "sl": (
        "Arhiv posodobitve ni veljaven.",
        "Na mesto posodobitve ni mogoče pisati.",
        "Podpisa posodobitve ni bilo mogoče preveriti.",
        "Te posodobitve v tem sistemu ni mogoče samodejno namestiti.",
    ),
    "sr": (
        "Архива ажурирања није исправна.",
        "У локацију ажурирања није могуће уписивати.",
        "Потпис ажурирања није могуће проверити.",
        "Ово ажурирање није могуће аутоматски инсталирати на овом систему.",
    ),
    "tr": (
        "Güncelleme arşivi geçerli değil.",
        "Güncelleme konumuna yazılamıyor.",
        "Güncellemenin imzası doğrulanamadı.",
        "Bu güncelleme bu sistemde otomatik olarak yüklenemez.",
    ),
    "uk": (
        "Архів оновлення недійсний.",
        "Неможливо записати в розташування оновлення.",
        "Не вдалося перевірити підпис оновлення.",
        "Це оновлення неможливо встановити автоматично в цій системі.",
    ),
    "zh_CN": (
        "更新压缩包无效。",
        "无法写入更新所在位置。",
        "无法验证更新的签名。",
        "无法在此系统上自动安装此更新。",
    ),
    "zh_TW": (
        "更新封存檔無效。",
        "無法寫入更新所在位置。",
        "無法驗證更新的簽章。",
        "無法在此系統上自動安裝此更新。",
    ),
}


def _rows_with_latin_serbian() -> dict[str, tuple[str, ...]]:
    from scripts.sr_latin import to_latin

    rows = dict(ROWS)
    rows["sr@latin"] = tuple(to_latin(text) for text in ROWS["sr"])
    return rows


def messages_for(language: str) -> dict[str, str]:
    return dict(zip(MSGIDS, _rows_with_latin_serbian()[language], strict=True))


def apply(locale_dir: Path = Path("src/atbcmder/locale")) -> None:
    """Fill the empty msgstrs of these messages in each catalog and recompile its .mo."""
    from scripts.compile_mo import compile_po_to_mo

    for language in _rows_with_latin_serbian():
        po_path = locale_dir / language / "LC_MESSAGES" / "atbcmder.po"
        text = po_path.read_text(encoding="utf-8")
        messages = messages_for(language)

        def fill(match: re.Match[str], messages: dict[str, str] = messages) -> str:
            msgstr = messages.get(_decode(match.group(1)))
            if msgstr is None:
                return match.group(0)
            escaped = msgstr.replace("\\", "\\\\").replace('"', '\\"').replace("\n", "\\n")
            return f'msgid {match.group(1)}msgstr "{escaped}"\n'

        po_path.write_text(_ENTRY_RE.sub(fill, text), encoding="utf-8")
        compile_po_to_mo(po_path, po_path.with_suffix(".mo"))


if __name__ == "__main__":
    apply()
