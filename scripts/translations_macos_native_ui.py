"""Curated macOS-native look-and-feel translations (Epic #297) for every catalog.

Run ``python -m scripts.translations_macos_native_ui`` after ``scripts.sync_catalogs`` to
write these msgstrs into each ``.po`` file and recompile the ``.mo`` catalogs. Only empty
msgstrs are filled; existing translations are never overwritten.
"""
from __future__ import annotations

import ast
import re
from pathlib import Path

# Issue #299: appearance setting of the macOS Native theme.
APPEARANCE = (
    "Appearance:",
    "Follow the macOS appearance, or always use Light or Dark. Applies to the macOS Native theme.",
    "System",
)

_APPEARANCE_ROWS = {
    "zh_CN": ("外观：", "跟随 macOS 的外观，或始终使用浅色或深色。仅对 macOS 原生主题生效。", "跟随系统"),
    "zh_TW": ("外觀：", "跟隨 macOS 的外觀，或一律使用淺色或深色。僅適用於 macOS 原生主題。", "跟隨系統"),
    "ja": ("外観:", "macOS の外観に合わせるか、常にライトまたはダークを使います。macOS ネイティブテーマで有効です。", "システムに合わせる"),
    "ko": ("화면 모드:", "macOS 화면 모드를 따르거나 항상 라이트 또는 다크를 사용합니다. macOS 네이티브 테마에 적용됩니다.", "시스템 설정"),
    "de": ("Erscheinungsbild:", "Dem Erscheinungsbild von macOS folgen oder immer Hell bzw. Dunkel verwenden. Gilt für das macOS-native Design.", "System"),
    "fr": ("Apparence :", "Suivre l'apparence de macOS, ou toujours utiliser le mode clair ou sombre. S'applique au thème natif macOS.", "Système"),
    "es": ("Apariencia:", "Seguir la apariencia de macOS o usar siempre el modo claro u oscuro. Se aplica al tema nativo de macOS.", "Sistema"),
    "it": ("Aspetto:", "Segui l'aspetto di macOS oppure usa sempre Chiaro o Scuro. Vale per il tema nativo macOS.", "Sistema"),
    "pt": ("Aspeto:", "Seguir o aspeto do macOS ou usar sempre o modo claro ou escuro. Aplica-se ao tema nativo do macOS.", "Sistema"),
    "pt_BR": ("Aparência:", "Seguir a aparência do macOS ou usar sempre o modo claro ou escuro. Vale para o tema nativo do macOS.", "Sistema"),
    "ru": ("Оформление:", "Следовать оформлению macOS или всегда использовать светлое либо тёмное. Действует для темы «macOS».", "Как в системе"),
    "uk": ("Вигляд:", "Дотримуватися вигляду macOS або завжди використовувати світлий чи темний. Діє для теми «macOS».", "Як у системі"),
    "be": ("Выгляд:", "Прытрымлівацца выгляду macOS або заўсёды выкарыстоўваць светлы ці цёмны. Дзейнічае для тэмы «macOS».", "Як у сістэме"),
    "bg": ("Облик:", "Следване на облика на macOS или винаги светъл или тъмен. Важи за родната тема на macOS.", "Като системата"),
    "ca": ("Aparença:", "Segueix l'aparença del macOS o fes servir sempre el mode clar o fosc. S'aplica al tema natiu del macOS.", "Sistema"),
    "cs": ("Vzhled:", "Řídit se vzhledem macOS, nebo vždy použít světlý či tmavý. Platí pro nativní motiv macOS.", "Podle systému"),
    "sk": ("Vzhľad:", "Riadiť sa vzhľadom macOS alebo vždy použiť svetlý či tmavý. Platí pre natívnu tému macOS.", "Podľa systému"),
    "pl": ("Wygląd:", "Dopasuj do wyglądu macOS albo zawsze używaj trybu jasnego lub ciemnego. Dotyczy natywnego motywu macOS.", "Jak w systemie"),
    "sl": ("Videz:", "Sledi videzu sistema macOS ali vedno uporabi svetlo ali temno. Velja za izvorno temo macOS.", "Kot sistem"),
    "hr": ("Izgled:", "Prati izgled macOS-a ili uvijek koristi svijetli ili tamni. Vrijedi za izvornu temu macOS-a.", "Kao sustav"),
    "sr": ("Изглед:", "Прати изглед macOS-а или увек користи светли или тамни. Важи за изворну тему macOS-а.", "Као систем"),
    "sr@latin": ("Izgled:", "Prati izgled macOS-a ili uvek koristi svetli ili tamni. Važi za izvornu temu macOS-a.", "Kao sistem"),
    "hu": ("Megjelenés:", "A macOS megjelenésének követése, vagy mindig világos, illetve sötét. A macOS natív témára vonatkozik.", "Rendszer szerint"),
    "ro": ("Aspect:", "Urmează aspectul macOS sau folosește mereu modul luminos ori întunecat. Se aplică temei native macOS.", "Ca sistemul"),
    "el": ("Εμφάνιση:", "Ακολουθεί την εμφάνιση του macOS ή χρησιμοποιεί πάντα ανοιχτό ή σκούρο. Ισχύει για το εγγενές θέμα macOS.", "Όπως το σύστημα"),
    "tr": ("Görünüm:", "macOS görünümünü izle ya da her zaman Açık veya Koyu kullan. macOS yerel temasında geçerlidir.", "Sistem"),
    "nl": ("Weergave:", "De weergave van macOS volgen, of altijd Licht of Donker gebruiken. Geldt voor het native macOS-thema.", "Systeem"),
    "da": ("Udseende:", "Følg macOS' udseende, eller brug altid lyst eller mørkt. Gælder for det native macOS-tema.", "System"),
    "nb": ("Utseende:", "Følg utseendet i macOS, eller bruk alltid lyst eller mørkt. Gjelder for det innebygde macOS-temaet.", "System"),
    "nn": ("Utsjånad:", "Følg utsjånaden i macOS, eller bruk alltid lyst eller mørkt. Gjeld for det innebygde macOS-temaet.", "System"),
    "ar": ("المظهر:", "اتبع مظهر macOS، أو استخدم الوضع الفاتح أو الداكن دائمًا. ينطبق على سمة macOS الأصلية.", "حسب النظام"),
}

