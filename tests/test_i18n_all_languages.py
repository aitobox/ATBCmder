"""
Tests for comprehensive multi-language i18n support across all locales.
"""
from __future__ import annotations

import gettext
from pathlib import Path
import pytest

from atbcmder.core.i18n import (
    get_language_native_name,
    list_available_languages,
    safe_tr,
    set_language,
    tr,
)

LOCALE_DIR = Path(__file__).resolve().parent.parent / "src" / "atbcmder" / "locale"


@pytest.fixture(autouse=True)
def reset_locale_after_test():
    """Ensure locale is restored to English after each test."""
    yield
    set_language("en")


def test_all_languages_loadable():
    """Every locale directory with atbcmder.po must have a valid, loadable atbcmder.mo."""
    all_locales = [
        d.name for d in LOCALE_DIR.iterdir()
        if d.is_dir() and d.name != "__pycache__" and (d / "LC_MESSAGES" / "atbcmder.po").exists()
    ]
    assert len(all_locales) >= 30, f"Expected at least 30 languages, found {len(all_locales)}"

    for loc in all_locales:
        mo_path = LOCALE_DIR / loc / "LC_MESSAGES" / "atbcmder.mo"
        assert mo_path.exists(), f"Compiled MO missing for {loc}"
        try:
            t = gettext.translation("atbcmder", localedir=str(LOCALE_DIR), languages=[loc])
            assert t is not None
        except Exception as e:
            pytest.fail(f"Failed to load gettext translation for {loc}: {e}")


def test_tier1_languages_image_editor_translations():
    """Tier-1 international languages must have polished, accurate Image Editor translations."""
    expectations = {
        "ja": {
            "Image Editor": "画像エディター",
            "Crop & Transform": "トリミングと変形",
            "Aspect Ratio:": "アスペクト比:",
            "Freeform": "自由比率",
            "Portrait Beautify": "美肌補正",
            "2x HD Upscale": "2倍超解像拡大",
            "Tiled Anti-Copy": "複製防止（全面タイル）",
            "Confidential Stamp": "社外秘スタンプ",
            "Smart Box": "スマート矩形選択",
            "Undo": "元に戻す",
            "Redo": "やり直し",
        },
        "de": {
            "Image Editor": "Bildeditor",
            "Crop & Transform": "Zuschneiden & Transformieren",
            "Aspect Ratio:": "Seitenverhältnis:",
            "Freeform": "Freies Format",
            "Portrait Beautify": "Porträt verschönern",
            "2x HD Upscale": "2x HD-Hochskalierung",
            "Tiled Anti-Copy": "Kopierschutz-Kachelung",
            "Confidential Stamp": "Vertraulich-Stempel",
            "Smart Box": "Intelligenter Rahmen",
            "Undo": "Rückgängig",
            "Redo": "Wiederholen",
        },
        "fr": {
            "Image Editor": "Éditeur d'images",
            "Crop & Transform": "Recadrer et transformer",
            "Aspect Ratio:": "Format d'image :",
            "Freeform": "Format libre",
            "Portrait Beautify": "Embellissement de portrait",
            "2x HD Upscale": "Agrandissement HD 2x",
            "Tiled Anti-Copy": "Protection anti-copie en mosaïque",
            "Confidential Stamp": "Tampon confidentiel",
            "Smart Box": "Cadre intelligent",
            "Undo": "Annuler",
            "Redo": "Rétablir",
        },
        "ru": {
            "Image Editor": "Редактор изображений",
            "Crop & Transform": "Кадрирование и трансформация",
            "Aspect Ratio:": "Соотношение сторон:",
            "Freeform": "Произвольный размер",
            "Portrait Beautify": "Ретушь портрета",
            "2x HD Upscale": "2x HD масштабирование",
            "Tiled Anti-Copy": "Защита от копирования (плиткой)",
            "Confidential Stamp": "Штамп «Конфиденциально»",
            "Smart Box": "Умная рамка",
            "Undo": "Отменить",
            "Redo": "Повторить",
        },
        "es": {
            "Image Editor": "Editor de imágenes",
            "Crop & Transform": "Recortar y transformar",
            "Aspect Ratio:": "Relación de aspecto:",
            "Freeform": "Formato libre",
            "Portrait Beautify": "Embellecimiento de retrato",
            "2x HD Upscale": "Ampliación HD 2x",
            "Tiled Anti-Copy": "Protección anticopia en mosaico",
            "Confidential Stamp": "Sello confidencial",
            "Smart Box": "Recuadro inteligente",
            "Undo": "Deshacer",
            "Redo": "Rehacer",
        },
        "ko": {
            "Image Editor": "이미지 편집기",
            "Crop & Transform": "자르기 및 변形" if False else "자르기 및 변형",
            "Aspect Ratio:": "가로세로 비율:",
            "Freeform": "자유 비율",
            "Portrait Beautify": "인물 보정",
            "2x HD Upscale": "2배 초고해상도 확대",
            "Tiled Anti-Copy": "복제 방지(전체 바둑판식)",
            "Confidential Stamp": "기밀 문서 스탬프",
            "Smart Box": "스마트 영역 선택",
            "Undo": "실행 취소",
            "Redo": "다시 실행",
        },
        "zh_CN": {
            "Image Editor": "图片编辑器",
            "Crop & Transform": "裁剪与变换",
            "Aspect Ratio:": "宽高比:",
            "Freeform": "自由比例",
            "Portrait Beautify": "人像美化",
            "2x HD Upscale": "2倍超清放大",
            "Tiled Anti-Copy": "平铺防盗",
            "Confidential Stamp": "机密印章",
            "Smart Box": "智能框选",
            "Undo": "撤销",
            "Redo": "重做",
        },
        "zh_TW": {
            "Image Editor": "圖片編輯器",
            "Crop & Transform": "裁剪與變換",
            "Aspect Ratio:": "長寬比:",
            "Freeform": "自由比例",
            "Portrait Beautify": "人像美化",
            "2x HD Upscale": "2倍超高畫質放大",
            "Tiled Anti-Copy": "平鋪防盜",
            "Confidential Stamp": "機密印章",
            "Smart Box": "智慧框選",
            "Undo": "復原",
            "Redo": "重做",
        },
    }

    for lang, terms in expectations.items():
        t = gettext.translation("atbcmder", localedir=str(LOCALE_DIR), languages=[lang])
        for eng, expected in terms.items():
            actual = t.gettext(eng)
            assert actual == expected, f"[{lang}] Expected '{expected}' for '{eng}', got '{actual}'"


