#!/usr/bin/env python3
"""Add issue #129 command descriptions to the .pot and all locales, then recompile .mo files.

The strings are descriptions of ``cm_*`` command stubs (hotkey editor,
toolbar/command pickers, menu tooltips).  Translations reuse the wording of
the already-reviewed menu labels, without their accelerator markers.
"""
from __future__ import annotations

import re
from pathlib import Path

from scripts.compile_mo import compile_po_to_mo

IDS = [
    "Copy All Tabs to Opposite Panel",
    "Select All with Same Name and Extension",
    "Unselect All with Same Name and Extension",
    "Release Notes",
]

TRANSLATIONS: dict[str, tuple[str, str, str, str]] = {
    'ar': ('نسخ كل علامات التبويب إلى اللوحة المقابلة', 'تحديد كل ما له نفس الاسم والامتداد', 'إلغاء تحديد كل ما له نفس الاسم والامتداد', 'ملاحظات الإصدار'),
    'be': ('Капіяваць усе ўкладкі на супрацьлеглую панэль', 'Вылучыць усё з той жа назваю і пашырэннем', 'Зняць вылучэнне з усяго з той жа назваю і пашырэннем', 'Нататкі да выпуску'),
    'bg': ('Копиране на всички раздели в отсрещния панел', 'Маркиране на всички със същото име и разширение', 'Отмаркиране на всички със същото име и разширение', 'Бележки към изданието'),
    'ca': ('Copia totes les pestanyes al panell oposat', 'Selecciona-ho tot amb el mateix nom i extensió', 'Deselecciona-ho tot amb el mateix nom i extensió', 'Notes de la versió'),
    'cs': ('Kopírovat všechny karty do protějšího panelu', 'Vybrat vše se stejným názvem a příponou', 'Odznačit vše se stejným názvem a příponou', 'Poznámky k vydání'),
    'da': ('Kopier alle faner til modsat panel', 'Marker alle med samme navn og udvidelse', 'Afsmarker alle med samme navn og udvidelse', 'Udgivelsesnoter'),
    'de': ('Alle Tabs ins gegenüberliegende Panel kopieren', 'Alle mit gleichem Namen und Erweiterung markieren', 'Alle mit gleichem Namen und Erweiterung demarkieren', 'Versionshinweise'),
    'el': ('Αντιγραφή όλων των καρτελών στο αντίθετο πάνελ', 'Επιλογή όλων με το ίδιο όνομα και επέκταση', 'Αποεπιλογή όλων με το ίδιο όνομα και επέκταση', 'Σημειώσεις έκδοσης'),
    'es': ('Copiar todas las pestañas al panel opuesto', 'Seleccionar todo con el mismo nombre y extensión', 'Deseleccionar todo con el mismo nombre y extensión', 'Notas de la versión'),
    'fr': ("Copier tous les onglets vers l'autre panneau", 'Sélectionner tout avec le même nom et la même extension', 'Désélectionner tout avec le même nom et la même extension', 'Notes de version'),
    'hr': ('Kopiraj sve kartice na suprotni panel', 'Označi sve s istim imenom i nastavkom', 'Odznači sve s istim imenom i nastavkom', 'Napomene o izdanju'),
    'hu': ('Összes fül másolása a szemközti panelre', 'Összes azonos nevű és kiterjesztésű kijelölése', 'Összes azonos nevű és kiterjesztésű kijelölésének megszüntetése', 'Kiadási megjegyzések'),
    'it': ('Copia tutte le schede nel pannello opposto', 'Seleziona tutti con lo stesso nome ed estensione', 'Deseleziona tutti con lo stesso nome ed estensione', 'Note di rilascio'),
    'ja': ('反対側のパネルへ全タブをコピー', '同名・同一拡張子のファイルをすべて選択', '同名・同一拡張子のファイルの選択をすべて解除', 'リリースノート'),
    'ko': ('모든 탭을 반대쪽 패널로 복사', '이름과 확장자가 같은 파일 모두 선택', '이름과 확장자가 같은 파일 모두 선택 해제', '릴리스 노트'),
    'nb': ('Kopier alle faner til motsatt panel', 'Marker alle med samme navn og filendelse', 'Avmarker alle med samme navn og filendelse', 'Versjonsmerknader'),
    'nl': ('Kopieer alle tabbladen naar het tegenoverliggende paneel', 'Alles met dezelfde naam en extensie selecteren', 'Alles met dezelfde naam en extensie deselecteren', 'Release-opmerkingen'),
    'nn': ('Kopier alle faner til motsatt panel', 'Marker alle med same namn og filending', 'Avmarker alle med same namn og filending', 'Versjonsmerknader'),
    'pl': ('Kopiuj wszystkie karty do drugiego panelu', 'Zaznacz wszystko o tej samej nazwie i rozszerzeniu', 'Odznacz wszystko o tej samej nazwie i rozszerzeniu', 'Informacje o wydaniu'),
    'pt': ('Copiar todas as abas para o painel oposto', 'Selecionar todos com o mesmo nome e extensão', 'Desmarcar todos com o mesmo nome e extensão', 'Notas de lançamento'),
    'pt_BR': ('Copiar todas as abas para o painel oposto', 'Selecionar todos com o mesmo nome e extensão', 'Desmarcar todos com o mesmo nome e extensão', 'Notas da versão'),
    'ro': ('Copiază toate filele în panoul opus', 'Selectează tot cu același nume și extensie', 'Deselectează tot cu același nume și extensie', 'Note de lansare'),
    'ru': ('Копировать все вкладки на соседнюю панель', 'Выделить всё с тем же именем и расширением', 'Снять выделение со всего с тем же именем и расширением', 'Примечания к выпуску'),
    'sk': ('Kopírovať všetky karty do protiľahlého panelu', 'Vybrať všetko s rovnakým názvom a príponou', 'Odznačiť všetko s rovnakým názvom a príponou', 'Poznámky k vydaniu'),
    'sl': ('Kopiraj vse zavihke na nasprotno ploščo', 'Izberi vse z enakim imenom in končnico', 'Odstrani izbor vseh z enakim imenom in končnico', 'Opombe ob izdaji'),
    'sr': ('Копирај све картице на супротни панел', 'Означи све са истим именом и екстензијом', 'Поништи означавање свих са истим именом и екстензијом', 'Белешке о издању'),
    'sr@latin': ('Kopiraj sve kartice na suprotni panel', 'Označi sve sa istim imenom i ekstenzijom', 'Poništi označavanje svih sa istim imenom i ekstenzijom', 'Beleške o izdanju'),
    'tr': ('Tüm sekmeleri karşı panele kopyala', 'Aynı İsim ve Uzantıya Sahip Olanların Tümünü Seç', 'Aynı İsim ve Uzantıya Sahip Olanların Tümünün Seçimini Kaldır', 'Sürüm notları'),
    'uk': ('Копіювати всі вкладки на протилежну панель', 'Виділити все з тим же іменем та розширенням', 'Зняти виділення з усього з тим же іменем та розширенням', 'Примітки до випуску'),
    'zh_CN': ('复制所有标签页到对侧面板', '选择所有同名同扩展名文件', '取消选择所有同名同扩展名文件', '发行说明'),
    'zh_TW': ('複製所有分頁至對側面板', '選取所有同名同副檔名檔案', '取消選取所有同名同副檔名檔案', '版本資訊'),
}