# Issue #304: curated menu titles where the derived (mnemonic-stripped) translation of the
# old title is poor; every other catalog derives "Show"/"Tabs"/"Favorites" automatically.
_MENU_TITLE_FIXES: dict[str, dict[str, str]] = {
    "ar": {"Favorites": "المفضلة"},
    "bg": {"Tabs": "Раздели"},
    "de": {"Favorites": "Favoriten"},
    "it": {"Tabs": "Schede"},
    "ro": {"Favorites": "Favorite"},
    "sr": {"Tabs": "Картице"},
    "sr@latin": {"Tabs": "Kartice", "Favorites": "Omiljeno"},
    "zh_TW": {"Favorites": "我的最愛"},
}
# Existing translations of plain menu titles that still carried a mnemonic.
_MNEMONIC_CLEANUP: dict[str, dict[str, str]] = {
    "de": {"Edit": "Bearbeiten"},
}

_GROUPS: tuple[tuple[tuple[str, ...], dict[str, tuple[str, ...]]], ...] = (
    (APPEARANCE, _APPEARANCE_ROWS),
)


def _build() -> dict[str, dict[str, str]]:
    result: dict[str, dict[str, str]] = {}
    for msgids, rows in _GROUPS:
        for language, row in rows.items():
            result.setdefault(language, {}).update(zip(msgids, row, strict=True))
    return result


TRANSLATIONS: dict[str, dict[str, str]] = _build()
for _language, _fixes in _MENU_TITLE_FIXES.items():
    TRANSLATIONS.setdefault(_language, {}).update(_fixes)

# Issue #304: macOS menu titles carry no mnemonics. The new msgids reuse each catalog's
# translation of the old mnemonic title with the mnemonic removed.
MNEMONIC_FREE_TITLES = {
    "Show": "&Show",
    "Tabs": "&Tabs",
    "Favorites": "F&avorites",
}
_CJK_MNEMONIC_RE = re.compile(r"\s*[(（]&\w[)）]")


def strip_mnemonic(text: str) -> str:
    """Remove a Qt mnemonic: "显示(&S)" -> "显示", "&Anzeigen" -> "Anzeigen"; "&&" stays "&"."""
    text = _CJK_MNEMONIC_RE.sub("", text)
    return text.replace("&&", "\0").replace("&", "").replace("\0", "&").strip()


def _msgstr(text: str, msgid: str) -> str:
    match = re.search(r'^msgid "' + re.escape(msgid) + r'"\nmsgstr ((?:".*"\n)+)', text, re.MULTILINE)
    return _decode(match.group(1)) if match else ""


def derived_translations(text: str) -> dict[str, str]:
    """Translations for MNEMONIC_FREE_TITLES derived from a catalog's existing entries."""
    result = {}
    for new, old in MNEMONIC_FREE_TITLES.items():
        translated = strip_mnemonic(_msgstr(text, old))
        if translated:
            result[new] = translated
    return result

# msgid (single or wrapped) followed by an empty msgstr.
_ENTRY_RE = re.compile(r'^msgid ((?:".*"\n)+)msgstr ""\n', re.MULTILINE)


def _decode(lines: str) -> str:
    return "".join(ast.literal_eval(line) for line in lines.splitlines())


def apply(locale_dir: Path = Path("src/atbcmder/locale")) -> None:
    """Fill the empty msgstrs of these messages in each catalog and recompile its .mo."""
    from scripts.compile_mo import compile_po_to_mo

    for language, curated in TRANSLATIONS.items():
        po_path = locale_dir / language / "LC_MESSAGES" / "atbcmder.po"
        text = po_path.read_text(encoding="utf-8")
        messages = {**derived_translations(text), **curated}

        def fill(match: re.Match[str], messages: dict[str, str] = messages) -> str:
            msgstr = messages.get(_decode(match.group(1)))
            if msgstr is None:
                return match.group(0)
            escaped = msgstr.replace("\\", "\\\\").replace('"', '\\"')
            return f'msgid {match.group(1)}msgstr "{escaped}"\n'

        text = _ENTRY_RE.sub(fill, text)
        for msgid, msgstr in _MNEMONIC_CLEANUP.get(language, {}).items():
            text = re.sub(
                r'^(msgid "' + re.escape(msgid) + r'"\n)msgstr ".*&.*"\n',
                lambda m, v=msgstr: f'{m.group(1)}msgstr "{v}"\n', text, flags=re.MULTILINE,
            )
        po_path.write_text(text, encoding="utf-8")
        compile_po_to_mo(po_path, po_path.with_suffix(".mo"))


if __name__ == "__main__":
    apply()
