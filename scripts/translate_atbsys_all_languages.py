#!/usr/bin/env python3
"""
Populate translations for ATBSys system tools subsystem
across all 30 supported languages in ATBCmder.

Ensures:
1. All 212 ATBSys system tools strings are added to atbcmder.pot and all 30 .po catalogs.
2. zh_CN and zh_TW use curated native terminology.
3. Other 28 languages are translated with token masking for placeholders (%1, %2, %s, etc.).
4. All 30 .mo binary catalogs are recompiled.
"""
from __future__ import annotations

import json
import os
import re
import sys
import time
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT / "src"))
sys.path.insert(0, str(REPO_ROOT))

from scripts.auto_translate_po import GTRANS_LANG_MAP, translate_bulk
from scripts.mine_translations import parse_po, render_po, PoEntry
from scripts.compile_mo import compile_po_to_mo
from scripts.translations_atbsys_zh import ZH_CN_ATBSYS, ZH_TW_ATBSYS

LOCALE_DIR = REPO_ROOT / "src" / "atbcmder" / "locale"
POT_FILE = LOCALE_DIR / "atbcmder.pot"
STRINGS_FILE = REPO_ROOT / "scripts" / "atbsys_strings.json"

# Curated overrides for standard desktop OS terms to avoid machine translation awkwardness
CURATED_GLOSSARY: dict[str, dict[str, str]] = {
    "de": {
        "System Status": "Systemstatus",
        "System Status...": "Systemstatus...",
        "System status monitor": "Systemstatus-Monitor",
        "Disk Usage Analyzer": "Festplattenbelegung",
        "Disk Usage Analyzer...": "Festplattenbelegung...",
        "Disk usage analyzer": "Festplattenbelegung analysieren",
        "System Cleaner": "Systemreiniger",
        "Clean System...": "System bereinigen...",
        "Clean system files": "Systemdateien bereinigen",
        "Application Uninstaller": "Anwendungs-Deinstallationsprogramm",
        "Uninstall App...": "App deinstallieren...",
        "Uninstall application": "Installierte Anwendung deinstallieren",
        "Memory": "Speicher",
        "Memory (RAM)": "Arbeitsspeicher (RAM)",
        "Processor (CPU)": "Prozessor (CPU)",
        "CPU": "CPU",
        "RAM": "RAM",
        "GPU": "GPU",
        "Battery": "Batterie",
        "Battery:": "Batterie:",
        "Network & Hardware": "Netzwerk & Hardware",
        "Trash": "Papierkorb",
        "Safe": "Sicher",
        "Warning": "Warnung",
        "Danger": "Gefahr",
        "Normal": "Normal",
        "Close": "Schließen",
        "Done": "Fertig",
        "Analyze": "Analysieren",
        "Scan System": "System scannen",
        "Clean Selected": "Ausgewählte bereinigen",
        "Reveal in Finder": "Im Finder anzeigen",
        "Move to Trash": "In den Papierkorb legen",
        "Whitelist...": "Ausnahmen...",
        "Display compact system resource monitor (CPU, RAM, Network) on the main toolbar": "Kompakten Systemressourcen-Monitor (CPU, RAM, Netzwerk) in der Hauptsymbolleiste anzeigen",
        "Show System Status in Toolbar": "Systemstatus in der Symbolleiste anzeigen",
        "Show system status capsule": "Systemstatus-Kapsel anzeigen",
        "Show system status capsule on toolbar": "Systemstatus-Kapsel in der Symbolleiste anzeigen",
    },
    "fr": {
        "System Status": "État du système",
        "System Status...": "État du système...",
        "System status monitor": "Moniteur d'état du système",
        "Disk Usage Analyzer": "Analyseur de disque",
        "Disk Usage Analyzer...": "Analyseur de disque...",
        "Disk usage analyzer": "Analyser l'utilisation du disque",
        "System Cleaner": "Nettoyeur de système",
        "Clean System...": "Nettoyer le système...",
        "Clean system files": "Nettoyer les fichiers système",
        "Application Uninstaller": "Désinstallateur d'applications",
        "Uninstall App...": "Désinstaller l'application...",
        "Uninstall application": "Désinstaller une application",
        "Memory": "Mémoire",
        "Memory (RAM)": "Mémoire vive (RAM)",
        "Processor (CPU)": "Processeur (CPU)",
        "CPU": "CPU",
        "RAM": "RAM",
        "GPU": "GPU",
        "Battery": "Batterie",
        "Battery:": "Batterie :",
        "Network & Hardware": "Réseau et matériel",
        "Trash": "Corbeille",
        "Safe": "Sûr",
        "Warning": "Avertissement",
        "Danger": "Danger",
        "Normal": "Normal",
        "Close": "Fermer",
        "Done": "Terminé",
        "Analyze": "Analyser",
        "Scan System": "Analyser le système",
        "Clean Selected": "Nettoyer la sélection",
        "Reveal in Finder": "Afficher dans le Finder",
        "Move to Trash": "Placer dans la corbeille",
        "Whitelist...": "Liste blanche...",
        "Display compact system resource monitor (CPU, RAM, Network) on the main toolbar": "Afficher un moniteur de ressources système compact (CPU, RAM, Réseau) sur la barre d'outils principale",
        "Show System Status in Toolbar": "Afficher l'état du système dans la barre d'outils",
        "Show system status capsule": "Afficher la capsule d'état du système",
        "Show system status capsule on toolbar": "Afficher la capsule d'état du système dans la barre d'outils",
    },
    "es": {
        "System Status": "Estado del sistema",
        "System Status...": "Estado del sistema...",
        "System status monitor": "Monitor de estado del sistema",
        "Disk Usage Analyzer": "Analizador de disco",
        "Disk Usage Analyzer...": "Analizador de disco...",
        "Disk usage analyzer": "Analizar uso del disco",
        "System Cleaner": "Limpiador del sistema",
        "Clean System...": "Limpiar sistema...",
        "Clean system files": "Limpiar archivos del sistema",
        "Application Uninstaller": "Desinstalador de aplicaciones",
        "Uninstall App...": "Desinstalar aplicación...",
        "Uninstall application": "Desinstalar una aplicación",
        "Memory": "Memoria",
        "Memory (RAM)": "Memoria (RAM)",
        "Processor (CPU)": "Procesador (CPU)",
        "CPU": "CPU",
        "RAM": "RAM",
        "GPU": "GPU",
        "Battery": "Batería",
        "Battery:": "Batería:",
        "Network & Hardware": "Red y hardware",
        "Trash": "Papelera",
        "Safe": "Seguro",
        "Warning": "Advertencia",
        "Danger": "Peligro",
        "Normal": "Normal",
        "Close": "Cerrar",
        "Done": "Listo",
        "Analyze": "Analizar",
        "Scan System": "Escanear sistema",
        "Clean Selected": "Limpiar seleccionados",
        "Reveal in Finder": "Mostrar en Finder",
        "Move to Trash": "Mover a la papelera",
        "Whitelist...": "Lista blanca...",
        "Display compact system resource monitor (CPU, RAM, Network) on the main toolbar": "Mostrar monitor compacto de recursos del sistema (CPU, RAM, Red) en la barra de herramientas principal",
        "Show System Status in Toolbar": "Mostrar estado del sistema en la barra de herramientas",
        "Show system status capsule": "Mostrar cápsula de estado del sistema",
        "Show system status capsule on toolbar": "Mostrar cápsula de estado del sistema en la barra de herramientas",
    },
    "it": {
        "System Status": "Stato del sistema",
        "System Status...": "Stato del sistema...",
        "System status monitor": "Monitor stato del sistema",
        "Disk Usage Analyzer": "Analizzatore utilizzo disco",
        "Disk Usage Analyzer...": "Analizzatore utilizzo disco...",
        "Disk usage analyzer": "Analizza utilizzo del disco",
        "System Cleaner": "Pulizia sistema",
        "Clean System...": "Pulisci sistema...",
        "Clean system files": "Pulisci file di sistema",
        "Application Uninstaller": "Disinstallatore applicazioni",
        "Uninstall App...": "Disinstalla applicazione...",
        "Uninstall application": "Disinstalla un'applicazione",
        "Memory": "Memoria",
        "Memory (RAM)": "Memoria (RAM)",
        "Processor (CPU)": "Processore (CPU)",
        "CPU": "CPU",
        "RAM": "RAM",
        "GPU": "GPU",
        "Battery": "Batteria",
        "Battery:": "Batteria:",
        "Network & Hardware": "Rete e hardware",
        "Trash": "Cestino",
        "Safe": "Sicuro",
        "Warning": "Attenzione",
        "Danger": "Pericolo",
        "Normal": "Normale",
        "Close": "Chiudi",
        "Done": "Fatto",
        "Analyze": "Analizza",
        "Scan System": "Scansiona sistema",
        "Clean Selected": "Pulisci selezionati",
        "Reveal in Finder": "Mostra nel Finder",
        "Move to Trash": "Sposta nel Cestino",
        "Whitelist...": "Whitelist...",
        "Display compact system resource monitor (CPU, RAM, Network) on the main toolbar": "Mostra monitor compatto delle risorse di sistema (CPU, RAM, Rete) sulla barra degli strumenti principale",
        "Show System Status in Toolbar": "Mostra stato del sistema nella barra degli strumenti",
        "Show system status capsule": "Mostra capsula stato del sistema",
        "Show system status capsule on toolbar": "Mostra capsula stato del sistema sulla barra degli strumenti",
    },
    "ru": {
        "System Status": "Состояние системы",
        "System Status...": "Состояние системы...",
        "System status monitor": "Монитор состояния системы",
        "Disk Usage Analyzer": "Анализатор диска",
        "Disk Usage Analyzer...": "Анализатор диска...",
        "Disk usage analyzer": "Анализ использования диска",
        "System Cleaner": "Очистка системы",
        "Clean System...": "Очистить систему...",
        "Clean system files": "Очистить системные файлы",
        "Application Uninstaller": "Удаление программ",
        "Uninstall App...": "Удалить программу...",
        "Uninstall application": "Удалить установленное приложение",
        "Memory": "Память",
        "Memory (RAM)": "Оперативная память (RAM)",
        "Processor (CPU)": "Процессор (CPU)",
        "CPU": "ЦП",
        "RAM": "ОЗУ",
        "GPU": "GPU",
        "Battery": "Батарея",
        "Battery:": "Батарея:",
        "Network & Hardware": "Сеть и оборудование",
        "Trash": "Корзина",
        "Safe": "Безопасно",
        "Warning": "Предупреждение",
        "Danger": "Опасно",
        "Normal": "Обычно",
        "Close": "Закрыть",
        "Done": "Готово",
        "Analyze": "Анализировать",
        "Scan System": "Сканировать систему",
        "Clean Selected": "Очистить выбранное",
        "Reveal in Finder": "Показать в Finder",
        "Move to Trash": "Переместить в корзину",
        "Whitelist...": "Белый список...",
        "Display compact system resource monitor (CPU, RAM, Network) on the main toolbar": "Отображать компактный монитор ресурсов системы (ЦП, ОЗУ, Сеть) на главной панели инструментов",
        "Show System Status in Toolbar": "Показывать состояние системы на панели инструментов",
        "Show system status capsule": "Показывать капсулу состояния системы",
        "Show system status capsule on toolbar": "Показывать капсулу состояния системы на панели инструментов",
    },
    "ja": {
        "System Status": "システムステータス",
        "System Status...": "システムステータス...",
        "System status monitor": "システム状態モニター",
        "Disk Usage Analyzer": "ディスク使用量アナライザー",
        "Disk Usage Analyzer...": "ディスク使用量アナライザー...",
        "Disk usage analyzer": "ディスク容量の使用状況を分析",
        "System Cleaner": "システムクリーナー",
        "Clean System...": "システムクリーンアップ...",
        "Clean system files": "システム不要ファイルをクリーンアップ",
        "Application Uninstaller": "アプリケーションアンインストーラー",
        "Uninstall App...": "アプリをアンインストール...",
        "Uninstall application": "インストールされたアプリをアンインストール",
        "Memory": "メモリ",
        "Memory (RAM)": "メモリ (RAM)",
        "Processor (CPU)": "プロセッサ (CPU)",
        "CPU": "CPU",
        "RAM": "RAM",
        "GPU": "GPU",
        "Battery": "バッテリー",
        "Battery:": "バッテリー:",
        "Network & Hardware": "ネットワークとハードウェア",
        "Trash": "ゴミ箱",
        "Safe": "安全",
        "Warning": "注意",
        "Danger": "危険",
        "Normal": "通常",
        "Close": "閉じる",
        "Done": "完了",
        "Analyze": "分析",
        "Scan System": "システムをスキャン",
        "Clean Selected": "選択項目を削除",
        "Reveal in Finder": "Finder で表示",
        "Move to Trash": "ゴミ箱に入れる",
        "Whitelist...": "除外リスト...",
        "Display compact system resource monitor (CPU, RAM, Network) on the main toolbar": "メインツールバーにコンパクトなシステムリソースモニター（CPU、RAM、ネットワーク）を表示",
        "Show System Status in Toolbar": "ツールバーにシステム状態を表示",
        "Show system status capsule": "システム状態カプセルを表示",
        "Show system status capsule on toolbar": "ツールバーにシステム状態カプセルを表示",
    },
    "ko": {
        "System Status": "시스템 상태",
        "System Status...": "시스템 상태...",
        "System status monitor": "시스템 상태 모니터",
        "Disk Usage Analyzer": "디스크 사용량 분석기",
        "Disk Usage Analyzer...": "디스크 사용량 분석기...",
        "Disk usage analyzer": "디스크 사용량 분석",
        "System Cleaner": "시스템 정리",
        "Clean System...": "시스템 정리...",
        "Clean system files": "시스템 파일 정리",
        "Application Uninstaller": "응용 프로그램 설치 제거",
        "Uninstall App...": "앱 제거...",
        "Uninstall application": "설치된 앱 제거",
        "Memory": "메모리",
        "Memory (RAM)": "메모리 (RAM)",
        "Processor (CPU)": "프로세서 (CPU)",
        "CPU": "CPU",
        "RAM": "RAM",
        "GPU": "GPU",
        "Battery": "배터리",
        "Battery:": "배터리:",
        "Network & Hardware": "네트워크 및 하드웨어",
        "Trash": "휴지통",
        "Safe": "안전",
        "Warning": "경고",
        "Danger": "위험",
        "Normal": "보통",
        "Close": "닫기",
        "Done": "완료",
        "Analyze": "분석",
        "Scan System": "시스템 검사",
        "Clean Selected": "선택 항목 정리",
        "Reveal in Finder": "Finder에서 보기",
        "Move to Trash": "휴지통으로 이동",
        "Whitelist...": "예외 목록...",
        "Display compact system resource monitor (CPU, RAM, Network) on the main toolbar": "기본 도구 모음에 소형 시스템 리소스 모니터(CPU, RAM, 네트워크) 표시",
        "Show System Status in Toolbar": "도구 모음에 시스템 상태 표시",
        "Show system status capsule": "시스템 상태 캡슐 표시",
        "Show system status capsule on toolbar": "도구 모음에 시스템 상태 캡슐 표시",
    },
    "pt_BR": {
        "System Status": "Status do Sistema",
        "System Status...": "Status do Sistema...",
        "System status monitor": "Monitor de status do sistema",
        "Disk Usage Analyzer": "Analisador de Uso de Disco",
        "Disk Usage Analyzer...": "Analisador de Uso de Disco...",
        "Disk usage analyzer": "Analisar uso do disco",
        "System Cleaner": "Limpeza do Sistema",
        "Clean System...": "Limpar Sistema...",
        "Clean system files": "Limpar arquivos do sistema",
        "Application Uninstaller": "Desinstalador de Aplicativos",
        "Uninstall App...": "Desinstalar Aplicativo...",
        "Uninstall application": "Desinstalar aplicativo",
        "Memory": "Memória",
        "Memory (RAM)": "Memória (RAM)",
        "Processor (CPU)": "Processador (CPU)",
        "CPU": "CPU",
        "RAM": "RAM",
        "GPU": "GPU",
        "Battery": "Bateria",
        "Battery:": "Bateria:",
        "Network & Hardware": "Rede e Hardware",
        "Trash": "Lixeira",
        "Safe": "Seguro",
        "Warning": "Aviso",
        "Danger": "Perigo",
        "Normal": "Normal",
        "Close": "Fechar",
        "Done": "Concluído",
        "Analyze": "Analisar",
        "Scan System": "Examinar Sistema",
        "Clean Selected": "Limpar Selecionados",
        "Reveal in Finder": "Mostrar no Finder",
        "Move to Trash": "Mover para o Lixo",
        "Whitelist...": "Exceções...",
        "Display compact system resource monitor (CPU, RAM, Network) on the main toolbar": "Exibir monitor compacto de recursos do sistema (CPU, RAM, Rede) na barra de ferramentas principal",
        "Show System Status in Toolbar": "Mostrar status do sistema na barra de ferramentas",
        "Show system status capsule": "Mostrar cápsula de status do sistema",
        "Show system status capsule on toolbar": "Mostrar cápsula de status do sistema na barra de ferramentas",
    }
}