REF = "#: src/atbcmder/core/commands"


def _esc(s: str) -> str:
    return s.replace("\\", "\\\\").replace('"', '\\"').replace("\n", "\\n")


def _upsert(path: Path, pairs: list[tuple[str, str]]) -> int:
    """Append missing entries; fill entries whose msgstr is still empty."""
    content = path.read_text(encoding="utf-8")
    changed = 0
    for msgid, msgstr in pairs:
        mid = _esc(msgid)
        pattern = re.compile(r'^msgid "%s"\nmsgstr "(.*)"$' % re.escape(mid), re.M)
        m = pattern.search(content)
        if m:
            if m.group(1) or not msgstr:
                continue
            content = content[:m.start(1)] + _esc(msgstr) + content[m.end(1):]
        else:
            content = content.rstrip("\n") + f'\n\n{REF}\nmsgid "{mid}"\nmsgstr "{_esc(msgstr)}"\n'
        changed += 1
    path.write_text(content, encoding="utf-8")
    return changed


def main() -> None:
    locale_dir = Path("src/atbcmder/locale")
    print(f"[pot     ] added {_upsert(locale_dir / 'atbcmder.pot', [(i, '') for i in IDS])}")
    for lang, strs in sorted(TRANSLATIONS.items()):
        po_path = locale_dir / lang / "LC_MESSAGES" / "atbcmder.po"
        if not po_path.exists():
            print(f"[{lang:8}] missing, skipped")
            continue
        n = _upsert(po_path, list(zip(IDS, strs)))
        count = compile_po_to_mo(po_path, po_path.with_suffix(".mo"))
        print(f"[{lang:8}] updated {n}, compiled {count}")


if __name__ == "__main__":
    main()
