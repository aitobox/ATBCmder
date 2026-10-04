#!/usr/bin/env python3
"""
Generate and apply Module 4 translations:
Universal Viewer, Text Editor, Side-by-Side Diff Viewer,
Image Editor & Annotations, and System Tools (Cleaner, Uninstaller, System Status).
"""
import sys
import re
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

import polib
from scripts.compile_mo import compile_po_to_mo
from scripts.sync_all_translations import validate_and_fix_placeholders
from scripts.glossary_data import CURATED_TRANSLATIONS

tier1 = ["zh_CN", "zh_TW", "ja", "ko", "de", "fr", "ru", "es"]

M4_POLISHED = {
    # Units & Time
    " ms": {
        "zh_CN": " 毫秒",
        "zh_TW": " 毫秒",
        "ja": " ミリ秒",
        "ko": " ms",
        "de": " ms",
        "fr": " ms",
        "ru": " мс",
        "es": " ms"
    },
    "% of Total": {
        "zh_CN": "% 占比",
        "zh_TW": "% 佔比",
        "ja": "全体の %",
        "ko": "전체 대비 %",
        "de": "% der Gesamtmenge",
        "fr": "% du total",
        "ru": "% от общего числа",
        "es": "% del total"
    },
    "%1 Second": {
        "zh_CN": "%1 秒",
        "zh_TW": "%1 秒",
        "ja": "%1 秒",
        "ko": "%1초",
        "de": "%1 Sekunde",
        "fr": "%1 seconde",
        "ru": "%1 секунда",
        "es": "%1 segundo"
    },
    "%1 Seconds": {
        "zh_CN": "%1 秒",
        "zh_TW": "%1 秒",
        "ja": "%1 秒",
        "ko": "%1초",
        "de": "%1 Sekunden",
        "fr": "%1 secondes",
        "ru": "%1 секунд",
        "es": "%1 segundos"
    },
    "%1 applications": {
        "zh_CN": "%1 个应用程序",
        "zh_TW": "%1 個應用程式",
        "ja": "%1 個のアプリケーション",
        "ko": "%1개 애플리케이션",
        "de": "%1 Anwendungen",
        "fr": "%1 applications",
        "ru": "%1 приложений",
        "es": "%1 aplicaciones"
    },
    "Application": {
        "zh_CN": "应用程序",
        "zh_TW": "應用程式",
        "ja": "アプリケーション",
        "ko": "애플리케이션",
        "de": "Anwendung",
        "fr": "Application",
        "ru": "Приложение",
        "es": "Aplicación"
    },
    "No application selected": {
        "zh_CN": "未选择应用程序",
        "zh_TW": "未選取應用程式",
        "ja": "アプリケーションが選択されていません",
        "ko": "선택된 애플리케이션 없음",
        "de": "Keine Anwendung ausgewählt",
        "fr": "Aucune application sélectionnée",
        "ru": "Приложение не выбрано",
        "es": "Ninguna aplicación seleccionada"
    },
    "Free": {
        "zh_CN": "可用",
        "zh_TW": "可用",
        "ja": "空き",
        "ko": "여유",
        "de": "Frei",
        "fr": "Libre",
        "ru": "Свободно",
        "es": "Libre"
    },
    "Free:": {
        "zh_CN": "可用:",
        "zh_TW": "可用:",
        "ja": "空き:",
        "ko": "여유:",
        "de": "Frei:",
        "fr": "Libre :",
        "ru": "Свободно:",
        "es": "Libre:"
    },
    "Used": {
        "zh_CN": "已用",
        "zh_TW": "已使用",
        "ja": "使用中",
        "ko": "사용 중",
        "de": "Belegt",
        "fr": "Utilisé",
        "ru": "Занято",
        "es": "Usado"
    },
    "Used:": {
        "zh_CN": "已用:",
        "zh_TW": "已使用:",
        "ja": "使用中:",
        "ko": "사용 중:",
        "de": "Belegt:",
        "fr": "Utilisé :",
        "ru": "Занято:",
        "es": "Usado:"
    },
    "Usage": {
        "zh_CN": "使用率",
        "zh_TW": "使用率",
        "ja": "使用率",
        "ko": "사용률",
        "de": "Auslastung",
        "fr": "Utilisation",
        "ru": "Использование",
        "es": "Uso"
    },

    # Media Playback
    "Play": {
        "zh_CN": "播放",
        "zh_TW": "播放",
        "ja": "再生",
        "ko": "재생",
        "de": "Wiedergabe",
        "fr": "Lecture",
        "ru": "Воспроизведение",
        "es": "Reproducir"
    },
    "Playing": {
        "zh_CN": "正在播放",
        "zh_TW": "播放中",
        "ja": "再生中",
        "ko": "재생 중",
        "de": "Wiedergabe...",
        "fr": "Lecture en cours",
        "ru": "Воспроизводится",
        "es": "Reproduciendo"
    },
    "Play in background": {
        "zh_CN": "后台播放",
        "zh_TW": "背景播放",
        "ja": "バックグラウンド再生",
        "ko": "백그라운드에서 재생",
        "de": "Im Hintergrund abspielen",
        "fr": "Lire en arrière-plan",
        "ru": "Фоновое воспроизведение",
        "es": "Reproducir en segundo plano"
    },
    "Play/Pause Slideshow": {
        "zh_CN": "播放/暂停幻灯片",
        "zh_TW": "播放/暫停投影片",
        "ja": "スライドショーの再生/一時停止",
        "ko": "슬라이드 쇼 재생/일시 중지",
        "de": "Diashow abspielen/pausieren",
        "fr": "Lecture/pause du diaporama",
        "ru": "Воспроизведение/пауза слайд-шоу",
        "es": "Reproducir/Pausar presentación"
    },
    "Previous Track": {
        "zh_CN": "上一首",
        "zh_TW": "上一首",
        "ja": "前のトラック",
        "ko": "이전 트랙",
        "de": "Vorheriger Titel",
        "fr": "Piste précédente",
        "ru": "Предыдущий трек",
        "es": "Pista anterior"
    },
    "Next Track": {
        "zh_CN": "下一首",
        "zh_TW": "下一首",
        "ja": "次のトラック",
        "ko": "다음 트랙",
        "de": "Nächster Titel",
        "fr": "Piste suivante",
        "ru": "Следующий трек",
        "es": "Pista siguiente"
    },

    # Universal Viewer Controls & View Modes
    "Toggle Tail Mode (F5)": {
        "zh_CN": "切换实时监听模式 (F5)",
        "zh_TW": "切換即時追蹤模式 (F5)",
        "ja": "追尾モードの切り替え (F5)",
        "ko": "실시간 추적(Tail) 모드 전환 (F5)",
        "de": "Tail-Modus umschalten (F5)",
        "fr": "Basculer le mode suivi (Tail) (F5)",
        "ru": "Переключить режим слежения (Tail) (F5)",
        "es": "Alternar modo seguimiento (Tail) (F5)"
    },
    "Tail (F5)": {
        "zh_CN": "实时监听 (F5)",
        "zh_TW": "即時追蹤 (F5)",
        "ja": "追尾 (F5)",
        "ko": "실시간 추적 (F5)",
        "de": "Tail (F5)",
        "fr": "Suivi (F5)",
        "ru": "Слежение (F5)",
        "es": "Seguimiento (F5)"
    },
    "Tail mode active (auto-refresh)": {
        "zh_CN": "实时追踪模式已激活 (自动刷新)",
        "zh_TW": "即時追蹤模式已啟用 (自動重新整理)",
        "ja": "追尾モード有効 (自動更新)",
        "ko": "실시간 추적 모드 활성화 (자동 새로고침)",
        "de": "Tail-Modus aktiv (automatische Aktualisierung)",
        "fr": "Mode suivi actif (rafraîchissement auto)",
        "ru": "Режим слежения активен (автообновление)",
        "es": "Modo seguimiento activo (actualización auto)"
    },
    "Fit": {
        "zh_CN": "适应窗口",
        "zh_TW": "符合視窗",
        "ja": "ウィンドウに合わせる",
        "ko": "창에 맞춤",
        "de": "Einpassen",
        "fr": "Adapter à la fenêtre",
        "ru": "По размеру окна",
        "es": "Ajustar a la ventana"
    },
    "Fit height": {
        "zh_CN": "适应高度",
        "zh_TW": "符合高度",
        "ja": "高さに合わせる",
        "ko": "높이에 맞춤",
        "de": "An Höhe anpassen",
        "fr": "Ajuster à la hauteur",
        "ru": "По высоте",
        "es": "Ajustar a la altura"
    },
    "Fit width": {
        "zh_CN": "适应宽度",
        "zh_TW": "符合寬度",
        "ja": "幅に合わせる",
        "ko": "너비에 맞춤",
        "de": "An Breite anpassen",
        "fr": "Ajuster à la largeur",
        "ru": "По ширине",
        "es": "Ajustar a la anchura"
    },
    "Single Page": {
        "zh_CN": "单页模式",
        "zh_TW": "單頁模式",
        "ja": "単一ページ",
        "ko": "단일 페이지",
        "de": "Einzelseite",
        "fr": "Page unique",
        "ru": "Одна страница",
        "es": "Página única"
    },
    "Two-Page Spread View": {
        "zh_CN": "双页并排视图",
        "zh_TW": "雙頁並排檢視",
        "ja": "見開き2ページ表示",
        "ko": "두 페이지 맞쪽 보기",
        "de": "Zweiseitige Doppelseitenansicht",
        "fr": "Affichage double page",
        "ru": "Двухстраничный разворот",
        "es": "Vista de doble página"
    },
    "Toggle Single Page / Continuous Scroll": {
        "zh_CN": "切换单页 / 连续滚动",
        "zh_TW": "切換單頁 / 連續捲動",
        "ja": "単一ページ / 連続スクロールの切り替え",
        "ko": "단일 페이지 / 연속 스크롤 전환",
        "de": "Einzelseite / Fortlaufend scrollen umschalten",
        "fr": "Basculer entre page unique et défilement continu",
        "ru": "Переключить одну страницу / непрерывную прокрутку",
        "es": "Alternar página única / desplazamiento continuo"
    },
    "Toggle Fullscreen (F11 / Alt+Enter)": {
        "zh_CN": "切换全屏 (F11 / Alt+Enter)",
        "zh_TW": "切換全螢幕 (F11 / Alt+Enter)",
        "ja": "全画面表示の切り替え (F11 / Alt+Enter)",
        "ko": "전체 화면 전환 (F11 / Alt+Enter)",
        "de": "Vollbild umschalten (F11 / Alt+Enter)",
        "fr": "Plein écran (F11 / Alt+Enter)",
        "ru": "Полноэкранный режим (F11 / Alt+Enter)",
        "es": "Alternar pantalla completa (F11 / Alt+Enter)"
    },
    "Toggle Sidebar (Bookmarks, Thumbnails, Search)": {
        "zh_CN": "切换侧边栏 (书签、缩略图、搜索)",
        "zh_TW": "切換側邊欄 (書籤、縮圖、搜尋)",
        "ja": "サイドバーの切り替え (ブックマーク、サムネイル、検索)",
        "ko": "사이드바 전환 (책갈피, 축소판, 검색)",
        "de": "Seitenleiste umschalten (Lesezeichen, Miniaturansichten, Suche)",
        "fr": "Basculer le volet latéral (Signets, miniatures, recherche)",
        "ru": "Боковая панель (Закладки, миниатюры, поиск)",
        "es": "Alternar barra lateral (Marcadores, miniaturas, búsqueda)"
    },
    "Switch to Hex Mode (2)": {
        "zh_CN": "切换到十六进制模式 (2)",
        "zh_TW": "切換至十六進位模式 (2)",
        "ja": "16進モードに切り替え (2)",
        "ko": "16진수 모드로 전환 (2)",
        "de": "In Hex-Modus wechseln (2)",
        "fr": "Passer en mode hexadécimal (2)",
        "ru": "Переключить в hex-режим (2)",
        "es": "Cambiar a modo hexadecimal (2)"
    },
    "Switch to Text Mode (1)": {
        "zh_CN": "切换到文本模式 (1)",
        "zh_TW": "切換至文字模式 (1)",
        "ja": "テキストモードに切り替え (1)",
        "ko": "텍스트 모드로 전환 (1)",
        "de": "In Text-Modus wechseln (1)",
        "fr": "Passer en mode texte (1)",
        "ru": "Переключить в текстовый режим (1)",
        "es": "Cambiar a modo texto (1)"
    },
    "Thumbnails": {
        "zh_CN": "缩略图",
        "zh_TW": "縮圖",
        "ja": "サムネイル",
        "ko": "축소판",
        "de": "Miniaturansichten",
        "fr": "Miniatures",
        "ru": "Миниатюры",
        "es": "Miniaturas"
    },
    "Zoom Slider": {
        "zh_CN": "缩放滑块",
        "zh_TW": "縮放滑桿",
        "ja": "ズームスライダー",
        "ko": "확대/축소 슬라이더",
        "de": "Zoom-Schieberegler",
        "fr": "Curseur de zoom",
        "ru": "Ползунок масштаба",
        "es": "Control de zoom"
    },
    "Zoom Preset (Ctrl + Wheel)": {
        "zh_CN": "预设缩放 (Ctrl + 滚轮)",
        "zh_TW": "預設縮放 (Ctrl + 滾輪)",
        "ja": "ズームプリセット (Ctrl + ホイール)",
        "ko": "배율 프리셋 (Ctrl + 휠)",
        "de": "Zoom-Voreinstellung (Strg + Mausrad)",
        "fr": "Préréglage de zoom (Ctrl + molette)",
        "ru": "Предустановка масштаба (Ctrl + колесико)",
        "es": "Preajuste de zoom (Ctrl + rueda)"
    },
    "Next Slide": {
        "zh_CN": "下一张幻灯片",
        "zh_TW": "下一張投影片",
        "ja": "次のスライド",
        "ko": "다음 슬라이드",
        "de": "Nächste Folie",
        "fr": "Diapositive suivante",
        "ru": "Следующий слайд",
        "es": "Diapositiva siguiente"
    },
    "Previous Slide": {
        "zh_CN": "上一张幻灯片",
        "zh_TW": "上一張投影片",
        "ja": "前のスライド",
        "ko": "이전 슬라이드",
        "de": "Vorherige Folie",
        "fr": "Diapositive précédente",
        "ru": "Предыдущий слайд",
        "es": "Diapositiva anterior"
    },
    "Presentation contains no slides.": {
        "zh_CN": "演示文稿不包含幻灯片。",
        "zh_TW": "簡報不包含投影片。",
        "ja": "プレゼンテーションにスライドがありません。",
        "ko": "프레젠테이션에 슬라이드가 없습니다.",
        "de": "Die Präsentation enthält keine Folien.",
        "fr": "La présentation ne contient aucune diapositive.",
        "ru": "Презентация не содержит слайдов.",
        "es": "La presentación no contiene diapositivas."
    },
    "Presentation is empty.": {
        "zh_CN": "演示文稿为空。",
        "zh_TW": "簡報為空。",
        "ja": "プレゼンテーションは空です。",
        "ko": "프레젠테이션이 비어 있습니다.",
        "de": "Präsentation ist leer.",
        "fr": "La présentation est vide.",
        "ru": "Презентация пуста.",
        "es": "La presentación está vacía."
    },

    # Document Passwords & Security
    "Password Protected": {
        "zh_CN": "受密码保护",
        "zh_TW": "受密碼保護",
        "ja": "パスワード保護",
        "ko": "비밀번호로 보호됨",
        "de": "Passwortgeschützt",
        "fr": "Protégé par mot de passe",
        "ru": "Защищено паролем",
        "es": "Protegido con contraseña"
    },
    "Password Required": {
        "zh_CN": "需要密码",
        "zh_TW": "需要密碼",
        "ja": "パスワードが必要です",
        "ko": "비밀번호 필요",
        "de": "Passwort erforderlich",
        "fr": "Mot de passe requis",
        "ru": "Требуется пароль",
        "es": "Se requiere contraseña"
    },
    "The document '%s' is password-protected. Please enter the password:": {
        "zh_CN": "文档 '%s' 受密码保护。请输入密码：",
        "zh_TW": "文件 '%s' 受密碼保護。請輸入密碼：",
        "ja": "ドキュメント '%s' はパスワードで保護されています。パスワードを入力してください:",
        "ko": "문서 '%s'은(는) 비밀번호로 보호되어 있습니다. 비밀번호를 입력하세요:",
        "de": "Das Dokument „%s“ ist passwortgeschützt. Bitte geben Sie das Passwort ein:",
        "fr": "Le document « %s » est protégé par un mot de passe. Veuillez entrer le mot de passe :",
        "ru": "Документ «%s» защищен паролем. Пожалуйста, введите пароль:",
        "es": "El documento «%s» está protegido con contraseña. Introduzca la contraseña:"
    },
    "This PDF document is password-protected. Please enter the password:": {
        "zh_CN": "此 PDF 文档受密码保护。请输入密码：",
        "zh_TW": "此 PDF 文件受密碼保護。請輸入密碼：",
        "ja": "この PDF ドキュメントはパスワードで保護されています。パスワードを入力してください:",
        "ko": "이 PDF 문서는 비밀번호로 보호되어 있습니다. 비밀번호를 입력하세요:",
        "de": "Dieses PDF-Dokument ist passwortgeschützt. Bitte geben Sie das Passwort ein:",
        "fr": "Ce document PDF est protégé par mot de passe. Veuillez entrer le mot de passe :",
        "ru": "Этот PDF-документ защищен паролем. Пожалуйста, введите пароль:",
        "es": "Este documento PDF está protegido con contraseña. Introduzca la contraseña:"
    },
    "Enter password...": {
        "zh_CN": "输入密码...",
        "zh_TW": "輸入密碼...",
        "ja": "パスワードを入力...",
        "ko": "비밀번호 입력...",
        "de": "Passwort eingeben...",
        "fr": "Entrer le mot de passe...",
        "ru": "Введите пароль...",
        "es": "Introducir contraseña..."
    },
    "Incorrect password. Please try again.": {
        "zh_CN": "密码错误，请重试。",
        "zh_TW": "密碼錯誤，請重試。",
        "ja": "パスワードが正しくありません。再試行してください。",
        "ko": "비밀번호가 올바르지 않습니다. 다시 시도해 주세요.",
        "de": "Falsches Passwort. Bitte versuchen Sie es erneut.",
        "fr": "Mot de passe incorrect. Veuillez réessayer.",
        "ru": "Неверный пароль. Повторите попытку.",
        "es": "Contraseña incorrecta. Inténtelo de nuevo."
    },
    "Show/Hide password": {
        "zh_CN": "显示/隐藏密码",
        "zh_TW": "顯示/隱藏密碼",
        "ja": "パスワードを表示/非表示",
        "ko": "비밀번호 표시/숨기기",
        "de": "Passwort anzeigen/verbergen",
        "fr": "Afficher/masquer le mot de passe",
        "ru": "Показать/скрыть пароль",
        "es": "Mostrar/ocultar contraseña"
    },
    "Remember password for this session": {
        "zh_CN": "在此会话中记住密码",
        "zh_TW": "在此工作階段記住密碼",
        "ja": "このセッション中パスワードを記憶",
        "ko": "이 세션 동안 비밀번호 기억",
        "de": "Passwort für diese Sitzung merken",
        "fr": "Mémoriser le mot de passe pour cette session",
        "ru": "Запомнить пароль для этого сеанса",
        "es": "Recordar contraseña para esta sesión"
    },

    # Text Editor
    "About Editor": {
        "zh_CN": "关于编辑器",
        "zh_TW": "關於編輯器",
        "ja": "エディタについて",
        "ko": "편집기 정보",
        "de": "Über den Editor",
        "fr": "À propos de l'éditeur",
        "ru": "О редакторе",
        "es": "Acerca del editor"
    },
    "Internal Editor": {
        "zh_CN": "内置编辑器",
        "zh_TW": "內建編輯器",
        "ja": "内蔵エディタ",
        "ko": "내장 편집기",
        "de": "Interner Editor",
        "fr": "Éditeur interne",
        "ru": "Встроенный редактор",
        "es": "Editor interno"
    },
    "Go to Line": {
        "zh_CN": "跳转到行",
        "zh_TW": "跳至行",
        "ja": "指定行へ移動",
        "ko": "줄로 이동",
        "de": "Gehe zu Zeile",
        "fr": "Aller à la ligne",
        "ru": "Перейти к строке",
        "es": "Ir a la línea"
    },
    "Go to Line (Ctrl+G)": {
        "zh_CN": "跳转到行 (Ctrl+G)",
        "zh_TW": "跳至行 (Ctrl+G)",
        "ja": "指定行へ移動 (Ctrl+G)",
        "ko": "줄로 이동 (Ctrl+G)",
        "de": "Gehe zu Zeile (Strg+G)",
        "fr": "Aller à la ligne (Ctrl+G)",
        "ru": "Перейти к строке (Ctrl+G)",
        "es": "Ir a la línea (Ctrl+G)"
    },
    "Enter line number (1-%d):": {
        "zh_CN": "输入行号 (1-%d):",
        "zh_TW": "輸入行號 (1-%d):",
        "ja": "行番号を入力 (1-%d):",
        "ko": "줄 번호 입력 (1-%d):",
        "de": "Zeilennummer eingeben (1-%d):",
        "fr": "Entrez le numéro de ligne (1-%d) :",
        "ru": "Введите номер строки (1-%d):",
        "es": "Introducir número de línea (1-%d):"
    },
    "Find...": {
        "zh_CN": "查找...",
        "zh_TW": "尋找...",
        "ja": "検索...",
        "ko": "찾기...",
        "de": "Suchen...",
        "fr": "Rechercher...",
        "ru": "Найти...",
        "es": "Buscar..."
    },
    "Find Next": {
        "zh_CN": "查找下一个",
        "zh_TW": "尋找下一個",
        "ja": "次を検索",
        "ko": "다음 찾기",
        "de": "Weitersuchen",
        "fr": "Rechercher le suivant",
        "ru": "Найти далее",
        "es": "Buscar siguiente"
    },
    "Next match (F3)": {
        "zh_CN": "下一个匹配项 (F3)",
        "zh_TW": "下一個相符項目 (F3)",
        "ja": "次の一致 (F3)",
        "ko": "다음 일치 항목 (F3)",
        "de": "Nächster Treffer (F3)",
        "fr": "Résultat suivant (F3)",
        "ru": "Следующее совпадение (F3)",
        "es": "Siguiente coincidencia (F3)"
    },
    "Previous match (Shift+F3)": {
        "zh_CN": "上一个匹配项 (Shift+F3)",
        "zh_TW": "上一個相符項目 (Shift+F3)",
        "ja": "前の一致 (Shift+F3)",
        "ko": "이전 일치 항목 (Shift+F3)",
        "de": "Vorheriger Treffer (Umschalt+F3)",
        "fr": "Résultat précédent (Maj+F3)",
        "ru": "Предыдущее совпадение (Shift+F3)",
        "es": "Coincidencia anterior (Mayús+F3)"
    },
    "Replace All": {
        "zh_CN": "全部替换",
        "zh_TW": "全部取代",
        "ja": "すべて置換",
        "ko": "모두 바꾸기",
        "de": "Alle ersetzen",
        "fr": "Remplacer tout",
        "ru": "Заменить все",
        "es": "Reemplazar todo"
    },
    "Replace all matches": {
        "zh_CN": "替换所有匹配项",
        "zh_TW": "取代所有相符項目",
        "ja": "すべての一致を置換",
        "ko": "모든 일치 항목 바꾸기",
        "de": "Alle Treffer ersetzen",
        "fr": "Remplacer toutes les occurrences",
        "ru": "Заменить все совпадения",
        "es": "Reemplazar todas las coincidencias"
    },
    "Replace current match": {
        "zh_CN": "替换当前匹配项",
        "zh_TW": "取代目前相符項目",
        "ja": "現在の一致を置換",
        "ko": "현재 일치 항목 바꾸기",
        "de": "Aktuellen Treffer ersetzen",
        "fr": "Remplacer l'occurrence actuelle",
        "ru": "Заменить текущее совпадение",
        "es": "Reemplazar coincidencia actual"
    },
    "Save with Encoding": {
        "zh_CN": "以指定编码保存",
        "zh_TW": "以指定編碼儲存",
        "ja": "文字コードを指定して保存",
        "ko": "인코딩을 지정하여 저장",
        "de": "Mit Codierung speichern",
        "fr": "Enregistrer avec l'encodage",
        "ru": "Сохранить с кодировкой",
        "es": "Guardar con codificación"
    },
    "Reopen with Encoding": {
        "zh_CN": "以指定编码重新打开",
        "zh_TW": "以指定編碼重新開啟",
        "ja": "文字コードを指定して再度開く",
        "ko": "인코딩을 지정하여 다시 열기",
        "de": "Mit Codierung erneut öffnen",
        "fr": "Rouvrir avec l'encodage",
        "ru": "Переоткрыть с кодировкой",
        "es": "Reabrir con codificación"
    },
    "Reload File": {
        "zh_CN": "重新加载文件",
        "zh_TW": "重新載入檔案",
        "ja": "ファイルを再読み込み",
        "ko": "파일 다시 불러오기",
        "de": "Datei neu laden",
        "fr": "Recharger le fichier",
        "ru": "Перезагрузить файл",
        "es": "Recargar archivo"
    },
    "Discard unsaved changes and reload file from disk?": {
        "zh_CN": "放弃未保存的更改并从磁盘重新加载文件？",
        "zh_TW": "放棄未儲存的變更並從磁碟重新載入檔案？",
        "ja": "未保存の変更を破棄してディスクから再読み込みしますか？",
        "ko": "저장되지 않은 변경 사항을 취소하고 디스크에서 파일을 다시 불러오시겠습니까?",
        "de": "Ungespeicherte Änderungen verwerfen und Datei neu laden?",
        "fr": "Ignorer les modifications non enregistrées et recharger le fichier depuis le disque ?",
        "ru": "Отменить несохраненные изменения и перезагрузить файл с диска?",
        "es": "¿Descartar cambios no guardados y recargar el archivo desde el disco?"
    },
    "Indent Selection": {
        "zh_CN": "增加缩进",
        "zh_TW": "增加縮排",
        "ja": "インデントを追加",
        "ko": "들여쓰기",
        "de": "Auswahl einrücken",
        "fr": "Indenter la sélection",
        "ru": "Увеличить отступ",
        "es": "Aumentar sangría"
    },
    "Unindent Selection": {
        "zh_CN": "减少缩进",
        "zh_TW": "減少縮排",
        "ja": "インデントを解除",
        "ko": "내어쓰기",
        "de": "Auswahl ausrücken",
        "fr": "Désindenter la sélection",
        "ru": "Уменьшить отступ",
        "es": "Disminuir sangría"
    },
    "Toggle Line Numbers (Alt+L)": {
        "zh_CN": "切换行号 (Alt+L)",
        "zh_TW": "切換行號 (Alt+L)",
        "ja": "行番号の切り替え (Alt+L)",
        "ko": "줄 번호 전환 (Alt+L)",
        "de": "Zeilennummern umschalten (Alt+L)",
        "fr": "Afficher/masquer les numéros de ligne (Alt+L)",
        "ru": "Переключить номера строк (Alt+L)",
        "es": "Alternar números de línea (Alt+L)"
    },
    "Toggle Word Wrap (Alt+W)": {
        "zh_CN": "切换自动换行 (Alt+W)",
        "zh_TW": "切換自動換行 (Alt+W)",
        "ja": "自動折り返しの切り替え (Alt+W)",
        "ko": "자동 줄 바꿈 전환 (Alt+W)",
        "de": "Zeilenumbruch umschalten (Alt+W)",
        "fr": "Activer/désactiver le retour à la ligne (Alt+W)",
        "ru": "Переключить перенос строк (Alt+W)",
        "es": "Alternar ajuste de línea (Alt+W)"
    },
    "File character encoding (Click to change)": {
        "zh_CN": "文件字符编码 (点击更改)",
        "zh_TW": "檔案字元編碼 (點擊變更)",
        "ja": "ファイル文字エンコーディング (クリックして変更)",
        "ko": "파일 문자 인코딩 (클릭하여 변경)",
        "de": "Dateicodierung (Zum Ändern klicken)",
        "fr": "Encodage du fichier (cliquez pour changer)",
        "ru": "Кодировка файла (нажмите для изменения)",
        "es": "Codificación del archivo (clic para cambiar)"
    },
    "Line ending format (Click to change)": {
        "zh_CN": "换行符格式 (点击更改)",
        "zh_TW": "換行符號格式 (點擊變更)",
        "ja": "改行コード形式 (クリックして変更)",
        "ko": "줄 바꿈 형식 (클릭하여 변경)",
        "de": "Zeilenendformat (Zum Ändern klicken)",
        "fr": "Format de fin de ligne (cliquez pour changer)",
        "ru": "Формат окончания строк (нажмите для изменения)",
        "es": "Formato de fin de línea (clic para cambiar)"
    },

    # Side-by-Side Diff Viewer
    "First difference (Ctrl+Home)": {
        "zh_CN": "首个差异 (Ctrl+Home)",
        "zh_TW": "首個差異 (Ctrl+Home)",
        "ja": "最初の差分 (Ctrl+Home)",
        "ko": "첫 번째 차이점 (Ctrl+Home)",
        "de": "Erster Unterschied (Strg+Pos1)",
        "fr": "Première différence (Ctrl+Origine)",
        "ru": "Первое отличие (Ctrl+Home)",
        "es": "Primera diferencia (Ctrl+Inicio)"
    },
    "Last difference (Ctrl+End)": {
        "zh_CN": "末个差异 (Ctrl+End)",
        "zh_TW": "最後一個差異 (Ctrl+End)",
        "ja": "最後の差分 (Ctrl+End)",
        "ko": "마지막 차이점 (Ctrl+End)",
        "de": "Letzter Unterschied (Strg+Ende)",
        "fr": "Dernière différence (Ctrl+Fin)",
        "ru": "Последнее отличие (Ctrl+End)",
        "es": "Última diferencia (Ctrl+Fin)"
    },
    "Next difference (Ctrl+Down / Alt+Down)": {
        "zh_CN": "下一个差异 (Ctrl+向下 / Alt+向下)",
        "zh_TW": "下一個差異 (Ctrl+向下 / Alt+向下)",
        "ja": "次の差分 (Ctrl+Down / Alt+Down)",
        "ko": "다음 차이점 (Ctrl+Down / Alt+Down)",
        "de": "Nächster Unterschied (Strg+Runter / Alt+Runter)",
        "fr": "Différence suivante (Ctrl+Bas / Alt+Bas)",
        "ru": "Следующее отличие (Ctrl+Вниз / Alt+Вниз)",
        "es": "Siguiente diferencia (Ctrl+Abajo / Alt+Abajo)"
    },
    "Previous difference (Ctrl+Up / Alt+Up)": {
        "zh_CN": "上一个差异 (Ctrl+向上 / Alt+向上)",
        "zh_TW": "上一個差異 (Ctrl+向上 / Alt+向上)",
        "ja": "前の差分 (Ctrl+Up / Alt+Up)",
        "ko": "이전 차이점 (Ctrl+Up / Alt+Up)",
        "de": "Vorheriger Unterschied (Strg+Hoch / Alt+Hoch)",
        "fr": "Différence précédente (Ctrl+Haut / Alt+Haut)",
        "ru": "Предыдущее отличие (Ctrl+Вверх / Alt+Вверх)",
        "es": "Diferencia anterior (Ctrl+Arriba / Alt+Arriba)"
    },
    "Difference %d of %d": {
        "zh_CN": "差异 %d / %d",
        "zh_TW": "差異 %d / %d",
        "ja": "差分 %d / %d",
        "ko": "차이점 %d / %d",
        "de": "Unterschied %d von %d",
        "fr": "Différence %d sur %d",
        "ru": "Отличие %d из %d",
        "es": "Diferencia %d de %d"
    },
    "No differences found": {
        "zh_CN": "未发现差异",
        "zh_TW": "未發現差異",
        "ja": "差分は見つかりませんでした",
        "ko": "차이점을 찾지 못했습니다",
        "de": "Keine Unterschiede gefunden",
        "fr": "Aucune différence trouvée",
        "ru": "Отличий не найдено",
        "es": "No se han encontrado diferencias"
    },
    "No differences": {
        "zh_CN": "无差异",
        "zh_TW": "無差異",
        "ja": "差分はありません",
        "ko": "차이점 없음",
        "de": "Keine Unterschiede",
        "fr": "Aucune différence",
        "ru": "Нет различий",
        "es": "Sin diferencias"
    },
    "Left: %d lines  |  Right: %d lines  |  %d differences": {
        "zh_CN": "左侧：%d 行  |  右侧：%d 行  |  %d 处差异",
        "zh_TW": "左側：%d 行  |  右側：%d 行  |  %d 處差異",
        "ja": "左：%d 行  |  右：%d 行  |  %d 個の差分",
        "ko": "왼쪽: %d 줄  |  오른쪽: %d 줄  |  차이점 %d 개",
        "de": "Links: %d Zeilen  |  Rechts: %d Zeilen  |  %d Unterschiede",
        "fr": "Gauche : %d lignes  |  Droite : %d lignes  |  %d différences",
        "ru": "Слева: %d строк  |  Справа: %d строк  |  %d различий",
        "es": "Izquierda: %d líneas  |  Derecha: %d líneas  |  %d diferencias"
    },
    "Copy current difference from left to right (Alt+Right / Ctrl+Alt+Right / Alt+P)": {
        "zh_CN": "将当前差异从左复制到右 (Alt+Right / Ctrl+Alt+Right / Alt+P)",
        "zh_TW": "將目前差異由左複製到右 (Alt+Right / Ctrl+Alt+Right / Alt+P)",
        "ja": "現在の差分を左から右へコピー (Alt+Right / Ctrl+Alt+Right / Alt+P)",
        "ko": "현재 차이를 왼쪽에서 오른쪽으로 복사 (Alt+Right / Ctrl+Alt+Right / Alt+P)",
        "de": "Aktuellen Unterschied von links nach rechts kopieren (Alt+Rechts / Strg+Alt+Rechts / Alt+P)",
        "fr": "Copier la différence de gauche à droite (Alt+Droite / Ctrl+Alt+Droite / Alt+P)",
        "ru": "Скопировать различие слева направо (Alt+Вправо / Ctrl+Alt+Вправо / Alt+P)",
        "es": "Copiar diferencia de izquierda a derecha (Alt+Derecha / Ctrl+Alt+Derecha / Alt+P)"
    },
    "Copy current difference from right to left (Alt+Left / Ctrl+Alt+Left / Alt+O)": {
        "zh_CN": "将当前差异从右复制到左 (Alt+Left / Ctrl+Alt+Left / Alt+O)",
        "zh_TW": "將目前差異由右複製到左 (Alt+Left / Ctrl+Alt+Left / Alt+O)",
        "ja": "現在の差分を右から左へコピー (Alt+Left / Ctrl+Alt+Left / Alt+O)",
        "ko": "현재 차이를 오른쪽에서 왼쪽으로 복사 (Alt+Left / Ctrl+Alt+Left / Alt+O)",
        "de": "Aktuellen Unterschied von rechts nach links kopieren (Alt+Links / Strg+Alt+Links / Alt+O)",
        "fr": "Copier la différence de droite à gauche (Alt+Gauche / Ctrl+Alt+Gauche / Alt+O)",
        "ru": "Скопировать различие справа налево (Alt+Влево / Ctrl+Alt+Влево / Alt+O)",
        "es": "Copiar diferencia de derecha a izquierda (Alt+Izquierda / Ctrl+Alt+Izquierda / Alt+O)"
    },
    "← Copy to Left": {
        "zh_CN": "← 复制到左侧",
        "zh_TW": "← 複製到左側",
        "ja": "← 左へコピー",
        "ko": "← 왼쪽으로 복사",
        "de": "← Nach links kopieren",
        "fr": "← Copier à gauche",
        "ru": "← Копировать влево",
        "es": "← Copiar a la izquierda"
    },
    "Copy to Right →": {
        "zh_CN": "复制到右侧 →",
        "zh_TW": "複製到右側 →",
        "ja": "右へコピー →",
        "ko": "오른쪽으로 복사 →",
        "de": "Nach rechts kopieren →",
        "fr": "Copier à droite →",
        "ru": "Копировать вправо →",
        "es": "Copiar a la derecha →"
    },
    "💾 Save Left": {
        "zh_CN": "💾 保存左侧",
        "zh_TW": "💾 儲存左側",
        "ja": "💾 左側を保存",
        "ko": "💾 왼쪽 저장",
        "de": "💾 Links speichern",
        "fr": "💾 Enregistrer à gauche",
        "ru": "💾 Сохранить слева",
        "es": "💾 Guardar a la izquierda"
    },
    "💾 Save Right": {
        "zh_CN": "💾 保存右侧",
        "zh_TW": "💾 儲存右側",
        "ja": "💾 右側を保存",
        "ko": "💾 오른쪽 저장",
        "de": "💾 Rechts speichern",
        "fr": "💾 Enregistrer à droite",
        "ru": "💾 Сохранить справа",
        "es": "💾 Guardar a la derecha"
    },
    "🔄 Re-compare": {
        "zh_CN": "🔄 重新比较",
        "zh_TW": "🔄 重新比較",
        "ja": "🔄 再比較",
        "ko": "🔄 다시 비교",
        "de": "🔄 Neu vergleichen",
        "fr": "🔄 Recomparer",
        "ru": "🔄 Сравнить заново",
        "es": "🔄 Volver a comparar"
    },
    "Recalculate differences (F5 / Ctrl+R)": {
        "zh_CN": "重新计算差异 (F5 / Ctrl+R)",
        "zh_TW": "重新計算差異 (F5 / Ctrl+R)",
        "ja": "差分を再計算 (F5 / Ctrl+R)",
        "ko": "차이점 다시 계산 (F5 / Ctrl+R)",
        "de": "Differenzen neu berechnen (F5 / Strg+R)",
        "fr": "Recalculer les différences (F5 / Ctrl+R)",
        "ru": "Пересчитать различия (F5 / Ctrl+R)",
        "es": "Recalcular diferencias (F5 / Ctrl+R)"
    },
    "Binary files are identical": {
        "zh_CN": "二进制文件完全相同",
        "zh_TW": "二進位檔案完全相同",
        "ja": "バイナリファイルは完全に同一です",
        "ko": "바이너리 파일이 완전히 동일합니다",
        "de": "Binärdateien sind absolut identisch",
        "fr": "Les fichiers binaires sont identiques",
        "ru": "Бинарные файлы полностью идентичны",
        "es": "Los archivos binarios son idénticos"
    },
    "Binary files differ (first diff at byte offset %d)": {
        "zh_CN": "二进制文件存在差异 (首个差异位于字节偏移 %d 处)",
        "zh_TW": "二進位檔案存在差異 (首個差異位於位元組偏移 %d 處)",
        "ja": "バイナリファイルに差分があります (最初の差分はバイトオフセット %d)",
        "ko": "바이너리 파일에 차이가 있습니다 (첫 번째 차이점 바이트 오프셋: %d)",
        "de": "Binärdateien unterscheiden sich (erster Unterschied bei Byte-Offset %d)",
        "fr": "Les fichiers binaires diffèrent (première différence à l'octet %d)",
        "ru": "Бинарные файлы различаются (первое отличие на смещении %d байт)",
        "es": "Los archivos binarios difieren (primera diferencia en el byte %d)"
    },

    # Image Editor & Annotations
    "Annotate": {
        "zh_CN": "标注",
        "zh_TW": "標註",
        "ja": "注釈",
        "ko": "주석 달기",
        "de": "Anmerkung",
        "fr": "Annoter",
        "ru": "Аннотация",
        "es": "Anotar"
    },
    "Apply Crop": {
        "zh_CN": "应用裁剪",
        "zh_TW": "套用裁剪",
        "ja": "トリミングを適用",
        "ko": "자르기 적용",
        "de": "Zuschnitt anwenden",
        "fr": "Appliquer le recadrage",
        "ru": "Применить кадрирование",
        "es": "Aplicar recorte"
    },
    "Apply Resize": {
        "zh_CN": "应用调整",
        "zh_TW": "套用調整",
        "ja": "サイズ変更を適用",
        "ko": "크기 조정 적용",
        "de": "Größenänderung anwenden",
        "fr": "Appliquer le redimensionnement",
        "ru": "Применить размер",
        "es": "Aplicar cambio de tamaño"
    },
    "Touch-up / Healing": {
        "zh_CN": "修图 / 修复",
        "zh_TW": "修圖 / 修復",
        "ja": "レタッチ・修復",
        "ko": "보정 및 복원",
        "de": "Retusche & Reparatur",
        "fr": "Retouche et correction",
        "ru": "Ретушь и восстановление",
        "es": "Retoque y corrección"
    },
    "Watermark": {
        "zh_CN": "水印",
        "zh_TW": "浮水印",
        "ja": "透かし",
        "ko": "워터마크",
        "de": "Wasserzeichen",
        "fr": "Filigrane",
        "ru": "Водяной знак",
        "es": "Marca de agua"
    },
    "Add Watermark": {
        "zh_CN": "添加水印",
        "zh_TW": "新增浮水印",
        "ja": "透かしを追加",
        "ko": "워터마크 추가",
        "de": "Wasserzeichen hinzufügen",
        "fr": "Ajouter un filigrane",
        "ru": "Добавить водяной знак",
        "es": "Añadir marca de agua"
    },
    "Remove Watermark": {
        "zh_CN": "去除水印",
        "zh_TW": "移除浮水印",
        "ja": "透かしを削除",
        "ko": "워터마크 제거",
        "de": "Wasserzeichen entfernen",
        "fr": "Supprimer le filigrane",
        "ru": "Удалить водяной знак",
        "es": "Quitar marca de agua"
    },
    "Text Watermark": {
        "zh_CN": "文字水印",
        "zh_TW": "文字浮水印",
        "ja": "テキスト透かし",
        "ko": "텍스트 워터마크",
        "de": "Text-Wasserzeichen",
        "fr": "Filigrane texte",
        "ru": "Текстовый водяной знак",
        "es": "Marca de agua de texto"
    },
    "Image Watermark": {
        "zh_CN": "图片水印",
        "zh_TW": "圖片浮水印",
        "ja": "画像透かし",
        "ko": "이미지 워터마크",
        "de": "Bild-Wasserzeichen",
        "fr": "Filigrane image",
        "ru": "Графический водяной знак",
        "es": "Marca de agua de imagen"
    },
    "Crop & Transform": {
        "zh_CN": "裁剪与变换",
        "zh_TW": "裁剪與變換",
        "ja": "トリミングと変形",
        "ko": "자르기 및 변형",
        "de": "Zuschneiden & Transformieren",
        "fr": "Recadrer et transformer",
        "ru": "Кадрирование и трансформация",
        "es": "Recortar y transformar"
    },
    "Rotate 90° Clockwise": {
        "zh_CN": "顺时针旋转 90°",
        "zh_TW": "順時針旋轉 90°",
        "ja": "時計回りに 90° 回転",
        "ko": "시계 방향으로 90° 회전",
        "de": "Um 90° im Uhrzeigersinn drehen",
        "fr": "Rotation de 90° vers la droite",
        "ru": "Поворот на 90° по часовой стрелке",
        "es": "Girar 90° en sentido horario"
    },
    "Rotate 90° (R)": {
        "zh_CN": "旋转 90° (R)",
        "zh_TW": "旋轉 90° (R)",
        "ja": "90° 回転 (R)",
        "ko": "90° 회전 (R)",
        "de": "Um 90° drehen (R)",
        "fr": "Tourner de 90° (R)",
        "ru": "Повернуть на 90° (R)",
        "es": "Girar 90° (R)"
    },
    "Rotate: %d°": {
        "zh_CN": "旋转: %d°",
        "zh_TW": "旋轉: %d°",
        "ja": "回転: %d°",
        "ko": "회전: %d°",
        "de": "Drehen: %d°",
        "fr": "Rotation : %d°",
        "ru": "Поворот: %d°",
        "es": "Rotación: %d°"
    },

    # System Tools: Cleaner, Uninstaller & Monitor
    "System Cleaner": {
        "zh_CN": "系统清理",
        "zh_TW": "系統清理",
        "ja": "システムクリーナー",
        "ko": "시스템 정리",
        "de": "Systemreiniger",
        "fr": "Nettoyeur de système",
        "ru": "Очистка системы",
        "es": "Limpiador del sistema"
    },
    "Application Uninstaller": {
        "zh_CN": "应用程序卸载",
        "zh_TW": "應用程式解除安裝",
        "ja": "アプリケーションアンインストーラー",
        "ko": "애플리케이션 제거",
        "de": "Anwendungs-Deinstallationsprogramm",
        "fr": "Désinstallateur d'applications",
        "ru": "Удаление программ",
        "es": "Desinstalador de aplicaciones"
    },
    "System Status": {
        "zh_CN": "系统状态",
        "zh_TW": "系統狀態",
        "ja": "システムステータス",
        "ko": "시스템 상태",
        "de": "Systemstatus",
        "fr": "État du système",
        "ru": "Состояние системы",
        "es": "Estado del sistema"
    },
    "System Status (Click for details)": {
        "zh_CN": "系统状态 (点击查看详情)",
        "zh_TW": "系統狀態 (點擊查看詳細資訊)",
        "ja": "システムステータス (クリックして詳細を表示)",
        "ko": "시스템 상태 (클릭하여 세부 정보 확인)",
        "de": "Systemstatus (Klicken für Details)",
        "fr": "État du système (cliquez pour les détails)",
        "ru": "Состояние системы (нажмите для подробностей)",
        "es": "Estado del sistema (clic para ver detalles)"
    },
    "Top Processes": {
        "zh_CN": "进程占用排行",
        "zh_TW": "程序佔用排行",
        "ja": "リソース上位のプロセス",
        "ko": "상위 프로세스",
        "de": "Top-Prozesse",
        "fr": "Processus principaux",
        "ru": "Основные процессы",
        "es": "Procesos principales"
    },
    "Terminate Process": {
        "zh_CN": "终止进程",
        "zh_TW": "終止程序",
        "ja": "プロセスを終了",
        "ko": "프로세스 종료",
        "de": "Prozess beenden",
        "fr": "Arrêter le processus",
        "ru": "Завершить процесс",
        "es": "Terminar proceso"
    },
    "Terminate Process (SIGTERM)": {
        "zh_CN": "终止进程 (SIGTERM)",
        "zh_TW": "終止程序 (SIGTERM)",
        "ja": "プロセスを終了 (SIGTERM)",
        "ko": "프로세스 종료 (SIGTERM)",
        "de": "Prozess beenden (SIGTERM)",
        "fr": "Arrêter le processus (SIGTERM)",
        "ru": "Завершить процесс (SIGTERM)",
        "es": "Terminar proceso (SIGTERM)"
    },
    "Force Kill Process": {
        "zh_CN": "强制结束进程",
        "zh_TW": "強制結束程序",
        "ja": "プロセスを強制終了",
        "ko": "프로세스 강제 종료",
        "de": "Prozess sofort beenden",
        "fr": "Forcer l'arrêt du processus",
        "ru": "Принудительно завершить процесс",
        "es": "Forzar detención del proceso"
    },
    "Force Kill Process (SIGKILL)": {
        "zh_CN": "强制结束进程 (SIGKILL)",
        "zh_TW": "強制結束程序 (SIGKILL)",
        "ja": "プロセスを強制終了 (SIGKILL)",
        "ko": "프로세스 강제 종료 (SIGKILL)",
        "de": "Prozess sofort beenden (SIGKILL)",
        "fr": "Forcer l'arrêt du processus (SIGKILL)",
        "ru": "Принудительно завершить процесс (SIGKILL)",
        "es": "Forzar detención del proceso (SIGKILL)"
    },
    "Confirm Application Uninstallation": {
        "zh_CN": "确认卸载应用程序",
        "zh_TW": "確認解除安裝應用程式",
        "ja": "アプリのアンインストール確認",
        "ko": "애플리케이션 제거 확인",
        "de": "Deinstallation bestätigen",
        "fr": "Confirmer la désinstallation de l'application",
        "ru": "Подтверждение удаления приложения",
        "es": "Confirmar desinstalación de la aplicación"
    },
    "Confirm Cleanup": {
        "zh_CN": "确认清理",
        "zh_TW": "確認清理",
        "ja": "クリーンアップの確認",
        "ko": "정리 확인",
        "de": "Bereinigung bestätigen",
        "fr": "Confirmer le nettoyage",
        "ru": "Подтверждение очистки",
        "es": "Confirmar limpieza"
    },
    "Confirm Remnant Removal": {
        "zh_CN": "确认删除残留文件",
        "zh_TW": "確認刪除殘留檔案",
        "ja": "残余ファイル削除の確認",
        "ko": "잔여 파일 삭제 확인",
        "de": "Löschen der Restdateien bestätigen",
        "fr": "Confirmer la suppression des résidus",
        "ru": "Подтверждение удаления остаточных файлов",
        "es": "Confirmar eliminación de archivos residuales"
    },
    "Delete App & Remnants": {
        "zh_CN": "删除应用程序及残留",
        "zh_TW": "刪除應用程式及殘留檔案",
        "ja": "アプリと残余ファイルを削除",
        "ko": "앱 및 잔여 파일 삭제",
        "de": "App und Restdateien löschen",
        "fr": "Supprimer l'application et les résidus",
        "ru": "Удалить приложение и остаточные файлы",
        "es": "Eliminar app y archivos residuales"
    },
    "Delete Remnants Only": {
        "zh_CN": "仅删除残留文件",
        "zh_TW": "僅刪除殘留檔案",
        "ja": "残余ファイルのみ削除",
        "ko": "잔여 파일만 삭제",
        "de": "Nur Restdateien löschen",
        "fr": "Supprimer uniquement les résidus",
        "ru": "Удалить только остаточные файлы",
        "es": "Eliminar solo archivos residuales"
    },
    "Discovered Remnant Files:": {
        "zh_CN": "发现的残留文件：",
        "zh_TW": "已發現的殘留檔案：",
        "ja": "検出された残余ファイル:",
        "ko": "발견된 잔여 파일:",
        "de": "Gefundene Restdateien:",
        "fr": "Fichiers résiduels découverts :",
        "ru": "Обнаруженные остаточные файлы:",
        "es": "Archivos residuales detectados:"
    },
    "No Remnants": {
        "zh_CN": "无残留文件",
        "zh_TW": "無殘留檔案",
        "ja": "残余ファイルなし",
        "ko": "잔여 파일 없음",
        "de": "Keine Restdateien",
        "fr": "Aucun fichier résiduel",
        "ru": "Нет остаточных файлов",
        "es": "Sin archivos residuales"
    },
    "Remnant Path": {
        "zh_CN": "残留路径",
        "zh_TW": "殘留路徑",
        "ja": "残余ファイルのパス",
        "ko": "잔여 파일 경로",
        "de": "Pfad der Restdateien",
        "fr": "Chemin des fichiers résiduels",
        "ru": "Путь к остаточным файлам",
        "es": "Ruta de archivos residuales"
    },
    "Total Disk Footprint: %1 (%2 remnants)": {
        "zh_CN": "磁盘总占用: %1 (%2 个残留项)",
        "zh_TW": "磁碟總佔用: %1（%2 個殘留項）",
        "ja": "合計ディスク占有量: %1 (%2 件の残余)",
        "ko": "총 디스크 사용량: %1 (잔여 항목 %2개)",
        "de": "Gesamter Speicherplatzbedarf: %1 (%2 Restdateien)",
        "fr": "Espace disque total : %1 (%2 fichiers résiduels)",
        "ru": "Общий размер на диске: %1 (остаточных файлов: %2)",
        "es": "Espacio total en disco: %1 (%2 residuos)"
    },
    "Full Disk Access is Required for System Cleaner": {
        "zh_CN": "系统清理功能需要完全磁盘访问权限",
        "zh_TW": "系統清理功能需要完整磁碟取用權限",
        "ja": "システムクリーナーにはフルディスクアクセスが必要です",
        "ko": "시스템 클리너를 사용하려면 전체 디스크 접근 권한이 필요합니다",
        "de": "Festplattenvollzugriff ist für den System-Cleaner erforderlich",
        "fr": "L'accès complet au disque est requis pour le nettoyeur système",
        "ru": "Для очистки системы требуется полный доступ к диску",
        "es": "Se requiere acceso total al disco para System Cleaner"
    },
    "App Sandbox Notice: In the App Store edition, Full Disk Access is recommended to discover and clean application caches and remnants in Library.": {
        "zh_CN": "App Sandbox 提示：在 App Store 版本中，建议开启完全磁盘访问权限以发现并清理“资源库”中的应用程序缓存及残留文件。",
        "zh_TW": "App Sandbox 提示：在 App Store 版本中，建議開啟完整磁碟取用權限以搜尋並清理「資源庫」中的應用程式快取及殘留檔案。",
        "ja": "App Sandbox の通知: App Store 版では、ライブラリ内のアプリキャッシュや残存ファイルを検出してクリーンアップするためにフルディスクアクセスの許可を推奨します。",
        "ko": "앱 샌드박스 공지: App Store 에디션에서는 라이브러리의 애플리케이션 캐시와 잔여 항목을 검색하고 정리하기 위해 전체 디스크 액세스를 권장합니다.",
        "de": "App Sandbox-Hinweis: In der App Store-Edition wird der Festplattenvollzugriff empfohlen, um App-Caches und Reste in der Library zu bereinigen.",
        "fr": "Avis App Sandbox : Dans l'édition App Store, l'accès complet au disque est recommandé pour nettoyer les caches et résidus dans la Bibliothèque.",
        "ru": "Уведомление App Sandbox: В версии App Store рекомендуется полный доступ к диску для очистки кэшей и остатков приложений в Library.",
        "es": "Aviso de App Sandbox: en la edición App Store, se recomienda acceso total al disco para descubrir y limpiar cachés y restos de aplicaciones en la biblioteca."
    },
    "Trial Period — Click to buy or manage license": {
        "zh_CN": "试用期 — 点击购买或管理授权",
        "zh_TW": "試用期 — 點擊購買或管理授權",
        "ja": "試用期間 — クリックして購入またはライセンス管理",
        "ko": "체험 기간 — 구매 또는 라이선스 관리를 위해 클릭",
        "de": "Testzeitraum — Klicken Sie hier, um eine Lizenz zu kaufen oder zu verwalten",
        "fr": "Période d'essai — Cliquez pour acheter ou gérer la licence",
        "ru": "Пробный период — Нажмите для покупки или управления лицензией",
        "es": "Periodo de prueba — Haga clic para comprar o administrar la licencia"
    },
    "&Quick View Panel": {
        "zh_CN": "快速查看面板(&Q)",
        "zh_TW": "快速檢視面板(&Q)",
        "ja": "クイックビューパネル(&Q)",
        "ko": "빠른 보기 패널(&Q)",
        "de": "Schnellansichtsfenster(&Q)",
        "fr": "Panneau d'aperçu rapide(&Q)",
        "ru": "Панель быстрого просмотра(&Q)",
        "es": "Panel de vista rápida(&Q)"
    },
    "Double-click to change sync action": {
        "zh_CN": "双击改变同步行为",
        "zh_TW": "連按兩下以變更同步動作",
        "ja": "ダブルクリックして同期動作を変更",
        "ko": "동기화 동작을 변경하려면 두 번 클릭",
        "de": "Doppelklick zum Ändern der Synchronisierungsaktion",
        "fr": "Double-cliquez pour modifier l'action de synchronisation",
        "ru": "Двойной щелчок для изменения действия синхронизации",
        "es": "Doble clic para cambiar la acción de sincronización"
    }
}