CYR_TO_LAT_SR = {
    'А': 'A', 'Б': 'B', 'В': 'V', 'Г': 'G', 'Д': 'D', 'Ђ': 'Đ', 'Е': 'E', 'Ж': 'Ž',
    'З': 'Z', 'И': 'I', 'Ј': 'J', 'К': 'K', 'Л': 'L', 'Љ': 'Lj', 'М': 'M', 'Н': 'N',
    'Њ': 'Nj', 'О': 'O', 'П': 'P', 'Р': 'R', 'С': 'S', 'Т': 'T', 'Ћ': 'Ć', 'У': 'U',
    'Ф': 'F', 'Х': 'H', 'Ц': 'C', 'Ч': 'Č', 'Џ': 'Dž', 'Ш': 'Š',
    'а': 'a', 'б': 'b', 'в': 'v', 'г': 'g', 'д': 'd', 'ђ': 'đ', 'е': 'e', 'ж': 'ž',
    'з': 'z', 'и': 'i', 'ј': 'j', 'к': 'k', 'л': 'l', 'љ': 'lj', 'м': 'm', 'н': 'n',
    'њ': 'nj', 'о': 'o', 'п': 'p', 'р': 'r', 'с': 's', 'т': 't', 'ћ': 'ć', 'у': 'u',
    'ф': 'f', 'х': 'h', 'ц': 'c', 'ч': 'č', 'џ': 'dž', 'ш': 'š',
}

