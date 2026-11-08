#!/usr/bin/env python3
"""Add issue #182 pinyin-search strings to the .pot and all locales, then recompile .mo files."""
from __future__ import annotations

from pathlib import Path

from scripts.compile_mo import compile_po_to_mo
import scripts.update_issue125_i18n as base

REF = "#: src/atbcmder/ui/options/page_quicksearch.py"

IDS = [
    "Enable Chinese Pinyin abbreviation search (e.g. 'gz' for '工作'/'工资')",
    "Match Chinese names by pinyin initials or full pinyin starting at any Chinese character, e.g. 'gz' finds '2024工作总结.docx'",
]

TRANSLATIONS: dict[str, list[str]] = {
    "ar": ["تفعيل البحث باختصارات البينيين الصينية (مثل 'gz' لـ '工作'/'工资')", "مطابقة الأسماء الصينية بالأحرف الأولى من البينيين أو بالبينيين الكامل بدءًا من أي حرف صيني، فمثلًا 'gz' يعثر على '2024工作总结.docx'"],
    "be": ["Уключыць пошук па скарачэннях кітайскага піньіня (напрыклад, «gz» для «工作»/«工资»)", "Супастаўляць кітайскія назвы па пачатковых літарах або поўным піньіні, пачынаючы з любога кітайскага іерогліфа: напрыклад, «gz» знойдзе «2024工作总结.docx»"],
    "bg": ["Търсене по съкращения на китайски пинин (напр. „gz“ за „工作“/„工资“)", "Съпоставяне на китайски имена по началните букви или пълния пинин от всеки китайски йероглиф, напр. „gz“ намира „2024工作总结.docx“"],
    "ca": ["Activa la cerca per abreviatures de pinyin xinès (p. ex. «gz» per a «工作»/«工资»)", "Fa coincidir noms xinesos per les inicials o el pinyin complet a partir de qualsevol caràcter xinès; p. ex. «gz» troba «2024工作总结.docx»"],
    "cs": ["Povolit hledání podle zkratek čínského pchin-jinu (např. „gz“ pro „工作“/„工资“)", "Hledat čínské názvy podle počátečních písmen nebo celého pchin-jinu od kteréhokoli čínského znaku, např. „gz“ najde „2024工作总结.docx“"],
    "da": ["Aktivér søgning med kinesiske pinyin-forkortelser (f.eks. 'gz' for '工作'/'工资')", "Match kinesiske navne på pinyin-forbogstaver eller fuld pinyin fra et vilkårligt kinesisk tegn, f.eks. finder 'gz' '2024工作总结.docx'"],
    "de": ["Suche nach chinesischen Pinyin-Abkürzungen aktivieren (z. B. „gz“ für „工作“/„工资“)", "Chinesische Namen über Pinyin-Anfangsbuchstaben oder vollständiges Pinyin ab jedem chinesischen Zeichen finden, z. B. findet „gz“ „2024工作总结.docx“"],
    "el": ["Ενεργοποίηση αναζήτησης με συντομογραφίες κινεζικού πινγίν (π.χ. «gz» για «工作»/«工资»)", "Αντιστοίχιση κινεζικών ονομάτων με τα αρχικά ή το πλήρες πινγίν από οποιονδήποτε κινεζικό χαρακτήρα, π.χ. το «gz» βρίσκει το «2024工作总结.docx»"],
    "es": ["Activar la búsqueda por abreviaturas de pinyin chino (p. ej., «gz» para «工作»/«工资»)", "Busca nombres chinos por las iniciales o el pinyin completo a partir de cualquier carácter chino; p. ej., «gz» encuentra «2024工作总结.docx»"],
    "fr": ["Activer la recherche par abréviations pinyin chinoises (ex. « gz » pour « 工作 »/« 工资 »)", "Retrouve les noms chinois par les initiales ou le pinyin complet à partir de n'importe quel caractère chinois ; ex. « gz » trouve « 2024工作总结.docx »"],
    "hr": ["Omogući pretraživanje po kraticama kineskog pinyina (npr. 'gz' za '工作'/'工资')", "Pronalazi kineske nazive po početnim slovima ili punom pinyinu od bilo kojeg kineskog znaka, npr. 'gz' pronalazi '2024工作总结.docx'"],
    "hu": ["Kínai pinjin rövidítéses keresés engedélyezése (pl. „gz” a „工作”/„工资” szavakhoz)", "Kínai nevek egyeztetése a pinjin kezdőbetűk vagy a teljes pinjin alapján bármely kínai írásjegytől kezdve, pl. a „gz” megtalálja a „2024工作总结.docx” fájlt"],
    "it": ["Abilita la ricerca per abbreviazioni pinyin cinesi (es. «gz» per «工作»/«工资»)", "Trova i nomi cinesi tramite le iniziali o il pinyin completo a partire da qualsiasi carattere cinese; es. «gz» trova «2024工作总结.docx»"],
    "ja": ["中国語ピンインの頭文字検索を有効にする（例: 「gz」で「工作」「工资」）", "任意の漢字の位置からピンインの頭文字または完全なピンインで中国語名に一致させます（例: 「gz」で「2024工作总结.docx」が見つかります）"],
    "ko": ["중국어 병음 약어 검색 사용 (예: 'gz'로 '工作'/'工资' 찾기)", "어느 한자 위치에서든 병음 머리글자나 전체 병음으로 중국어 이름을 찾습니다. 예: 'gz'로 '2024工作总结.docx' 찾기"],
    "nb": ["Aktiver søk med kinesiske pinyin-forkortelser (f.eks. «gz» for «工作»/«工资»)", "Finn kinesiske navn med pinyin-forbokstaver eller full pinyin fra et hvilket som helst kinesisk tegn, f.eks. finner «gz» «2024工作总结.docx»"],
    "nl": ["Zoeken op Chinese pinyin-afkortingen inschakelen (bijv. 'gz' voor '工作'/'工资')", "Chinese namen vinden via pinyin-beginletters of volledige pinyin vanaf elk Chinees teken, bijv. 'gz' vindt '2024工作总结.docx'"],
    "nn": ["Slå på søk med kinesiske pinyin-forkortingar (t.d. «gz» for «工作»/«工资»)", "Finn kinesiske namn med pinyin-forbokstavar eller full pinyin frå kva kinesisk teikn som helst, t.d. finn «gz» «2024工作总结.docx»"],
    "pl": ["Włącz wyszukiwanie według skrótów chińskiego pinyin (np. „gz” dla „工作”/„工资”)", "Dopasowuje chińskie nazwy według inicjałów lub pełnego pinyin od dowolnego chińskiego znaku, np. „gz” znajduje „2024工作总结.docx”"],
    "pt": ["Ativar a pesquisa por abreviaturas de pinyin chinês (p. ex. «gz» para «工作»/«工资»)", "Encontra nomes chineses pelas iniciais ou pelo pinyin completo a partir de qualquer carácter chinês; p. ex. «gz» encontra «2024工作总结.docx»"],
    "pt_BR": ["Ativar busca por abreviações de pinyin chinês (ex.: \"gz\" para \"工作\"/\"工资\")", "Encontra nomes chineses pelas iniciais ou pelo pinyin completo a partir de qualquer caractere chinês; ex.: \"gz\" encontra \"2024工作总结.docx\""],
    "ro": ["Activează căutarea după abrevieri pinyin chinezești (de ex. „gz” pentru „工作”/„工资”)", "Potrivește numele chinezești după inițialele sau pinyinul complet de la orice caracter chinezesc, de ex. „gz” găsește „2024工作总结.docx”"],
    "ru": ["Включить поиск по сокращениям китайского пиньиня (например, «gz» для «工作»/«工资»)", "Сопоставлять китайские имена по начальным буквам или полному пиньиню, начиная с любого иероглифа: например, «gz» найдёт «2024工作总结.docx»"],
    "sk": ["Povoliť hľadanie podľa skratiek čínskeho pchin-jinu (napr. „gz“ pre „工作“/„工资“)", "Vyhľadáva čínske názvy podľa začiatočných písmen alebo celého pchin-jinu od ľubovoľného čínskeho znaku, napr. „gz“ nájde „2024工作总结.docx“"],
    "sl": ["Omogoči iskanje po okrajšavah kitajskega pinjina (npr. »gz« za »工作«/»工资«)", "Ujema kitajska imena po začetnicah ali celotnem pinjinu od katerega koli kitajskega znaka, npr. »gz« najde »2024工作总结.docx«"],
    "sr": ["Омогући претрагу по скраћеницама кинеског пинјина (нпр. „gz“ за „工作“/„工资“)", "Проналази кинеска имена по почетним словима или целом пинјину од било ког кинеског знака, нпр. „gz“ проналази „2024工作总结.docx“"],
    "sr@latin": ["Omogući pretragu po skraćenicama kineskog pinjina (npr. „gz“ za „工作“/„工资“)", "Pronalazi kineska imena po početnim slovima ili celom pinjinu od bilo kog kineskog znaka, npr. „gz“ pronalazi „2024工作总结.docx“"],
    "tr": ["Çince pinyin kısaltmasıyla aramayı etkinleştir (ör. '工作'/'工资' için 'gz')", "Çince adları herhangi bir Çince karakterden başlayarak pinyin baş harfleri veya tam pinyin ile eşleştirir; ör. 'gz', '2024工作总结.docx' dosyasını bulur"],
    "uk": ["Увімкнути пошук за скороченнями китайського піньїня (наприклад, «gz» для «工作»/«工资»)", "Зіставляти китайські назви за початковими літерами або повним піньїнем, починаючи з будь-якого ієрогліфа: наприклад, «gz» знайде «2024工作总结.docx»"],
    "zh_CN": ["启用中文拼音缩写检索（如输入 gz 匹配“工作”“工资”）", "从任意汉字处按拼音首字母或全拼匹配中文名称，例如输入 gz 即可找到“2024工作总结.docx”"],
    "zh_TW": ["啟用中文拼音縮寫檢索（如輸入 gz 比對「工作」「工資」）", "從任意漢字處依拼音首字母或全拼比對中文名稱，例如輸入 gz 即可找到「2024工作总结.docx」"],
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