def clean_spaced_chinese(text: str) -> str:
    cleaned = re.sub(r'([\u4e00-\u9fa5])\s+([\u4e00-\u9fa5])', r'\1\2', text)
    cleaned = re.sub(r'([\u4e00-\u9fa5])\s+([\u4e00-\u9fa5])', r'\1\2', cleaned)
    return cleaned

def main():
    print(f"Applying Module 4 polished translations across {len(tier1)} languages...")
    
    # 1. Update PO files
    for lang in tier1:
        po_path = REPO_ROOT / f"src/atbcmder/locale/{lang}/LC_MESSAGES/atbcmder.po"
        po = polib.pofile(str(po_path))
        count = 0
        
        # Pass 1: Apply explicitly curated translations
        for msgid, trans_map in M4_POLISHED.items():
            if lang in trans_map:
                target_str = trans_map[lang]
                valid, safe_str = validate_and_fix_placeholders(msgid, target_str)
                if not valid:
                    print(f"ERROR: Placeholder mismatch for [{lang}] {msgid} -> {target_str}")
                    sys.exit(1)
                e = po.find(msgid)
                if e:
                    if e.msgstr != safe_str:
                        e.msgstr = safe_str
                        count += 1
                else:
                    new_e = polib.POEntry(msgid=msgid, msgstr=safe_str)
                    po.append(new_e)
                    count += 1
                    
        # Pass 2: Clean up broken spaced Chinese in zh_CN and zh_TW
        if lang in ("zh_CN", "zh_TW"):
            for e in po:
                if e.msgstr and re.search(r'[\u4e00-\u9fa5]\s+[\u4e00-\u9fa5]', e.msgstr):
                    if not re.search(r'[A-Za-z0-9()&]', e.msgstr):
                        cleaned = clean_spaced_chinese(e.msgstr)
                        if cleaned != e.msgstr:
                            e.msgstr = cleaned
                            count += 1

        po.save(str(po_path))
        print(f"[{lang}] Updated {count} entries in {po_path.name}")
        
        # Compile MO
        mo_path = REPO_ROOT / f"src/atbcmder/locale/{lang}/LC_MESSAGES/atbcmder.mo"
        compile_po_to_mo(po_path, mo_path)
        print(f"[{lang}] Compiled {mo_path.name}")

    # 2. Update CURATED_TRANSLATIONS in glossary_data.py
    for msgid, translations in M4_POLISHED.items():
        for lang, target_str in translations.items():
            valid, safe_str = validate_and_fix_placeholders(msgid, target_str)
            if valid and lang in CURATED_TRANSLATIONS:
                CURATED_TRANSLATIONS[lang][msgid] = safe_str

    glossary_path = REPO_ROOT / "scripts/glossary_data.py"
    with open(glossary_path, "w", encoding="utf-8") as f:
        f.write('"""\nCurated terminology and polished native translations for ATBCmder.\n"""\nfrom __future__ import annotations\n\n')
        f.write(f"CURATED_TRANSLATIONS: dict[str, dict[str, str]] = {repr(CURATED_TRANSLATIONS)}\n")
    print("Successfully updated scripts/glossary_data.py with Module 4 terms.")

if __name__ == "__main__":
    main()