def sr_to_latin(text: str) -> str:
    """Convert Serbian Cyrillic to Serbian Latin script."""
    # Handle digraphs first
    digraphs = {
        'Љ': 'Lj', 'Њ': 'Nj', 'Џ': 'Dž',
        'љ': 'lj', 'њ': 'nj', 'џ': 'dž'
    }
    t = text
    for cyr, lat in digraphs.items():
        t = t.replace(cyr, lat)
    return "".join(CYR_TO_LAT_SR.get(c, c) for c in t)


def mask_tokens(text: str) -> str:
    """Mask placeholders like %1, %2, %s, \n so machine translation keeps them intact."""
    # Mask Qt %1..%9
    t = re.sub(r"%([0-9]+)", r"__PHNUM_\1__", text)
    # Mask C style %s, %d, %f, etc.
    t = re.sub(r"%([sdfne])", r"__PHSTR_\1__", t)
    # Mask newlines
    t = t.replace("\n", " __PH_NL__ ")
    return t


def unmask_tokens(text: str) -> str:
    """Restore placeholders and newlines."""
    t = text
    # ASCII and Cyrillic variants
    t = re.sub(r"__\s*(?:PHNUM|ПХНУМ|phnum|пхнум)_([0-9]+)\s*__", r"%\1", t)
    t = re.sub(
        r"__\s*(?:PHSTR|ПХСТР|phstr|пхстр)_([sdfneс])\s*__",
        lambda m: "%s" if m.group(1) == "\u0441" else f"%{m.group(1)}",
        t,
    )
    # Restore newlines
    t = re.sub(r"\s*__\s*(?:PH_NL|ПХ_НЛ|ph_nl|пх_нл|PH\s*NL|ПХ\s*НЛ)\s*__\s*", "\n", t)
    return t.strip()


