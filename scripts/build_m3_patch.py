#!/usr/bin/env python3
"""
Generate and apply Module 3 translations:
Core dialogs, file operations, copy/move, sync directories, search,
checksum, split/combine, archive, and network connection manager.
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

M3_POLISHED = {
    # Checksum Dialogs
    "Checksum Calculator": {
        "zh_CN": "校验和计算器",
        "zh_TW": "總和檢查碼計算器",
        "ja": "チェックサム計算ツール",
        "ko": "체크섬 계산기",
        "de": "Prüfsummen-Rechner",
        "fr": "Calculateur de somme de contrôle",
        "ru": "Калькулятор контрольных сумм",
        "es": "Calculadora de sumas de control"
    },
    "Checksum Files (*.%s)": {
        "zh_CN": "校验和文件 (*.%s)",
        "zh_TW": "總和檢查碼檔案 (*.%s)",
        "ja": "チェックサムファイル (*.%s)",
        "ko": "체크섬 파일 (*.%s)",
        "de": "Prüfsummendateien (*.%s)",
        "fr": "Fichiers de somme de contrôle (*.%s)",
        "ru": "Файлы контрольных сумм (*.%s)",
        "es": "Archivos de suma de control (*.%s)"
    },
    "Checksum Files (*.md5 *.sha1 *.sha256 *.sha512 *.sfv)": {
        "zh_CN": "校验和文件 (*.md5 *.sha1 *.sha256 *.sha512 *.sfv)",
        "zh_TW": "總和檢查碼檔案 (*.md5 *.sha1 *.sha256 *.sha512 *.sfv)",
        "ja": "チェックサムファイル (*.md5 *.sha1 *.sha256 *.sha512 *.sfv)",
        "ko": "체크섬 파일 (*.md5 *.sha1 *.sha256 *.sha512 *.sfv)",
        "de": "Prüfsummendateien (*.md5 *.sha1 *.sha256 *.sha512 *.sfv)",
        "fr": "Fichiers de somme de contrôle (*.md5 *.sha1 *.sha256 *.sha512 *.sfv)",
        "ru": "Файлы контрольных сумм (*.md5 *.sha1 *.sha256 *.sha512 *.sfv)",
        "es": "Archivos de suma de control (*.md5 *.sha1 *.sha256 *.sha512 *.sfv)"
    },
    "Checksum file saved successfully.": {
        "zh_CN": "校验和文件已成功保存。",
        "zh_TW": "總和檢查碼檔案已成功儲存。",
        "ja": "チェックサムファイルを正常に保存しました。",
        "ko": "체크섬 파일이 성공적으로 저장되었습니다.",
        "de": "Prüfsummendatei erfolgreich gespeichert.",
        "fr": "Fichier de somme de contrôle enregistré avec succès.",
        "ru": "Файл контрольных сумм успешно сохранён.",
        "es": "Archivo de suma de control guardado con éxito."
    },
    "Open Checksum File": {
        "zh_CN": "打开校验和文件",
        "zh_TW": "開啟總和檢查碼檔案",
        "ja": "チェックサムファイルを開く",
        "ko": "체크섬 파일 열기",
        "de": "Prüfsummendatei öffnen",
        "fr": "Ouvrir un fichier de somme de contrôle",
        "ru": "Открыть файл контрольных сумм",
        "es": "Abrir archivo de suma de control"
    },
    "Save Checksums": {
        "zh_CN": "保存校验和",
        "zh_TW": "儲存總和檢查碼",
        "ja": "チェックサムを保存",
        "ko": "체크섬 저장",
        "de": "Prüfsummen speichern",
        "fr": "Enregistrer les sommes de contrôle",
        "ru": "Сохранить контрольные суммы",
        "es": "Guardar sumas de control"
    },
    "Verify Checksums": {
        "zh_CN": "验证校验和",
        "zh_TW": "驗證總和檢查碼",
        "ja": "チェックサムを検証",
        "ko": "체크섬 검증",
        "de": "Prüfsummen überprüfen",
        "fr": "Vérifier les sommes de contrôle",
        "ru": "Проверить контрольные суммы",
        "es": "Verificar sumas de control"
    },

    # Network Connection Dialogs
    "Connect": {
        "zh_CN": "连接",
        "zh_TW": "連線",
        "ja": "接続",
        "ko": "연결",
        "de": "Verbinden",
        "fr": "Connecter",
        "ru": "Подключиться",
        "es": "Conectar"
    },
    "Connect to Network Server": {
        "zh_CN": "连接到网络服务器",
        "zh_TW": "連線至網路伺服器",
        "ja": "ネットワークサーバーに接続",
        "ko": "네트워크 서버에 연결",
        "de": "Mit Netzwerkserver verbinden",
        "fr": "Se connecter au serveur réseau",
        "ru": "Подключиться к сетевому серверу",
        "es": "Conectar a servidor de red"
    },
    "Manage Network Connections": {
        "zh_CN": "管理网络连接",
        "zh_TW": "管理網路連線",
        "ja": "ネットワーク接続の管理",
        "ko": "네트워크 연결 관리",
        "de": "Netzwerkverbindungen verwalten",
        "fr": "Gérer les connexions réseau",
        "ru": "Управление сетевыми подключениями",
        "es": "Gestionar conexiones de red"
    },
    "Add a new connection": {
        "zh_CN": "添加新连接",
        "zh_TW": "新增連線",
        "ja": "新しい接続を追加",
        "ko": "새 연결 추가",
        "de": "Neue Verbindung hinzufügen",
        "fr": "Ajouter une nouvelle connexion",
        "ru": "Добавить новое подключение",
        "es": "Agregar una nueva conexión"
    },
    "Connection Details": {
        "zh_CN": "连接详细信息",
        "zh_TW": "連線詳細資料",
        "ja": "接続の詳細",
        "ko": "연결 세부 정보",
        "de": "Verbindungsdetails",
        "fr": "Détails de la connexion",
        "ru": "Сведения о подключении",
        "es": "Detalles de la conexión"
    },
    "Connection failed: %s": {
        "zh_CN": "连接失败：%s",
        "zh_TW": "連線失敗：%s",
        "ja": "接続に失敗しました: %s",
        "ko": "연결 실패: %s",
        "de": "Verbindung fehlgeschlagen: %s",
        "fr": "Échec de la connexion\xa0: %s",
        "ru": "Ошибка подключения: %s",
        "es": "Conexión fallida: %s"
    },
    "Connection '%s' saved.": {
        "zh_CN": "连接“%s”已保存。",
        "zh_TW": "連線「%s」已儲存。",
        "ja": "接続 '%s' を保存しました。",
        "ko": "연결 '%s'이(가) 저장되었습니다.",
        "de": "Verbindung „%s“ gespeichert.",
        "fr": "Connexion «\xa0%s\xa0» enregistrée.",
        "ru": "Подключение «%s» сохранено.",
        "es": "Conexión '%s' guardada."
    },
    "Delete Connection": {
        "zh_CN": "删除连接",
        "zh_TW": "刪除連線",
        "ja": "接続を削除",
        "ko": "연결 삭제",
        "de": "Verbindung löschen",
        "fr": "Supprimer la connexion",
        "ru": "Удалить подключение",
        "es": "Eliminar conexión"
    },
    "Delete connection '%s'?": {
        "zh_CN": "确定要删除连接“%s”吗？",
        "zh_TW": "確定要刪除連線「%s」嗎？",
        "ja": "接続 '%s' を削除しますか？",
        "ko": "연결 '%s'을(를) 삭제하시겠습니까?",
        "de": "Möchten Sie die Verbindung „%s“ löschen?",
        "fr": "Supprimer la connexion «\xa0%s\xa0»\xa0?",
        "ru": "Удалить подключение «%s»?",
        "es": "¿Eliminar conexión '%s'?"
    },
    "Delete selected connection": {
        "zh_CN": "删除所选连接",
        "zh_TW": "刪除所選連線",
        "ja": "選択した接続を削除",
        "ko": "선택한 연결 삭제",
        "de": "Ausgewählte Verbindung löschen",
        "fr": "Supprimer la connexion sélectionnée",
        "ru": "Удалить выбранное подключение",
        "es": "Eliminar conexión seleccionada"
    },
    "Duplicate selected connection": {
        "zh_CN": "复制所选连接",
        "zh_TW": "複製所選連線",
        "ja": "選択した接続を複製",
        "ko": "선택한 연결 복제",
        "de": "Ausgewählte Verbindung duplizieren",
        "fr": "Dupliquer la connexion sélectionnée",
        "ru": "Дублировать выбранное подключение",
        "es": "Duplicar conexión seleccionada"
    },
    "Save Connection": {
        "zh_CN": "保存连接",
        "zh_TW": "儲存連線",
        "ja": "接続を保存",
        "ko": "연결 저장",
        "de": "Verbindung speichern",
        "fr": "Enregistrer la connexion",
        "ru": "Сохранить подключение",
        "es": "Guardar conexión"
    },
    "Save and connect to this server": {
        "zh_CN": "保存并连接到此服务器",
        "zh_TW": "儲存並連線至此伺服器",
        "ja": "保存してこのサーバーに接続",
        "ko": "저장 후 이 서버에 연결",
        "de": "Speichern und mit diesem Server verbinden",
        "fr": "Enregistrer et se connecter à ce serveur",
        "ru": "Сохранить и подключиться к этому серверу",
        "es": "Guardar y conectar a este servidor"
    },
    "Save changes to this connection": {
        "zh_CN": "保存对此连接的更改",
        "zh_TW": "儲存對此連線的變更",
        "ja": "この接続への変更を保存",
        "ko": "이 연결에 대한 변경 사항 저장",
        "de": "Änderungen an dieser Verbindung speichern",
        "fr": "Enregistrer les modifications de cette connexion",
        "ru": "Сохранить изменения в этом подключении",
        "es": "Guardar cambios en esta conexión"
    },
    "Saved Connections": {
        "zh_CN": "已保存的连接",
        "zh_TW": "已儲存的連線",
        "ja": "保存済みの接続",
        "ko": "저장된 연결",
        "de": "Gespeicherte Verbindungen",
        "fr": "Connexions enregistrées",
        "ru": "Сохранённые подключения",
        "es": "Conexiones guardadas"
    },
    "Test Connection": {
        "zh_CN": "测试连接",
        "zh_TW": "測試連線",
        "ja": "接続テスト",
        "ko": "연결 테스트",
        "de": "Verbindung testen",
        "fr": "Tester la connexion",
        "ru": "Проверить подключение",
        "es": "Probar conexión"
    },
    "Test Result": {
        "zh_CN": "测试结果",
        "zh_TW": "測試結果",
        "ja": "テスト結果",
        "ko": "테스트 결과",
        "de": "Testergebnis",
        "fr": "Résultat du test",
        "ru": "Результат проверки",
        "es": "Resultado de la prueba"
    },
    "Testing...": {
        "zh_CN": "正在测试...",
        "zh_TW": "正在測試...",
        "ja": "テスト中...",
        "ko": "테스트 중...",
        "de": "Wird getestet...",
        "fr": "Test en cours...",
        "ru": "Проверка...",
        "es": "Probando..."
    },
    "Testing…": {
        "zh_CN": "正在测试…",
        "zh_TW": "正在測試…",
        "ja": "テスト中…",
        "ko": "테스트 중…",
        "de": "Wird getestet…",
        "fr": "Test en cours…",
        "ru": "Проверка…",
        "es": "Probando…"
    },
    "Remember password (stored in system keychain)": {
        "zh_CN": "记住密码 (安全保存在系统钥匙串中)",
        "zh_TW": "記住密碼 (安全儲存於系統鑰匙圈)",
        "ja": "パスワードを記憶 (システムキーチェーンに安全に保存)",
        "ko": "암호 저장 (시스템 키체인에 안전하게 보관)",
        "de": "Passwort merken (sicher im System-Schlüsselbund gespeichert)",
        "fr": "Mémoriser le mot de passe (dans le trousseau système)",
        "ru": "Запомнить пароль (в системной связке ключей)",
        "es": "Recordar contraseña (en el llavero del sistema)"
    },

    # Copy & Conflict Dialogs
    "Confirm File Overwrite": {
        "zh_CN": "确认文件覆盖",
        "zh_TW": "確認檔案覆寫",
        "ja": "ファイル上書きの確認",
        "ko": "파일 덮어쓰기 확인",
        "de": "Datei-Überschreiben bestätigen",
        "fr": "Confirmer le remplacement du fichier",
        "ru": "Подтвердить перезапись файла",
        "es": "Confirmar sobrescritura de archivo"
    },
    "Confirm overwrite of existing files (%d will be overwritten)": {
        "zh_CN": "确认覆盖已有文件 (共 %d 个文件将被覆盖)",
        "zh_TW": "確認覆寫現有檔案 (共 %d 個檔案將被覆寫)",
        "ja": "既存ファイルの上書きを確認 (%d 個のファイルが上書きされます)",
        "ko": "기존 파일 덮어쓰기 확인 (%d 개 파일이 덮어쓰기됩니다)",
        "de": "Überschreiben vorhandener Dateien bestätigen (%d Dateien werden überschrieben)",
        "fr": "Confirmer le remplacement des fichiers existants (%d seront écrasés)",
        "ru": "Подтвердить перезапись существующих файлов (будет перезаписано: %d)",
        "es": "Confirmar sobrescritura de archivos existentes (se sobrescribirán %d)"
    },
    "<b>File already exists at the destination.</b><br><br>": {
        "zh_CN": "<b>目标位置已存在同名文件。</b><br><br>",
        "zh_TW": "<b>目的端已存在同名檔案。</b><br><br>",
        "ja": "<b>保存先に同名のファイルが既に存在します。</b><br><br>",
        "ko": "<b>대상 위치에 동일한 파일이 이미 존재합니다.</b><br><br>",
        "de": "<b>Datei ist am Zielort bereits vorhanden.</b><br><br>",
        "fr": "<b>Le fichier existe déjà dans le dossier de destination.</b><br><br>",
        "ru": "<b>Файл с таким именем уже существует в папке назначения.</b><br><br>",
        "es": "<b>El archivo ya existe en el destino.</b><br><br>"
    },
    "<b>The destination directory already exists.</b><br><br>": {
        "zh_CN": "<b>目标位置已存在同名目录。</b><br><br>",
        "zh_TW": "<b>目的端已存在同名目錄。</b><br><br>",
        "ja": "<b>保存先に同名のフォルダーが既に存在します。</b><br><br>",
        "ko": "<b>대상 위치에 동일한 디렉터리가 이미 존재합니다.</b><br><br>",
        "de": "<b>Zielverzeichnis ist bereits vorhanden.</b><br><br>",
        "fr": "<b>Le dossier de destination existe déjà.</b><br><br>",
        "ru": "<b>Каталог с таким именем уже существует в папке назначения.</b><br><br>",
        "es": "<b>El directorio de destino ya existe.</b><br><br>"
    },
    "<b>Source:</b> %s<br>": {
        "zh_CN": "<b>源：</b>%s<br>",
        "zh_TW": "<b>來源：</b>%s<br>",
        "ja": "<b>ソース:</b> %s<br>",
        "ko": "<b>원본:</b> %s<br>",
        "de": "<b>Quelle:</b> %s<br>",
        "fr": "<b>Source\xa0:</b> %s<br>",
        "ru": "<b>Источник:</b> %s<br>",
        "es": "<b>Origen:</b> %s<br>"
    },
    "<b>Destination:</b> %s<br>": {
        "zh_CN": "<b>目标：</b>%s<br>",
        "zh_TW": "<b>目的端：</b>%s<br>",
        "ja": "<b>保存先:</b> %s<br>",
        "ko": "<b>대상:</b> %s<br>",
        "de": "<b>Ziel:</b> %s<br>",
        "fr": "<b>Destination\xa0:</b> %s<br>",
        "ru": "<b>Назначение:</b> %s<br>",
        "es": "<b>Destino:</b> %s<br>"
    },
    "Target file already exists. Overwrite?": {
        "zh_CN": "目标文件已存在。是否覆盖？",
        "zh_TW": "目的端檔案已存在。是否覆寫？",
        "ja": "対象ファイルが既に存在します。上書きしますか？",
        "ko": "대상 파일이 이미 존재합니다. 덮어쓰시겠습니까?",
        "de": "Zieldatei ist bereits vorhanden. Überschreiben?",
        "fr": "Le fichier de destination existe déjà. Remplacer\xa0?",
        "ru": "Целевой файл уже существует. Перезаписать?",
        "es": "El archivo de destino ya existe. ¿Sobrescribir?"
    },
    "Would you like to overwrite it?": {
        "zh_CN": "是否覆盖此项目？",
        "zh_TW": "是否覆寫此項目？",
        "ja": "上書きしますか？",
        "ko": "덮어쓰시겠습니까?",
        "de": "Möchten Sie es überschreiben?",
        "fr": "Voulez-vous le remplacer\xa0?",
        "ru": "Вы хотите перезаписать его?",
        "es": "¿Desea sobrescribirlo?"
    },
    "Copy selected %d files?": {
        "zh_CN": "复制所选的 %d 个文件？",
        "zh_TW": "複製所選的 %d 個檔案？",
        "ja": "選択した %d 個のファイルをコピーしますか？",
        "ko": "선택한 파일 %d 개를 복사하시겠습니까?",
        "de": "Ausgewählte %d Dateien kopieren?",
        "fr": "Copier les %d fichiers sélectionnés\xa0?",
        "ru": "Копировать выбранные файлы (%d шт.)?",
        "es": "¿Copiar los %d archivos seleccionados?"
    },
    "Move selected %d files?": {
        "zh_CN": "移动所选的 %d 个文件？",
        "zh_TW": "移動所選的 %d 個檔案？",
        "ja": "選択した %d 個のファイルを移動しますか？",
        "ko": "선택한 파일 %d 개를 이동하시겠습니까?",
        "de": "Ausgewählte %d Dateien verschieben?",
        "fr": "Déplacer les %d fichiers sélectionnés\xa0?",
        "ru": "Переместить выбранные файлы (%d шт.)?",
        "es": "¿Mover los %d archivos seleccionados?"
    },
    "Copy selected %s?": {
        "zh_CN": "复制所选的“%s”？",
        "zh_TW": "複製所選的「%s」？",
        "ja": "選択した '%s' をコピーしますか？",
        "ko": "선택한 '%s'을(를) 복사하시겠습니까?",
        "de": "Ausgewähltes „%s“ kopieren?",
        "fr": "Copier la sélection «\xa0%s\xa0»\xa0?",
        "ru": "Копировать выбранный объект «%s»?",
        "es": "¿Copiar '%s' seleccionado?"
    },
    "Move selected %s?": {
        "zh_CN": "移动所选的“%s”？",
        "zh_TW": "移動所選的「%s」？",
        "ja": "選択した '%s' を移動しますか？",
        "ko": "선택한 '%s'을(를) 이동하시겠습니까?",
        "de": "Ausgewähltes „%s“ verschieben?",
        "fr": "Déplacer la sélection «\xa0%s\xa0»\xa0?",
        "ru": "Переместить выбранный объект «%s»?",
        "es": "¿Mover '%s' seleccionado?"
    },
    "Background file copies and operations will appear here.": {
        "zh_CN": "后台文件复制与操作进度将显示在此处。",
        "zh_TW": "背景檔案複製與操作進度將顯示於此處。",
        "ja": "バックグラウンドでのファイルコピーや処理がここに表示されます。",
        "ko": "백그라운드 파일 복사 및 작업이 여기에 표시됩니다.",
        "de": "Hintergrund-Kopiervorgänge und Operationen werden hier angezeigt.",
        "fr": "Les copies de fichiers en arrière-plan et opérations s'afficheront ici.",
        "ru": "Здесь будут отображаться фоновые операции и копирование файлов.",
        "es": "Las copias de archivos en segundo plano y operaciones aparecerán aquí."
    },
    "Cancelling... Please wait.": {
        "zh_CN": "正在取消... 请稍候。",
        "zh_TW": "正在取消... 請稍候。",
        "ja": "キャンセル中... しばらくお待ちください。",
        "ko": "취소 중... 잠시 기다려 주세요.",
        "de": "Wird abgebrochen... Bitte warten.",
        "fr": "Annulation en cours... Veuillez patienter.",
        "ru": "Отмена... Пожалуйста, подождите.",
        "es": "Cancelando... Espere, por favor."
    },
    "Resuming... Please wait.": {
        "zh_CN": "正在恢复... 请稍候。",
        "zh_TW": "正在復原... 請稍候。",
        "ja": "再開中... しばらくお待ちください。",
        "ko": "다시 시작 중... 잠시 기다려 주세요.",
        "de": "Wird fortgesetzt... Bitte warten.",
        "fr": "Reprise en cours... Veuillez patienter.",
        "ru": "Возобновление... Пожалуйста, подождите.",
        "es": "Reanudando... Espere, por favor."
    },

    # Dialog Selectors in German
    "Select Archive": {
        "zh_CN": "选择压缩包", "zh_TW": "選取壓縮檔", "ja": "アーカイブを選択", "ko": "압축 파일 선택",
        "de": "Archiv auswählen", "fr": "Sélectionner une archive", "ru": "Выбрать архив", "es": "Seleccionar archivo comprimido"
    },
    "Select Combined Destination": {
        "zh_CN": "选择合并后的目标位置", "zh_TW": "選取合併後的目的端位置", "ja": "結合後の保存先を選択", "ko": "결합 대상 위치 선택",
        "de": "Ziel für Zusammenführung auswählen", "fr": "Sélectionner la destination combinée", "ru": "Выбрать путь для объединённого файла", "es": "Seleccionar destino combinado"
    },
    "Select Destination Directory": {
        "zh_CN": "选择目标目录", "zh_TW": "選取目的端目錄", "ja": "保存先フォルダーを選択", "ko": "대상 디렉터리 선택",
        "de": "Zielverzeichnis auswählen", "fr": "Sélectionner le dossier de destination", "ru": "Выбрать каталог назначения", "es": "Seleccionar directorio de destino"
    },
    "Select Input File": {
        "zh_CN": "选择输入文件", "zh_TW": "選取輸入檔案", "ja": "入力ファイルを選択", "ko": "입력 파일 선택",
        "de": "Eingabedatei auswählen", "fr": "Sélectionner le fichier source", "ru": "Выбрать исходный файл", "es": "Seleccionar archivo de entrada"
    },
    "Select Output Directory": {
        "zh_CN": "选择输出目录", "zh_TW": "選取輸出目錄", "ja": "出力先フォルダーを選択", "ko": "출력 디렉터리 선택",
        "de": "Ausgabeverzeichnis auswählen", "fr": "Sélectionner le dossier de sortie", "ru": "Выбрать каталог вывода", "es": "Seleccionar directorio de salida"
    },
    "Select SSH Private Key": {
        "zh_CN": "选择 SSH 私钥", "zh_TW": "選取 SSH 私鑰", "ja": "SSH秘密鍵を選択", "ko": "SSH 프라이빗 키 선택",
        "de": "Privaten SSH-Schlüssel auswählen", "fr": "Sélectionner la clé privée SSH", "ru": "Выбрать закрытый ключ SSH", "es": "Seleccionar clave privada SSH"
    },
    "Select Search Start Directory": {
        "zh_CN": "选择搜索起始目录", "zh_TW": "選取搜尋起始目錄", "ja": "検索開始フォルダーを選択", "ko": "검색 시작 디렉터리 선택",
        "de": "Startverzeichnis für Suche auswählen", "fr": "Sélectionner le dossier de départ de la recherche", "ru": "Выбрать начальный каталог поиска", "es": "Seleccionar directorio de inicio de búsqueda"
    },

    # Multi-Rename Tool Tokens
    "[E]=Extension, [C]=Counter": {
        "zh_CN": "[E]=扩展名, [C]=计数器",
        "zh_TW": "[E]=副檔名, [C]=計數器",
        "ja": "[E]=拡張子, [C]=カウンター",
        "ko": "[E]=확장자, [C]=카운터",
        "de": "[E]=Erweiterung, [C]=Zähler",
        "fr": "[E]=Extension, [C]=Compteur",
        "ru": "[E]=Расширение, [C]=Счётчик",
        "es": "[E]=Extensión, [C]=Contador"
    },
    "[N]=Name, [N1-5]=Chars 1-5, [E]=Ext, [C]=Counter, [Y][M][D]=Date, [h][m][s]=Time": {
        "zh_CN": "[N]=文件名, [N1-5]=字符1-5, [E]=扩展名, [C]=计数器, [Y][M][D]=年月日, [h][m][s]=时分秒",
        "zh_TW": "[N]=名稱, [N1-5]=字元1-5, [E]=副檔名, [C]=計數器, [Y][M][D]=年月日, [h][m][s]=時分秒",
        "ja": "[N]=名前, [N1-5]=文字1-5, [E]=拡張子, [C]=カウンター, [Y][M][D]=日付, [h][m][s]=時刻",
        "ko": "[N]=이름, [N1-5]=글자 1-5, [E]=확장자, [C]=카운터, [Y][M][D]=날짜, [h][m][s]=시간",
        "de": "[N]=Name, [N1-5]=Zeichen 1-5, [E]=Erw., [C]=Zähler, [Y][M][D]=Datum, [h][m][s]=Uhrzeit",
        "fr": "[N]=Nom, [N1-5]=Car. 1-5, [E]=Ext, [C]=Compteur, [Y][M][D]=Date, [h][m][s]=Heure",
        "ru": "[N]=Имя, [N1-5]=Символы 1-5, [E]=Расш., [C]=Счётчик, [Y][M][D]=Дата, [h][m][s]=Время",
        "es": "[N]=Nombre, [N1-5]=Caract. 1-5, [E]=Ext, [C]=Contador, [Y][M][D]=Fecha, [h][m][s]=Hora"
    },
    "Name collisions detected. Please resolve duplicates before renaming.": {
        "zh_CN": "检测到文件名冲突。请在重命名之前解决重复名称。",
        "zh_TW": "偵測到檔案名稱衝突。請在重新命名之前解決重複名稱。",
        "ja": "ファイル名の競合が検出されました。リネームを実行する前に重複を解消してください。",
        "ko": "파일 이름 충돌이 감지되었습니다. 이름을 바꾸기 전에 중복을 해결하세요.",
        "de": "Namenskonflikte erkannt. Bitte beheben Sie Duplikate vor dem Umbenennen.",
        "fr": "Conflits de noms détectés. Veuillez résoudre les doublons avant de renommer.",
        "ru": "Обнаружены конфликты имён. Устраните дубликаты перед переименованием.",
        "es": "Se detectaron colisiones de nombres. Resuelva los duplicados antes de renombrar."
    },

    # Search & Split Media Presets
    "0 files found. Try Deep Scan for full directory traversal.": {
        "zh_CN": "未找到匹配文件。可尝试使用“深度扫描”遍历所有子目录。",
        "zh_TW": "找不到符合的檔案。可嘗試使用「深度掃描」遍歷所有子目錄。",
        "ja": "該当するファイルが見つかりませんでした。すべての階層を検索するには「詳細スキャン」をお試しください。",
        "ko": "일치하는 파일을 찾을 수 없습니다. 모든 하위 디렉터리를 탐색하려면 '정밀 스캔'을 시도해 보세요.",
        "de": "Keine Dateien gefunden. Versuchen Sie Tiefenscan für eine vollständige Verzeichnisdurchsuchung.",
        "fr": "Aucun fichier trouvé. Essayez l'analyse approfondie pour parcourir tous les sous-dossiers.",
        "ru": "Файлы не найдены. Попробуйте глубокое сканирование для полного обхода каталогов.",
        "es": "No se encontraron archivos. Pruebe el análisis profundo para recorrer todos los subdirectorios."
    },
    "1.44 MB (Floppy)": {
        "zh_CN": "1.44 MB (软盘)", "zh_TW": "1.44 MB (軟碟)", "ja": "1.44 MB (フロッピー)", "ko": "1.44 MB (플로피 디스크)",
        "de": "1,44 MB (Diskette)", "fr": "1,44 Mo (Disquette)", "ru": "1,44 МБ (Дискета)", "es": "1,44 MB (Disquete)"
    },
    "100 MB (ZIP Drive)": {
        "zh_CN": "100 MB (ZIP 驱动盘)", "zh_TW": "100 MB (ZIP 磁碟)", "ja": "100 MB (ZIP ドライブ)", "ko": "100 MB (ZIP 드라이브)",
        "de": "100 MB (ZIP-Laufwerk)", "fr": "100 Mo (Lecteur ZIP)", "ru": "100 МБ (ZIP-диск)", "es": "100 MB (Unidad ZIP)"
    },
    "650 MB (CD)": {
        "zh_CN": "650 MB (CD 光盘)", "zh_TW": "650 MB (CD 光碟)", "ja": "650 MB (CD)", "ko": "650 MB (CD)",
        "de": "650 MB (CD)", "fr": "650 Mo (CD)", "ru": "650 МБ (CD)", "es": "650 MB (CD)"
    },
    "700 MB (CD)": {
        "zh_CN": "700 MB (CD 光盘)", "zh_TW": "700 MB (CD 光碟)", "ja": "700 MB (CD)", "ko": "700 MB (CD)",
        "de": "700 MB (CD)", "fr": "700 Mo (CD)", "ru": "700 МБ (CD)", "es": "700 MB (CD)"
    },
    "4.7 GB (DVD)": {
        "zh_CN": "4.7 GB (DVD 光盘)", "zh_TW": "4.7 GB (DVD 光碟)", "ja": "4.7 GB (DVD)", "ko": "4.7 GB (DVD)",
        "de": "4,7 GB (DVD)", "fr": "4,7 Go (DVD)", "ru": "4,7 ГБ (DVD)", "es": "4,7 GB (DVD)"
    },
    "Double-click to change sync action": {
        "zh_CN": "双击更改同步操作",
        "zh_TW": "連按兩下以變更同步動作",
        "ja": "ダブルクリックで同期アクションを変更",
        "ko": "더블 클릭하여 동기화 작업 변경",
        "de": "Doppelklicken, um die Synchronisierungsaktion zu ändern",
        "fr": "Double-cliquer pour modifier l'action de synchronisation",
        "ru": "Двойной щелчок для изменения действия синхронизации",
        "es": "Doble clic para cambiar la acción de sincronización"
    }
}

def clean_spaced_chinese(text: str) -> str:
    cleaned = re.sub(r'([\u4e00-\u9fa5])\s+([\u4e00-\u9fa5])', r'\1\2', text)
    cleaned = re.sub(r'([\u4e00-\u9fa5])\s+([\u4e00-\u9fa5])', r'\1\2', cleaned)
    return cleaned

def main():
    print(f"Applying Module 3 polished dialogs across {len(tier1)} languages...")
    
    # 1. Update PO files
    for lang in tier1:
        po_path = REPO_ROOT / f"src/atbcmder/locale/{lang}/LC_MESSAGES/atbcmder.po"
        po = polib.pofile(str(po_path))
        count = 0
        
        # Pass 1: Apply explicitly curated translations
        for msgid, trans_map in M3_POLISHED.items():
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
    for msgid, translations in M3_POLISHED.items():
        for lang, target_str in translations.items():
            valid, safe_str = validate_and_fix_placeholders(msgid, target_str)
            if valid and lang in CURATED_TRANSLATIONS:
                CURATED_TRANSLATIONS[lang][msgid] = safe_str

    glossary_path = REPO_ROOT / "scripts/glossary_data.py"
    with open(glossary_path, "w", encoding="utf-8") as f:
        f.write('"""\nCurated terminology and polished native translations for ATBCmder.\n"""\nfrom __future__ import annotations\n\n')
        f.write(f"CURATED_TRANSLATIONS: dict[str, dict[str, str]] = {repr(CURATED_TRANSLATIONS)}\n")
    print("Successfully updated scripts/glossary_data.py with Module 3 terms.")

if __name__ == "__main__":
    main()
