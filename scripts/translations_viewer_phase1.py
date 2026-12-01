"""Curated translations for the F3/F4 viewer Phase 1 work (Epic #370) for every catalog.

Run ``python -m scripts.translations_viewer_phase1`` after ``scripts.sync_catalogs`` to
write these msgstrs into each ``.po`` file and recompile the ``.mo`` catalogs. Only empty
msgstrs are filled; existing translations are never overwritten.
"""
from __future__ import annotations

import re
from pathlib import Path

from scripts.translations_rar_support import _ENTRY_RE, _decode

# #371 — unified viewer chrome: Go menu and the [Rich Preview | Text | Hex] selector.
MSGIDS_371: tuple[str, ...] = (
    "&Go",
    "Preview (3)",
    "Switch back to the rich preview (3)",
)

ROWS_371: dict[str, tuple[str, ...]] = {
    "ar": ("ا&نتقال", "معاينة (3)", "العودة إلى المعاينة الغنية (3)"),
    "be": ("&Пераход", "Прагляд (3)", "Вярнуцца да багатага прагляду (3)"),
    "bg": ("&Отиди", "Преглед (3)", "Обратно към богатия преглед (3)"),
    "ca": ("&Vés", "Previsualització (3)", "Torna a la previsualització enriquida (3)"),
    "cs": ("&Přejít", "Náhled (3)", "Zpět na bohatý náhled (3)"),
    "da": ("&Gå", "Forhåndsvisning (3)", "Skift tilbage til den formaterede visning (3)"),
    "de": ("&Gehe zu", "Vorschau (3)", "Zurück zur formatierten Vorschau (3)"),
    "el": ("&Μετάβαση", "Προεπισκόπηση (3)", "Επιστροφή στην πλήρη προεπισκόπηση (3)"),
    "es": ("&Ir", "Vista previa (3)", "Volver a la vista previa enriquecida (3)"),
    "fr": ("&Aller", "Aperçu (3)", "Revenir à l’aperçu enrichi (3)"),
    "hr": ("&Idi", "Pregled (3)", "Vrati se na bogati pregled (3)"),
    "hu": ("&Ugrás", "Előnézet (3)", "Vissza a formázott előnézethez (3)"),
    "it": ("&Vai", "Anteprima (3)", "Torna all’anteprima formattata (3)"),
    "ja": ("移動(&G)", "プレビュー (3)", "リッチプレビューに戻す (3)"),
    "ko": ("이동(&G)", "미리 보기 (3)", "서식 있는 미리 보기로 돌아가기 (3)"),
    "nb": ("&Gå", "Forhåndsvisning (3)", "Bytt tilbake til den formaterte visningen (3)"),
    "nl": ("&Ga naar", "Voorbeeld (3)", "Terug naar het opgemaakte voorbeeld (3)"),
    "nn": ("&Gå", "Førehandsvising (3)", "Byt tilbake til den formaterte visinga (3)"),
    "pl": ("&Przejdź", "Podgląd (3)", "Wróć do sformatowanego podglądu (3)"),
    "pt": ("&Ir", "Pré-visualização (3)", "Voltar à pré-visualização formatada (3)"),
    "pt_BR": ("&Ir", "Visualização (3)", "Voltar à visualização formatada (3)"),
    "ro": ("&Salt", "Previzualizare (3)", "Revino la previzualizarea formatată (3)"),
    "ru": ("П&ереход", "Просмотр (3)", "Вернуться к полноценному просмотру (3)"),
    "sk": ("&Prejsť", "Náhľad (3)", "Späť na formátovaný náhľad (3)"),
    "sl": ("&Pojdi", "Predogled (3)", "Nazaj na oblikovani predogled (3)"),
    "sr": ("&Иди", "Преглед (3)", "Назад на форматирани преглед (3)"),
    "sr@latin": ("&Idi", "Pregled (3)", "Nazad na formatirani pregled (3)"),
    "tr": ("&Git", "Önizleme (3)", "Zengin önizlemeye geri dön (3)"),
    "uk": ("П&ерехід", "Перегляд (3)", "Повернутися до повноцінного перегляду (3)"),
    "zh_CN": ("前往(&G)", "预览 (3)", "切回富文本预览 (3)"),
    "zh_TW": ("前往(&G)", "預覽 (3)", "切回豐富預覽 (3)"),
}


BATCHES: tuple[tuple[tuple[str, ...], dict[str, tuple[str, ...]]], ...] = (
    (MSGIDS_371, ROWS_371),
)


def apply(locale_dir: Path = Path("src/atbcmder/locale")) -> None:
    """Fill the empty msgstrs of these messages in each catalog and recompile its .mo."""
    from scripts.compile_mo import compile_po_to_mo

    languages = sorted({lang for _, rows in BATCHES for lang in rows})
    for language in languages:
        messages: dict[str, str] = {}
        for msgids, rows in BATCHES:
            if language in rows:
                messages.update(zip(msgids, rows[language], strict=True))
        po_path = locale_dir / language / "LC_MESSAGES" / "atbcmder.po"
        text = po_path.read_text(encoding="utf-8")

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