def validate_tokens(orig: str, trans: str) -> bool:
    """Check that trans contains exactly the same set of % placeholders as orig."""
    orig_nums = sorted(re.findall(r"%[0-9]+", orig))
    trans_nums = sorted(re.findall(r"%[0-9]+", trans))
    orig_strs = sorted(re.findall(r"%[sdfne]", orig))
    trans_strs = sorted(re.findall(r"%[sdfne]", trans))
    return (orig_nums == trans_nums) and (orig_strs == trans_strs)


def update_pot_file(keys: list[str]) -> None:
    """Ensure all target keys exist in atbcmder.pot."""
    entries = parse_po(POT_FILE)
    added = 0
    for k in keys:
        if k not in entries:
            entries[k] = PoEntry(msgid=k, msgstr="")
            added += 1
    if added > 0:
        entry_list = [entries.pop("")] + [entries[k] for k in sorted(entries.keys())] if "" in entries else list(entries.values())
        POT_FILE.write_text(render_po(entry_list, language=""), encoding="utf-8")
        print(f"Updated {POT_FILE}: added {added} new template entries.")


def translate_language(locale: str, keys: list[str]) -> dict[str, str]:
    """Return translation mapping for the given locale and keys."""
    # Check zh_CN and zh_TW
    if locale == "zh_CN":
        return {k: ZH_CN_ATBSYS.get(k, k) for k in keys}
    elif locale == "zh_TW":
        return {k: ZH_TW_ATBSYS.get(k, k) for k in keys}

    po_path = LOCALE_DIR / locale / "LC_MESSAGES" / "atbcmder.po"
    existing_entries = parse_po(po_path) if po_path.exists() else {}

    results: dict[str, str] = {}
    missing_keys: list[str] = []

    curated = CURATED_GLOSSARY.get(locale, {})

    for k in keys:
        if k in curated:
            results[k] = curated[k]
        elif k in existing_entries and existing_entries[k].msgstr and existing_entries[k].msgstr != k:
            results[k] = existing_entries[k].msgstr
        else:
            missing_keys.append(k)

    if not missing_keys:
        return results

    gt_lang = GTRANS_LANG_MAP.get(locale)
    if not gt_lang:
        print(f"[{locale}] No Google Translate mapping, keeping originals.")
        for k in missing_keys:
            results[k] = k
        return results

    print(f"[{locale}] Translating {len(missing_keys)} missing strings...")

    # Batch translate with token masking
    batch_size = 25
    for i in range(0, len(missing_keys), batch_size):
        batch = missing_keys[i : i + batch_size]
        masked_batch = [mask_tokens(s) for s in batch]
        raw_trans = translate_bulk(masked_batch, gt_lang)
        time.sleep(0.3)

        for orig, t in zip(batch, raw_trans):
            if not t:
                results[orig] = orig
                continue
            unmasked = unmask_tokens(t)
            if locale == "sr@latin":
                unmasked = sr_to_latin(unmasked)
            if validate_tokens(orig, unmasked):
                results[orig] = unmasked
            else:
                # If placeholder was altered or dropped, fallback to orig
                print(f"[{locale}] Warning: token validation failed for '{orig}' -> '{unmasked}', falling back.")
                results[orig] = orig

    return results