def test_safe_tr_no_crashes_across_all_languages():
    """Verify safe_tr with placeholders behaves stably without raising across all languages."""
    available = list_available_languages()
    for lang in available:
        set_language(lang)
        # Single string placeholder
        res1 = safe_tr("Filter failed: %s", "TestError")
        assert "TestError" in res1

        # Integer placeholder
        res2 = safe_tr("Annotations (%d)", 42)
        assert "42" in res2

        # Multiple placeholders
        res3 = safe_tr("Copied %s files to %s", 10, "/tmp")
        assert "10" in res3 and "/tmp" in res3


def test_native_language_names_available():
    """All detected languages should have native names in our mapping."""
    available = list_available_languages()
    for lang in available:
        name = get_language_native_name(lang)
        assert len(name) > 0, f"Native name missing for language '{lang}'"


def test_tier1_languages_core_features_and_commands():
    """Verify Directory Sync, Panel Layout, Hotkeys and Core Features across Tier-1 languages."""
    expectations = {
        "zh_CN": {
            "Synchronize Directories": "同步目录",
            "Start Synchronization": "开始同步",
            "Close Locked Tab": "关闭锁定的标签页",
            "Activity Monitor": "活动监视器",
            "Filter": "筛选",
            "Activate Tab By Index 1": "切换到标签页 1",
            "Horizontal File Panels": "水平排列双面板",
            "Wrap Text": "自动换行",
            "Calculate Space": "计算占用空间",
            "Show As Hexadecimal": "以十六进制模式显示",
            "Classic": "经典风格",
            "macOS Native (Stylish)": "macOS 原生精致风格",
        },
        "zh_TW": {
            "Synchronize Directories": "同步目錄",
            "Start Synchronization": "開始同步",
            "Close Locked Tab": "關閉鎖定的分頁",
            "Activity Monitor": "活動監視器",
            "Filter": "篩選",
            "Activate Tab By Index 1": "切換至分頁 1",
            "Horizontal File Panels": "水平排列雙面板",
            "Wrap Text": "自動換行",
            "Calculate Space": "計算佔用空間",
            "Show As Hexadecimal": "以十六進位模式顯示",
            "Classic": "經典風格",
            "macOS Native (Stylish)": "macOS 原生精緻風格",
        },
        "ja": {
            "Synchronize Directories": "ディレクトリの同期",
            "Start Synchronization": "同期を開始",
            "Close Locked Tab": "ロックされたタブを閉じる",
            "Activity Monitor": "アクティビティモニタ",
            "Filter": "フィルター",
            "ShowContextMenu": "コンテキストメニューを表示",
            "CancelFileOperation": "ファイル操作を中止",
        },
        "de": {
            "Synchronize Directories": "Verzeichnisse synchronisieren",
            "Start Synchronization": "Synchronisation starten",
            "Close Locked Tab": "Gesperrten Tab schließen",
            "Activity Monitor": "Aktivitätsanzeige",
            "Filter": "Filter",
            "ShowContextMenu": "Kontextmenü anzeigen",
            "SaveFilePosition": "Dateiposition speichern",
        },
        "fr": {
            "Synchronize Directories": "Synchroniser les dossiers",
            "Start Synchronization": "Démarrer la synchronisation",
            "Close Locked Tab": "Fermer l'onglet verrouillé",
            "Activity Monitor": "Moniteur d'activité",
            "Filter": "Filtrer",
            "ShowContextMenu": "Afficher le menu contextuel",
        },
        "ru": {
            "Synchronize Directories": "Синхронизация каталогов",
            "Start Synchronization": "Начать синхронизацию",
            "Close Locked Tab": "Закрыть заблокированную вкладку",
            "Activity Monitor": "Мониторинг активности",
            "Filter": "Фильтр",
            "ShowContextMenu": "Показать контекстное меню",
        },
        "es": {
            "Synchronize Directories": "Sincronizar directorios",
            "Start Synchronization": "Iniciar sincronización",
            "Close Locked Tab": "Cerrar pestaña bloqueada",
            "Activity Monitor": "Monitor de actividad",
            "Filter": "Filtrar",
            "ShowContextMenu": "Mostrar menú contextual",
        },
        "ko": {
            "Synchronize Directories": "디렉터리 동기化" if False else "디렉터리 동기화",
            "Start Synchronization": "동기화 시작",
            "Close Locked Tab": "잠긴 탭 닫기",
            "Activity Monitor": "활성 상태 보기",
            "Filter": "필터",
            "ShowContextMenu": "컨텍스트 메뉴 표시",
        },
    }

    for lang, terms in expectations.items():
        t = gettext.translation("atbcmder", localedir=str(LOCALE_DIR), languages=[lang])
        for eng, expected in terms.items():
            actual = t.gettext(eng)
            assert actual == expected, f"[{lang}] Expected '{expected}' for '{eng}', got '{actual}'"