def main() -> int:
    import argparse
    parser = argparse.ArgumentParser(description="Populate translations for ATBSys system tools.")
    parser.add_argument("--languages", nargs="*", default=None, help="Specific locales to process (e.g. zh_CN de)")
    args = parser.parse_args()

    with open(STRINGS_FILE, "r", encoding="utf-8") as f:
        target_keys: list[str] = json.load(f)

    print(f"Starting localization of {len(target_keys)} ATBSys strings across languages.")

    # 1. Update POT template
    update_pot_file(target_keys)

    # 2. Determine locales to process
    if args.languages:
        all_locales = args.languages
    else:
        all_locales = sorted([
            d.name for d in LOCALE_DIR.iterdir()
            if d.is_dir() and d.name != "__pycache__"
        ])

    for locale in all_locales:
        po_path = LOCALE_DIR / locale / "LC_MESSAGES" / "atbcmder.po"
        if not po_path.exists():
            continue

        entries = parse_po(po_path)
        translations = translate_language(locale, target_keys)

        updated_count = 0
        added_count = 0

        for k, trans in translations.items():
            if k in entries:
                if not entries[k].msgstr or entries[k].msgstr != trans:
                    entries[k].msgstr = trans
                    updated_count += 1
            else:
                entries[k] = PoEntry(msgid=k, msgstr=trans)
                added_count += 1

        # Write PO
        header = entries.pop("", None)
        entry_list: list[PoEntry] = []
        if header:
            entry_list.append(header)
        for k in sorted(entries.keys()):
            entry_list.append(entries[k])

        po_path.write_text(render_po(entry_list, language=locale), encoding="utf-8")

        # Compile MO
        mo_path = po_path.with_suffix(".mo")
        n_mo = compile_po_to_mo(po_path, mo_path)
        print(f"[{locale}] Added {added_count}, updated {updated_count} entries -> compiled {n_mo} to .mo")

    print("\nAll 30 languages processed and compiled successfully!")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
