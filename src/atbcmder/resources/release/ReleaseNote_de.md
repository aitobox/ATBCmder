CurrentVersion: 4.3.0

Release Note:
===========

## 4.3.0 (2027-01-02)

- **Speed-First-Universal-Viewer & Großes Markdown in Teilen**: Universeller Viewer und Dateipanels mit Fokus auf Geschwindigkeit und Unterstützung neuer Dateiformate verbessert (Epic #505, #520), inklusive früher, stückweiser Darstellung sehr großer Markdown-Dateien (#521)
- **Integrierter ATBOffice-Viewer & -Editor**: Direktes Anzeigen und Bearbeiten von Office-Dokumenten über die eingebettete ATBOffice-Engine (#496, #503), ergänzt durch Smoke-Tests für verschlüsselte Office-Dateien und Nuitka-Abhängigkeits-Preflight
- **SQLite-Workbench**: Umfangreiche SQLite-Datenbankexploration mit geschützter Zellenbearbeitung (#486, #495)
- **Disk-Benchmark & Teststabilität**: Anzeige aller Ergebniszeilen im Disk-Benchmark behoben (#484, #485) und Command-Registry nach dynamischen Toolbar-Tests sauber zurückgesetzt (#504)

## 4.2.0 (2026-12-31)

- **Stylish-Theme-Dateipanels**: Umfassende Überarbeitung der Dateipanels im Stylish-Theme mit vereintem Tab-Karten-Rahmen, Laufwerk-Chip, kompakter Fußzeile mit Echtzeit-Details zum ausgewählten Element, Zeilengruppierung, Cursor-Ebenen, proportionalen Größenbalken, zwischengespeicherten Panel-Statistiken sowie verfeinerter Tooltip- und Abstandsdarstellung (#468, #475)
- **Stylish-Dialogdesign & Systemwerkzeuge**: Neugestaltung von Suche, Netzwerkverbindung, Optionen und Dateioperations-Dialogen (Mehrfachumbenennung, Kopieren, Archiv, Eigenschaften, Verzeichnisse synchronisieren) sowie Systemwerkzeug-Panels und Statusleisten-HUD-Tags mit reduziertem hartkodiertem Farbanteil
- **Schnellverbindung & VFS/SFTP/FTPS-Fixes**: Behebung wiederholter Passwortabfragen bei Schnellverbindungen und vorhandenen SSH-Schlüsseln, korrekte Übernahme aktueller bzw. ungespeicherter Verbindungsoptionen und neuester Anmeldedaten, FTPS-Zertifikatsprüfung für Archive ohne falsche Verbindungswiederverwendung sowie korrekte IPv6-`::`-Adressanalyse (#477–#483)
- **Linux-Teststabilität**: Behebung sporadischer Fehlalarme („probe descendant still alive“) bei `atbsys`-Tests unter Linux (#476)

## 4.1.0 (2026-12-29)

- Einheitliches Kartenlayout & ausgewogene Icongrößen in der Miniaturansicht: Kartenabmessungen über alle Dateitypen und Vorschauzustände hinweg vereinheitlicht sowie Proportionen von Ordner-, semantischen Datei- und Bildvorschau-Icons für ein ruhigeres, harmonisches Rasterbild ausbalanciert

## 4.0.3 (2026-12-29)

- SMB-Freigabe-Verbindungstest, Unterordnerzugriff & Timeout-Korrekturen: SMB-„Verbindung testen“ wieder funktionsfähig gemacht und sichergestellt, dass stets ein klares Ergebnis gemeldet wird (Fixes #463, #465); Öffnen von Unterordnern und Dateien auf eingehängten SMB-Freigaben behoben (Fixes #464, #466) sowie gespeichertes Timeout beim SMB-Verbindungsaufbau korrekt angewendet (#467)
- Ausrichtung der Schaltflächen im Verbindungsmanager: Untere Aktionsschaltflächen im Verbindungsmanager-Dialog sauber ausgerichtet und Überlappungen mit Statusmeldungen verhindert

## 4.0.2 (2026-12-28)

- Stapelreihenfolge von macOS-Sheets & Konfliktdialogen korrigiert: Verhindert, dass sich macOS-Sheets, Dateikonflikt- und Bestätigungsdialoge hinter aktiven modalen Fenstern öffnen, sodass Eingabeaufforderungen stets sauber im Vordergrund erscheinen
- macOS-x86-Race-Conditions & Timeouts bei nativer Datenträgerabfrage behoben: Native macOS-Datenträgermetriken in `atbsys` gegen Timeouts optimiert sowie asynchrone Wettlaufbedingungen in Transfer-Workern und macOS-x86-CI-Tests behoben

## 4.0.1 (2026-12-27)

- Tab-bezogene Speicherung fester Spaltenbreiten & Header-Drag-Fix: Manuell angepasste feste Spaltenbreiten werden nun pro Tab sitzungsübergreifend gespeichert, sodass benutzerdefinierte Layouts erhalten bleiben; zudem wurde die Drag-Erkennung beim Ziehen von Spaltenköpfen in der Dateiansicht korrigiert

## 4.0.0 (2026-12-23)

- Sauberer FSEvents-Abbau beim Beenden: Hänger beim Abbau des `FSEvents`-Watchers sowie redundante Watcher-Neustarts beim Schließen von Tabs oder Beenden der Anwendung behoben
- Abstand des Lizenz-Badges in der Hauptsymbolleiste: Rechten Außenabstand für das Lizenz-Status-Badge in der Hauptsymbolleiste für ein ausgewogenes Layout ergänzt

## 3.9.0 (2026-12-23)

- Speicheroptimierung für Fotos, App-Icon & Startvorgang: Speicherbedarf beim Betrachten von Fotos, Laden des App-Icons und beim Anwendungsstart deutlich reduziert für einen schlankeren Laufzeit-Footprint (#462)
- Fortschrittsanzeige & Inline-Schaltflächen in Dialogen ohne Abschneiden: Dialoglayouts und Abstände angepasst, damit Prozentangaben von Fortschrittsbalken sowie Inline-Schaltflächen auch bei schmaler Breite nicht abgeschnitten werden
- Archiv-Abschluss & Startspeicher-Teststabilität: Verhindert, dass `ArchiveDialog.done` bereits abgeschlossene Worker abbricht oder leert, und Hänger des Tutorial-Dialogs in `test_startup_memory` behoben

## 3.8.0 (2026-12-22)

- Natives macOS-Design für modale Dialoge: Modale Dialoge mit nativen macOS-Sheets, nahtlosen Titelleisten (Blended Titlebars) und fein gezeichnetem Fensterrahmen (Chrome) für optimale Systemintegration veredelt (#461)
- macOS-Titelleiste zentriert, Doppelklick & Retina-Pfeilicons korrigiert: Fenstertitel und Ordnersymbol in der macOS-Titelleiste zentriert, Doppelklick-Verhalten der Titelleiste korrigiert und Retina-Darstellung gerichteter Symbolleisten-Icons verbessert
- Persistentes Seitenleisten-Layout & 50/50-Baumaufteilung: Verzeichnisbaum in der Seitenleiste standardmäßig in der unteren Hälfte mit gleichmäßiger 50/50-Teilung platziert sowie Breite, Teilungsverhältnis und eingeklappte Bereiche sitzungsübergreifend gespeichert
- Stabilität der Fenstertitel-Tests: In Fenstertitel-Tests das Abschließen der asynchronen Panel-Navigation abgewartet, um Timing-Schwankungen auszuschließen

## 3.7.0 (2026-12-21)

- Apple HIG Visuelles & Interaktions-Redesign: Visuelle Hierarchie, Steuerelement-Proportionen, Abstands-Rhythmus und Oberflächen-Styling gemäß den Apple Human Interface Guidelines grundlegend neu gestaltet, bei Beibehaltung des vertrauten Menüleisten-Layouts (Epic #447, #459)
- Transmit- & Finder-Feinschliff mit plattformübergreifender Finder-Seitenleiste: Verfeinerte Optik nach dem Vorbild von Transmit und Finder sowie neue plattformübergreifende Finder-Seitenleiste eingeführt (Fixes #460); Standard-Icongröße der oberen Symbolleiste auf kompakte 28px reduziert und Fenstertitel mit aktiver Panelseite sowie aktuellem Ordner synchronisiert
- Menü-Disambiguierung & Glossar-i18n-Fixes: Kontextmehrdeutigkeiten wie `Datei -> Ansicht` (`File -> View`) aufgelöst, Menü- und Dialogübersetzungen verfeinert und UTF-8-Byte-Offset-Beschädigungen in `glossary_data.py` behoben
- Intel-Mac-Testzuverlässigkeit: Alle fünf beim 3.6.0-Lauf auf Intel-Macs (`x86_64`) aufgetretenen Testfehler behoben (Fixes #446)

## 3.6.0 (2026-12-18)

- Einheitliche plattformübergreifende Release-Dateinamen: Alle macOS- und Linux-Release-Paketnamen nach dem Schema `ATBCmder-<ver>-<os>-<arch>` vereinheitlicht, um Downloads klarer und den Updater-Abgleich konsistenter zu gestalten
- Härtung von Systembereinigung & Dokumentations-Deployment: `lsof`-Timeouts in der Systembereinigung für hohe Systemlast erhöht und Handbücher aktualisiert; Artefakt-Index-Wettläufe sowie Namenskollisionen bei Wiederholungsläufen im `deploy-pages`-Workflow beseitigt
- Isolation & Stabilität der Testsuite: Hängengebliebene Qt-Modifikatortasten zwischen Tests in `conftest` zurückgesetzt, Warten auf den vollständigen `FileSystemModel`-Ladevorgang in Archiv-VFS-Tests sichergestellt und `docs/guide` von Hygiene-Prüfungen ausgenommen

## 3.5.1 (2026-12-18)

- Standardisierte Linux-Pakete, ARM64 DEB/RPM & automatisierte Repos: Einheitliche Paketnamen über alle Plattformen hinweg eingeführt, Linux-ARM64-`.deb`- und `.rpm`-Pakete ergänzt, GPG-signierte APT/RPM-Repositories sowie AUR-Updates automatisiert und die Asset-Erkennung im Updater angepasst
- Dokumentationsabgleich für Linux-Unterstützung: Benutzerhandbuch für Downloads, Erste Schritte, Tastenkürzel, Power-Tools und FAQs vollständig auf Linux und macOS abgeglichen
- Stabilität der Watcher-Tests: Setup-Debounce-Timer und ausstehende Kind-Ereignisse vor Ruhe-Prüfungen in Verzeichnisüberwachungstests geleert, um Timing-Schwankungen zu vermeiden

## 3.5.0 (2026-12-16)

- Vollständiger Linux-Desktop-Port & Runtime-Härtung: ATBCmder offiziell auf Linux-Desktops (Wayland und X11) portiert, einschließlich gehärteter Ubuntu-Runtime, `atbsys`-Toolchain-Erkennung und Desktop-Tests (Epic #420, Fixes #436, #437); Linux-Laufwerksliste auf benutzerrelevante Einhängepunkte gefiltert
- Dual-Arch-Linux-Portable-Tarballs & Dokumentation: Automatisierte x86_64- und ARM64-Builds für portable Linux-Tarballs mit einheitlichem `bin/atbcmder`-Starter eingeführt (Epic #438, Fixes #445); Linux-Installations- und Nutzungsanleitung ergänzt sowie einen Anwendungs-Screenshot in der README hinterlegt
- GitHub Releases als primärer Update-Kanal mit CDN-Fallback: Den integrierten Updater auf **GitHub Releases** als primären Update-Kanal mit automatischem CDN-Fallback für zuverlässige plattformübergreifende Auslieferung umgestellt
- Open-Source-Dokumentation & AGPLv3/Kommerzielle Doppellizenzierung: Beitragsrichtlinien und Dokumentation für die AGPLv3-/kommerzielle Doppellizenzierung finalisiert sowie ungenutzte Konfigurationsdateien und versionierte Provisioning-Profile entfernt

## 3.4.0 (2026-12-14)

- WebDAV-Remote-Root-Beibehaltung, Streaming-Transfers & Stat-Fixes: Konfiguriertes WebDAV-Remote-Root-Präfix über Pfadoperationen hinweg erhalten sowie Streaming-Dateiübertragungen, `stat`-Abfragen und die Sitzungscache-Pfadauflösung im VFS korrigiert
- FTP-ABOR-Verbindungsabbruch-Resilienz: `EOFError` beim Schließen der Verbindung durch einen FTP-Server während `ABOR` am Stream-Ende abgefangen und die Verbindung für nachfolgende Vorgänge sicher zurückgesetzt

## 3.3.0 (2026-12-13)

- Dateübergreifende Zoom-Beibehaltung im Bildbetrachter: Im F3-Bildbetrachter bleiben die aktuelle Zoomstufe und Ansicht beim Wechseln zwischen Bildern erhalten, bis das Fenster geschlossen wird—ideal für Serienansichten und Detailvergleiche (Fixes #410, #412)
- FTP-VFS-Stabilität, Verbindungstrennung & Non-REST-Kompatibilität: Zugriffe auf geteilte FTP-Verbindungen werden serialisiert und Dateikopien erhalten eigene Verbindungen, um Befehlsüberschneidungen auszuschließen (Fixes #417); FTP-Panels verbinden sich automatisch neu, nachdem ein Server eine inaktive Verbindung getrennt hat (Fixes #415, #416); Kopieren auf FTP-Servern ohne `REST`-Unterstützung ermöglicht (Fixes #411, #414)
- Catch-up-Poll-Worker unter Scandir-Guard: Der Hintergrund-Catch-up-Poll-Worker darf Verzeichnisse nun sauber unter dem GUI-Thread-`scandir`-Guard scannen (Fixes #413)

## 3.2.0 (2026-12-06)

- Natives macOS `getattrlistbulk`-Listing & inkrementelles FSEvents-Watching: Ordnerauflistung auf macOS `getattrlistbulk` mit Ein-String-Namenssortierung umgestellt für deutlich schnelleres Laden großer Verzeichnisse, inklusive Normalisierung negativer APFS-`tv_nsec`-Zeitstempel vor 1970 (Fixes #409); Ordnerüberwachung auf natives `FSEvents` mit gezielter Einzel-Eintrag-Aktualisierung umgestellt und veraltete Timer in Flachansicht/Neuladen gestoppt (Fixes #403, #404)
- Kleinere DMG/PKG-Pakete, schnellerer Start & Leerlauf-Ressourcenfreigabe: DMG- und App-Store-PKG-Größe durch Migration von WebDAV auf `webdavclient3` und Entfernen von `google-genai` deutlich reduziert (Fixes #406) sowie `LSMinimumSystemVersion 13.0` für arm64 App Store PKGs gesetzt; Start durch verzögertes Laden des Stream-Copy-Workers und gecachte Kontrastkorrekturen beschleunigt (Fixes #407); Video-GPU-Speicher, Allocator-Pages und Panel-Zyklen beim Schließen des Viewers freigegeben (Fixes #408) und `atbsys`-Statusüberwachung bei unsichtbarer Status-UI gestoppt
- F3-Audio-Mini-Bar & Viewer/Editor-Stabilität: `F3` auf Audiodateien stellt den Titel nun voran und startet sofort die Wiedergabe bei aktiver Hintergrund-Mini-Bar; Geometrie-Wiederherstellung des Viewers bis zum Aufbau der Oberfläche verzögert und `changeEvent` abgesichert; `QFileSystemWatcher` bei veralteten macOS-`kqueue`-Pfaden zurückgesetzt und „Einstellungen“ im Konfigurationsmenü wiederhergestellt
- VFS-Protokollhärtung & Property-Based-Tests: `verify_ssl`-Prüfung für WebDAV beibehalten und Einhängen verketteter Archive über SMB ermöglicht; Property-Based-Tests für frühere Fixes ergänzt, wodurch fünf subtile Randfehler entdeckt und behoben wurden (Fixes #405)

## 3.1.0 (2026-12-02)

- Dreistufige Modernisierung von F3-Viewer & F4-Editor: Phasen 0–2 der Überarbeitung von Universal-Viewern und Texteditor abgeschlossen, wodurch Stabilität, UI-Konsistenz und Funktionsumfang deutlich gesteigert wurden (Epics #363, #370, #377, Fixes #385, #399, #402); unerwünschtes automatisches Kopieren von Textauswahlen in die Zwischenablage im F4-Editor behoben (Fixes #360, #362)
- Volle RAR/RAR5-Archivunterstützung & vollständige Befehlsparität: Extraktion, Packen, VFS-Durchsuchen und Prüfen von RAR-Archiven inklusive `bsdtar`-Kompatibilität unter macOS 12/13 hinzugefügt (Epic #339, Fixes #344); alle verbliebenen Stub-Befehle in Mark/Sort, File/Panel, Window/Tools und Eject beseitigt, **Script Manager** und **Disk Benchmark** veröffentlicht (Epic #318, Fixes #347–#354) sowie `F9` / `Cmd+R` zum Aktualisieren verknüpft (Fixes #338, #356)
- Laufzeit-Speicher-/CPU-Optimierung & ruckelfreie Fenstergrößenänderung: Umfassende Speicher- und CPU-Optimierungen im laufenden Betrieb senken Grundlast und Ressourcenverbrauch spürbar (Epic #387, Fixes #388–#398, #401); Verzögerungen beim Vergrößern/Verkleinern des Hauptfensters über Zeichen-, Layout- und Ereignispfade beseitigt (#386) sowie Höhen-Endlosschleifen im Eigenschaftendialog und Pfadabschneidungen im Fortschrittsdialog behoben
- macOS-natives Design-Update: Minimalistisches Line-Art-Icon & Retina-Grafiken: Anwendungs- und Tray-Symbol im klaren, minimalistischen Line-Art-Stil neu gestaltet (Fixes #359, #361) und klassische 24x24-Theme-Icons auf Retina-Qualität angehoben (#345); Abstände auf Design-Tokens vereinheitlicht (#334, #335) sowie macOS-Menürollen und Tastenkürzelkonflikte bereinigt (Epics #285, #297, Fixes #329, #332)
- Solides Engineering-Fundament: Authentische 31-Sprachen-Kataloge & Pyright-Gate: Wörtliche Maschinenübersetzungen in allen 31 Sprachkatalogen überprüft und korrigiert (Epic #305, Fixes #336, #337); `pyright`-Typprüfung und Test-Timeouts in die CI integriert (Epic #311, #343); Sync-Worker aus `MainWindow` nach `core/` ausgelagert sowie stille Ausnahmebehandlungen und Signal-Lecks beseitigt (Epics #289, #314, #326, #331)

## 3.0.0 (2026-11-26)

- Responsiver Symbolleisten-Überlauf & UI-Feinschliff: Wiederverwendbarer responsiver Symbolleisten-Überlauf-Controller samt dynamischem Dropdown-Menü für Hauptfenster, Dateipanel-Köpfe und Viewer-Leisten eingeführt, sodass Schaltflächen bei schmalen Fenstern sauber eingeklappt werden (Fixes #274-#276, #278-#280); Kontextmenü am Spaltenkopf zur direkten Spaltenkonfiguration hinzugefügt (Fixes #269, #283), schwebende Pfeil-Overlays für Trackpad-Wischgesten ergänzt (Fixes #267, #282) und Öffnen fokussierter Ordner oder Archive im gegenüberliegenden Panel per `Cmd+Left/Right` ermöglicht (Fixes #261, #270); `QToolButton`-Popup-Styling, Cloud-Formularausrichtung sowie automatisches Zurücksetzen des Schnellfilters bei Verzeichniswechsel/Aktualisierung verfeinert (Fixes #254, #256, #268, #271)
- Überarbeitung von TransferQueue-Engine & „Zur Warteschlange hinzufügen (F2)“: `TransferQueue`-Engine für zuverlässige Ausführung, sofortigen Abbruch, präzise Fortschrittsverfolgung und Aufgabenverlauf gehärtet (Fixes #258, #263); Dialog „Hintergrundvorgänge“ mit stabiler Auswahl, Einzelaufgabenaktionen und Live-Fortschritt neu gestaltet (Fixes #259, #264); `F2`-Warteschlangen-Workflow mit Hauptfenster-Anzeige, Fehlermeldungen und sicherem Beenden vervollständigt (Fixes #260, #266)
- Umfassendes P0/P1/P2-Codebase-Audit (Batches 1–10): 10-teiliges Sicherheits-, Stabilitäts- und Korrektheitsaudit über Dateioperationen, VFS-Protokolle, Universal-Viewer, Editoren, Systemwerkzeuge, Themes und Dialoge abgeschlossen—inklusive sicherem Shell-Quoting, LLM-XML-Schwärzung, Schutz vor Top-Level-Junctions und FIFO-Spezialdateien, `py7zr >= 1.0`-Unterstützung in `SevenZipFileSystem`, Auflösung von `QProcess`-Signalzyklen in `AtbSysBridge` sowie Beseitigung von Qt-Disconnect-Warnungen
- Bereinigung des Befehlssystems & 31-Sprachen-Lokalisierung: Nicht implementierte Stub-Befehle aus UI-Editoren gefiltert, einheitliches Feedback ergänzt, Befehlsaliase verknüpft (Fixes #265, #281) und nicht implementierte Optionen in den Hotlist-Einstellungen ausgeblendet (Fixes #255, #284); `atbcmder.pot` synchronisiert sowie Übersetzungen, Platzhalter-Korrekturen und `.mo`-Kompilierung für alle 31 Sprachen abgeschlossen
- 13-Domain-Testarchitektur, erweitertes Ruff-Gate & Dokumentationsabgleich: Testsuite zur besseren Isolation und Wartbarkeit in 13 Domain-Pakete (`tests/core`, `tests/vfs`, `tests/viewer` usw.) gegliedert (Refs #253, #262); erweitertes `ruff`-CI-Lint-Gate aktiviert und Benutzerhandbücher, Tastenkürzel sowie Release-Dokumentation für 2.4–2.9 synchronisiert

## 2.9.0 (2026-11-22)

- Aktualisiertes interaktives Tutorial & „Pfad eingeben & los“-Schaltfläche: Interaktives Einführungstutorial auf v2.8+-Funktionen wie benutzerdefinierte Spaltenlayouts, Tab-Sperrung und Pinyin-Schnellsuche aktualisiert (Fixes #250); neue Schaltfläche „Vollständigen Pfad eingeben und wechseln“ in der Pfadleiste für direkte Pfadeingabe und sofortige Navigation hinzugefügt (Fixes #247)
- `Cmd+K`-Tab-Sperrumschaltung, Menü-Tastenkürzel & Trackpad-Feinabstimmung: Tastenkürzel im macOS-Tab-Kontextmenü sichtbar gemacht und `Cmd+K` zum schnellen Umschalten der Tab-Sperre eingeführt; Kompatibilität horizontaler Trackpad-Wischgesten verbessert und Auslöseempfindlichkeit präzise abgestimmt (Fixes #185)
- Sandbox-sicherer Systemstatus, klare Bereinigungsergebnisse & Terminal-Übergabe: Sandbox-sichere Top-Processes-Überwachung im Systemstatus aktiviert und Einfrieren der Liste laufender Anwendungen behoben (Fixes #249); Systembereinigung zeigt nun reale Größen und präzise Gründe für beibehaltene Elemente (Fixes #248); Terminalaufrufe unter macOS App Sandbox nutzen nun sicheres Verzeichnisöffnen mit Zwischenablage-Übergabe

## 2.8.0 (2026-11-15)

- Anpassbare Spaltensichtbarkeit und -reihenfolge im Dateipanel: In den Einstellungen unter „Dateiansichten (File Views)“ lassen sich nun Sichtbarkeit und Reihenfolge einzelner Spalten (Größe, Geändert, Attribute, Erweiterung usw.) flexibel festlegen, um das Layout optimal an Arbeitsabläufe und Bildschirmgrößen anzupassen (Fixes #237, #246)
- Umfassende Schutzmaßnahmen für Transfers, Löschvorgänge und Spezialdateien: Transfer-Engines beachten nun konsequent Umbenennen-Antworten und Konfliktrichtlinien (Fixes #226, #236); Netzwerk-VFS-Transfers und -Löschungen folgen niemals Symlinks in Löschvorgänge (Fixes #227, #238); Stream-Kopie und Verzeichnissynchronisation melden unlesbare Teilbäume zuverlässig und blockieren nicht mehr bei FIFOs oder Spezialdateien (Fixes #200, #228, #242); permanentes Löschen von Verzeichnissen ist jetzt abbrechbar und die Papierkorb-Aktion der Speicheranalyse läuft im Hintergrund (Fixes #202, #221); der macOS-Papierkorb-Fallback verhindert AppleScript-Injection sowie das Löschen von Symlink-Zielen und klassifiziert Fehler sowie übersprungene Elemente präzise (Fixes #198, #199, #209, #210)
- Worker-Lebenszyklus, Panel-Interaktion und Speichersicherheit: Fehler behoben, bei dem Such- und Größenberechnungs-Worker nicht abbrechbar waren und das Ersetzen laufender QThreads zum Absturz führte (Fixes #231, #243); direktes Umbenennen in Flach- und Suchansichten aktiviert und verhindert, dass Hintergrundaktualisierungen den Navigationsfokus stehlen (Fixes #230, #240); Speicherpfade in Texteditor und Diff-Viewer gegen Dateibeschädigungen gehärtet (Fixes #232, #241); Anwendung direkt geöffneter Optionen und Vormerken von Favoriten-Tab-Änderungen korrigiert (Fixes #233, #244)
- Lua-Sandbox-Härtung, FTPS-Zertifikatsprüfung & Leistungsoptimierung: Lua-Skripting-Engine mit echtem Ausführungs-Timeout und Sandbox-Isolation ausgestattet (Fixes #207, #225); strikte FTPS-Zertifikatsprüfung und exakte Anmeldedaten-Zuordnung im VFS aktiviert (Fixes #229, #239); Bereinigung des Thumbnail-Festplattencaches, verzögerte SQLite-Zeilenzählung und Markdown-Vorschau-Größenlimit eingeführt (Fixes #204, #222) sowie Verbesserungen bei SMB-Unmount, CSV-Erkennung, JPEG-Qualität und `textutil`-Timeout umgesetzt (Fixes #234, #245)
- Tiefgreifendes Code-Audit, CI-Lint-Gate & Dokumentations-Synchronisierung: Tiefgehendes manuelles Audit der Kernmodule abgeschlossen (Fixes #208, #235) und Detailfehler behoben (Fixes #201, #203); `ruff`-Lint-Gate in die CI integriert und bestehende Lint-Altlasten bereinigt (Fixes #205, #223); `atbcmder.pot`-Übersetzungsvorlagen aktualisiert, deutsche Übersetzungen überprüft (Fixes #206, #224) sowie alle Benutzerhandbücher und Tastenkürzel für 2.5–2.7 synchronisiert

## 2.7.0 (2026-11-09)

- MacBook-Trackpad-Wischgesten für Verlaufsnavigation: Native Unterstützung horizontaler Zwei-Finger-Wischgesten auf MacBook-Trackpads für die Vor- und Zurück-Navigation im Verzeichnisverlauf mit intelligenter Entprellung und Schwellenwerterkennung für ein echtes macOS-Bediengefühl (Fixes #185, #195)
- Tab-Sperrung nach Total Commander-Vorbild & benachbarte Tab-Erstellung: Vollständige Implementierung von Tab-Sperrmodi („Diesen Tab sperren“ und „Gesperrt, aber Verzeichniswechsel erlaubt“), visualisiert durch ein Sternchen `*` im Tab-Titel (Fixes #180, #189); neue Tabs werden nun standardmäßig direkt neben dem aktiven Tab geöffnet, was den parallelen Arbeitsablauf deutlich optimiert (Fixes #177, #191)
- Erweiterte Pinyin-Grenzerkennung & Filtermodus „Nur passende Einträge anzeigen“: Großes Upgrade der Pinyin-Engine in der Schnellsuche zur Erkennung von Initialen und vollständigem Pinyin an beliebigen Zeichengrenzen (Fixes #182, #194); neue Option „Nur passende Dateien/Verzeichnisse anzeigen“ ermöglicht den nahtlosen Wechsel zwischen Live-Navigation und gefilterter Ansicht (Fixes #178, #192)
- Erweiterung des Ansichtsmenüs & ergonomisches Tastenkürzel für Platzbedarf: Neue Aktionen „Alle Dateien anzeigen“ (`Cmd+F10`) und „Benutzerdefinierte Dateien / Erweiterungen anzeigen“ (`Cmd+F11`) im Menü „Ansicht“ (Fixes #181, #193); Standard-Tastenkombination für „Platzbedarf anzeigen“ auf das ergonomische und konfliktfreie `Alt+Shift+Return` aktualisiert (Fixes #179, #196)
- App Store-Sandbox-Härtung für Cloud-Speicher und Terminalaufrufe: Verbesserte Erkennung und Security-Scoped-Bookmark-Berechtigungsabläufe für OneDrive und Cloud-Laufwerke in der macOS App Store-Sandbox (Fixes #187, #188); Shell-Befehle werden im Terminal von Sandbox-Builds zur Vermeidung unbeabsichtigter Ausführung nur noch vorab ausgefüllt (Fixes #183, #190); Beseitigung doppelter Terminalfenster und zsh-Sitzungsfehler sowie Wiederherstellung des korrekten Dock-Icons in `resource/AppIcon.icns` (Fixes #184, #186)

## 2.6.0 (2026-11-08)

- Semantische Lucide-Dateitypsymbole & geteilter Singleton-Cache: Einführung eines modernen Lucide-Symbolsatzes für Code, Dokumente, Medien, Konfigurations- und Archivdateien (Fixes #166, #176); ein hocheffizienter Singleton-Cache senkt Speicher- und CPU-Last beim schnellen Scrollen und in riesigen Verzeichnissen drastisch und sorgt für eine flüssige Darstellung
- Tiefgreifende Modularisierung der Kernarchitektur: Vollständige Entflechtung monolithischer Module: Aufteilung von `fs_model.py` in `fs_entry`, `fs_loaders` und `fs_icons`, Zerlegung von `file_panel.py` in Tabellenansicht, Tabs und Tableiste, Umstrukturierung von `main_window.py` in modulare Mixins sowie Entkopplung des Verzeichnissynchronisations-Dialogs (Refs #130, Fixes #165, #175); beseitigt zirkuläre Importe und verbessert die Testbarkeit nachhaltig
- Umfassender Schutz für Dateioperationen und Datenintegrität: Härtung von `CopyMoveWorker`, `StreamCopyWorker`, `ProcessIOEngine`, `NetworkTransferWorker` und `elevated_helper` durch atomares Überschreiben, Datenverlustschutz beim Verschieben von Symlinks, Pfadüberschneidungsprüfungen und Ordnerkonfliktschutz (Fixes #109-#112, #122, #157, #159-#161, #170, #171); sicheres Speichern im Texteditor über temporäre Dateien, Validierung von 7z/ZIP-Symlinks gegen Pfadüberläufe und Vermeidung von Abstürzen durch Überschreiben von Ordnern (Fixes #164, #174)
- Vollständig asynchrone UI-Reaktionsfähigkeit & Leistungsoptimierung: Deutlich reduzierter Startaufwand durch verzögertes Laden schwerer Abhängigkeiten (Fixes #107); Breadcrumbs, Verzeichnisbaum-Ladevorgänge, VFS-Mounts und Thumbnail-Generierung wurden vollständig aus dem GUI-Thread ausgelagert (Fixes #124, #126, #127, #150, #151); `DirSizeCalculator` unterstützt jetzt sauberen Abbruch (Fixes #158, #168), und Übertragungswarteschlangen können per Esc sofort abgebrochen werden (Fixes #163, #173)
- Modellkonsistenz, Beibehaltung der Auswahl & Sicherheitsmaßnahmen: Zuverlässige Erhaltung von Cursorposition und Mehrfachauswahl über Sortierung, Schnellfilter und Flachansicht hinweg anhand fester Objektidentitäten (Fixes #113, #114, #128, #162, #172); Härtung des Anmeldeinformationsspeichers, Schutz vor PBKDF2-DoS und OAuth-Callback-XSS (Fixes #119-#121, #148), strikte Prüfung von `known_hosts` bei SFTP-Verbindungen (Fixes #117, #138) sowie sicheres Shell-Escaping für Dateiverknüpfungen (Fixes #115, #136)

## 2.5.0 (2026-11-05)

- Modernisierung der Texteditor-Symbolleiste mit Icons und Tooltips: Vollständige Überarbeitung der Editor-Symbolleiste (F4), bei der reine Textschaltflächen durch elegante Vektorsymbole mit aussagekräftigen Tooltips ersetzt wurden (Fixes #105, #106); Tooltips zeigen Befehlsnamen und Tastenkombinationen (Speichern, Rückgängig, Wiederholen, Suchen, Ersetzen, Kodierung) für ein aufgeräumtes Erscheinungsbild und effizientes Arbeiten
- Anzeige von Tastenkombinationen für Verlaufsnavigation und Tab-Kontextmenü: Explizite Anzeige der Shortcuts `Alt+Left` und `Alt+Right` in den Tooltips der Vor-/Zurück-Verlaufsschaltflächen in allen 31 Sprachen; entsprechende Tastenkürzel werden nun direkt neben den Aktionen im Tab-Kontextmenü aufgeführt (Neuer Tab, Tab schließen, Andere Tabs schließen, Tab duplizieren) zur Förderung der Tastaturbedienung
- Schutz bei der Interpreter-Beendigung & Beseitigung von Abstürzen beim Beenden: Neue Sicherheitsprüfungen während des Python-Interpreter-Shutdowns (`sys.is_finalizing()`) verhindern das Ausführen von QThread-Aufräumarbeiten und Event-Filter-Entfernungen während der Freigabephase; verhindert sporadische `SIGABRT`-Abstürze beim Beenden der Anwendung
- Robuste Prozesserfassung bei der privilegierten Systembereinigung: Verbesserte Erkennung von App-Prozessen und Paketmetadaten verhindert, dass einzelne unlesbare Bundles die Gesamterkennung stören oder inaktive Apps fälschlicherweise als unbekannt einstufen; Timeouts für Prozesserfassung und Plist-Parsing erhöht, um zuverlässige Bereinigungen auch bei hoher Systemlast zu gewährleisten

## 2.4.6 (2026-11-03)

- App Store-Sandbox-Anpassung für Systemstatus & Bereinigungswerkzeuge: In restriktiven Sandbox-Umgebungen wechselt das Systemstatus-Panel automatisch in einen Dual-Modus, um laufende GUI-Apps über NSWorkspace mit Original-Icons und Vordergrundstatus anzuzeigen (Fixes #102, #104); Bereinigungsprobleme bei tief verschachtelten Browser-Caches und unbekannten Größen in der Sandbox behoben, mit präziser Größenakkumulation und verlässlicher Statusanzeige (Fixes #101, #103)
- Kanonisierung der Finder-Farbetiketten & vollständige Lokalisierung in 31 Sprachen: Neue Hilfsfunktionen (`get_canonical_tag_name` und `localize_tag_name`) zur Bereinigung interner Index-Suffixe (`\n<id>`); standardisierte Übersetzungen für alle 7 macOS-Farbetiketten (Rot, Orange, Gelb, Grün, Blau, Violett, Grau) in allen 31 Sprachen kompiliert, mit automatischer Anzeige des lokalisierten Namens im Spalten-Tooltip
- Shift+Klick-Auswahlaufhebung im Dateipanel & verfeinerte Suchinteraktion: Unterstützung für Shift+Klick zum stapelweisen Aufheben von Dateiauswahlen hinzugefügt (Fixes #96, #99); der Suchdialog fokussiert beim Öffnen nun standardmäßig direkt das Dateimuster-Eingabefeld (Fixes #94, #98); unbeabsichtigter Suchabbruch durch doppeltes Auslösen der Eingabetaste behoben (Fixes #95, #97); Abstände zwischen Laufwerksauswahl und Tabs optimiert
- Modernisierung der CI/CD-Test- und Release-Workflows: Migration der cloudbasierten macOS-Workflows auf GitHub Actions auf den aktuellen Standard `macos-latest`, zur Gewährleistung aktueller Toolchains bei vollständiger Beibehaltung der selbst gehosteten x86_64-Validierungsmatrix

## 2.4.5 (2026-10-31)

- Intelligente Passwort-Aufforderung bei Netzwerkverbindungen & Sitzungs-Zwischenspeicherung: Neuer Authentifizierungsdialog (`NetworkPasswordDialog`) mit Passwort-Einblendung und Keychain-Speicheroption; vorgeschaltete Überprüfung (`resolve_or_prompt_network_credentials`), die bei nicht gespeicherten Passwörtern für SFTP-, FTP-, SMB- und WebDAV-Verbindungen automatisch zur Passworteingabe auffordert und bei Abbruch sicher zurückkehrt; behebt den Verlust temporärer Passwörter beim Bearbeiten im Verbindungsmanager und behält Zugangsdaten im Sitzungsspeicher (`VFSSessionCache`) für die Dauer der aktuellen Anwendungssitzung bei
- Spaltensortierung per Klick im Netzwerk-VFS-Panel & bidirektionale Pfeilsynchronisierung: Vollständige Implementierung der `sort()`-Methode in `VfsTableModel` analog zu den lokalen Dateipanel-Spalten (Name, Erweiterung, Größe, Änderungsdatum, Attribute) mit Verzeichnissen stets an oberster Stelle; Klick-Sortierung in der Kopfzeile über `DividerHeaderView` (`sectionsClickable`) aktiviert und Sortierpfeile synchron mit Menü- und Hotkey-Sortierbefehlen gehalten
- Umfassendes Audit der Netzwerkarchitektur, Fehlerbehandlung & erweiterte Einstellungen: Beseitigung wechselseitiger Rekursionen zwischen `VFSSessionCache.disconnect` und `VFSManager.remove_from_cache` beim Trennen von Verbindungen; WebDAV-Streaming-Uploads mit expliziter `Content-Length`, sicherer Antwortbeendigung und Bereinigung unvollständiger Dateien bei Abbruch gehärtet; Prüfung von Statusrückgaben und Fehlerkontexten bei Download-, Upload-, Lösch- und Samba-Mount-Workern verstärkt; erweiterte Optionen (SSL/TLS-Prüfung, passiver Modus PASV) in allen 31 Sprachen standardisiert

## 2.4.4 (2026-10-31)

- Absicherung des QThread-Hintergrundthread-Lebenszyklus & Schutz vor GC-Abstürzen: Einführung eines universellen Schutzmechanismus für `QThread` basierend auf PEP 442-Wiederbelebung; verhindert tödliche `SIGABRT`-Abstürze („QThread: Destroyed while thread is still running“), wenn aktive Hintergrundthreads (Verzeichnis-Scan, Pfadprüfung, Dateitransfer) von der Garbage Collection vorzeitig freigegeben werden; Aufräumroutinen in `FileSystemModel` mit `safe_qthread_cleanup` nachhaltig gehärtet
- Rechtefreie globale Hotkeys über Carbon & Normalisierung der Option-Taste: Umstellung der globalen macOS-Tastenkombinationen auf die native Carbon-API `RegisterEventHotKey`; ermöglicht sofortige globale Hotkey-Nutzung ohne umständliche Vergabe von Bedienungshilfen-Rechten (Accessibility) in den Systemeinstellungen; beseitigt Konflikte der Option-Taste (⌥) mit Akzent- und Tottasten unter macOS mit Echtzeiterfassung und Konflikterkennung in den Einstellungen
- Gestochen scharfe Dock-Icons in macOS-Anwendungspaketen: Behebt unscharfe und herunterskalierte App-Icons im macOS-Dock; hochauflösende Icon-Ressourcen werden nun direkt über die native AppKit-Schnittstelle `NSApplication.setApplicationIconImage_` eingebunden und verhindern Qualitätsverluste durch Qt-Downsampling
- Wiederherstellung der Kompatibilität mit macOS 12 (Monterey) & Abhängigkeitsoptimierung: Verfeinerung der PySide6-Versionsgrenzen zur vollständigen Wiederherstellung der Abwärtskompatibilität mit macOS 12 (Monterey), für zuverlässigen Betrieb auf modernen wie älteren Systemen

## 2.4.3 (2026-10-30)

- Erweitertes Suchwerkzeug für kürzlich geänderte Dateien & Ordner: Neues integriertes Systemwerkzeug „Kürzliche Änderungen“ mit nativer Bridge-Unterstützung; bietet flexible Zeitfilter (1 Stunde, 24 Stunden, 7 Tage, 30 Tage) und Mindestgrößenfilter (>1MB, >10MB, >100MB, >1GB); nutzt macOS Spotlight-Metadaten für blitzschnelle Tiefenscans; Suchergebnisse bieten Sofortfilter, Doppelklick-Navigation in Finder oder Panel und direktes Verschieben in den Papierkorb
- Sichere automatische Umbenennung bei Einfügekonflikten & stabile Cloud-Dateisysteme: Beim Einfügen kollidierender Dateien oder Ordner wird automatisch ein nummerierter Suffix (z. B. `name (1).ext`) angehängt, um versehentliches Überschreiben auszuschließen (Fixes #92); Erkennungsfehler bei Google Drive-Dateisystemen behoben (Fixes #87, #91); Dropbox-Abhängigkeiten fest in die macOS-Paketierung integriert (Fixes #90)
- Umfassendes Audit aller 31 Sprachen & Standardisierung von Fachbegriffen: Gründliche Überprüfung und Verfeinerung sämtlicher 31 PO-Sprachdateien, Beseitigung von Zeilenumbruch-Escape-Fehlern und holprigen Maschinenübersetzungen (Fixes #88, #93); Vereinheitlichung von Dateimanager-Fachbegriffen und Neukompilierung aller binären `.mo`-Kataloge
- Verfeinerte native macOS-Benutzerführung & visuelle Details: Schaltflächen in Bestätigungsdialogen folgen nun einheitlich den macOS-Konventionen („Ja/Bestätigen“ vor „Nein/Abbrechen“); überflüssige Haarlinien an den Pfad-Tabs entfernt für ein aufgeräumtes Kapsel-Design; Unschärfe des macOS-Dock-Icons durch Qt-Downsampling behoben und Kontrast der Spaltentrenner verbessert

## 2.4.2 (2026-10-26)

- Überarbeitung des Systembereinigers & anwendungsbezogene Bereinigung: Neue zweistufige Gruppierung (nach Anwendung oder nach Kategorie) zur gezielten Überprüfung und Bereinigung von Caches und Protokollen pro App (Fixes #85); exakte Größenberechnung ohne unbekannte Einträge, Vorabprüfung der Scan-Berechtigungen und visuelle Statusanzeigen (Bereinigt 0 B, Fehler-Tooltips); Schnellzugriffsschaltflächen „Im Finder anzeigen“ und „Im Panel öffnen“ mit Doppelklick-Unterstützung; einheitliche Fenstergeometrie mit dem Festplattenbelegungsanalysator
- atbsys-Privilegierungsbrücke & Dateisystemmessung abgesichert: Synchronisierung der Mole-Sicherheitsprüfungen für Bereinigungs- und Deinstallationspläne (Fixes #80); garantiert exakte Übereinstimmung mit bestätigten Plänen, schützt persönliche/geteilte Daten und speichert Plandateien in der App Store-Sandbox in beschreibbaren Verzeichnissen; korrigierte Erfassung von Hardlinks, APFS-Klonen, CPU-Messungen und Befehls-Timeouts
- macOS-Paketierungspipeline & Multi-Architektur-Härtung: Versions- und Buildnummern über alle Module vereinheitlicht; Go- und Qt-Toolchains auf macOS 12+ Kompatibilität festgelegt; Mach-O-Slice-Verifizierung auf x86_64-Hosts durch Übergabe von `-arch all` korrigiert; codesign-Plist-Parsing gegen Füllbytes geschützt und strikter Abbruch bei Kompilierungs- oder Signierungsfehlern
- Panel-Interaktion, Kontextmenü-Icons & Lokalisierungsfeinschliff: Behebt das unerwünschte Zurückspringen des Fokus und der Bildlaufleiste an den Listenanfang beim Löschen oder Aktualisieren von Dateien (Fixes #81, #82); sanfter Fokusübergang auf Nachbarzeilen bei Beibehaltung der Bildlaufposition; klare Vektorsymbole für alle Kontextmenü-Aktionen ergänzt (Fixes #83, #84); Statuszeile des CSV-Betrachters und Terminologie über alle 31 Sprachen hinweg verfeinert

## 2.4.1 (2026-10-24)

- Überarbeitung der Tabellenkopf-Interaktion & Spaltentrenner im Finder-Stil: Einführung einer dedizierten `DividerHeaderView` für Dateilistenköpfe mit dezenten, vertikal zentrierten Haarlinientrennern zwischen den Spalten für eine saubere visuelle Trennung ohne massive Rahmen; Neugestaltung des `HeaderResizeCursorController` mit einer fehlertoleranten 8px-Trefferzone und strikter Trennung von Spaltensortierung und Größenänderung, wodurch Cursorflackern und Ziehkonflikte beseitigt werden
- Stil-Entprellung und Performance-Optimierung beim Abbrechen im Einstellungsdialog: Verfeinerung des Abbruchverhaltens in den Einstellungen, sodass ein globales Zurücksetzen des Themes nur noch dann ausgeführt wird, wenn das Theme während der Vorschau tatsächlich geändert wurde; verhindert aufwendige Neukompilierungen von Stylesheets und unnötiges Polieren aller UI-Widgets beim Schließen der Einstellungen ohne Theme-Änderungen
- Aktualisierung hochauflösender App-Icons & Behebung der macOS-Packaging-Pipeline: Aktualisierung der offiziellen Logo-Grafiken auf hochauflösende Assets; Behebung eines Problems in macOS DMG-/PKG- und Nuitka-Build-Skripten, durch das `AppIcon.icns` bei Bereinigungsschritten versehentlich entfernt wurde; automatische Erkennung aus dem Standardpfad `.app/Contents/Resources/` gewährleistet gestochen scharfe Symbole im Dock und Finder

## 2.4.0 (2026-10-23)

- Neugestaltung der Dateipanel-Tabs im nativen macOS-Kapseldesign: Vollständige Überarbeitung der Pfadleisten als abgerundete Karten-Kapseln mit Hintergrundschlitz und Hairline-Trennlinie; beseitigt ungleichmäßige Ränder und Schnittfehler; klare visuelle Hierarchie zwischen aktivem Panel (blauer Akzent) und inaktivem Panel (neutralgrau); neue Vektorsymbole für gesperrte Tabs, Home, Root und Suchergebnisse; pixelgenaue Ausrichtung an den Laufwerkswählern bei einheitlicher 28px-Höhe (Fixes #78, #79)
- Intelligente automatische Zeichencodierungserkennung in Viewer und Editor: Neues Erkennungsmodul (`encoding_utils`) kombiniert BOM-Prüfung, chardet-Analyse und Zeichensatzstatistiken; verhindert Zeichensatzprobleme und unlesbaren Text beim Öffnen von GBK-, GB18030-, Big5-, Shift-JIS- und EUC-KR-Dateien im Universal Viewer (F3) und Editor (F4)
- Schlankere Architektur & deutliche Reduzierung der Paketgröße: Vollständige Entfernung der schweren Abhängigkeit `opencv-python-headless` (Einsparung von über 70 MB); Bildverarbeitung und Wasserzeichenentfernung auf Pillow und nativer Apple CoreImage umgestellt; Bereinigung überflüssiger Bibliotheken (libtesseract, libx265) verringert DMG-/PKG-Installationsgrößen und Speicherverbrauch spürbar
- Umfassendes Sicherheitsaudit & erhöhte Kernstabilität: Schutz vor Dateikürzungen beim Kopieren auf identische physische Zieldateien über Pfade oder VFS-Ebenen; Sicherung von Symlinks, Schreibschutzhinweisen und Emoji-/Mehrbyte-Ersetzungen im Texteditor; verfeinertes Pfad-Escaping für `cd`, robustes Multi-Rename, sofortiger Abbruch von Prüfsummenberechnungen, stabilere 7z-Extraktion und Behebung von Bildscanlinien-Abstürzen

## 2.3.9 (2026-10-22)

- Verfeinerung des Standardthemas & moderne UI-Architektur: Einführung semantischer Design-Tokens und Kontrastregeln mit automatischer Anpassung an Hell- und Dunkelmodi; Wiederherstellung farbenfroher Symbole, klassischer blauer Akzente und einheitlicher, kontrastreicher Zustände für Markierungen und Hover-Effekte; vollflächige Standardsymbolleiste mit nativem Menüüberlauf bei verlässlicher Erhaltung benutzerdefinierter Leistenkonfigurationen; optimierter Laufwerkswähler mit grünen Kapazitätsbalken; semantische Befehlszeile standardmäßig ausgeblendet, Lesezeichen-Popups auf Panelbreite begrenzt und Tastenkürzel-Badges vereinheitlicht
- Automatische Erkennung von Archivcodierungen & Kopieren aus ZIP-Panels: Beseitigung von Zeichensatzproblemen und fehlerhaften Dateinamen bei Nicht-UTF-8-Archiven (GBK, GB18030, CP936 usw.) beim Komprimieren und Entpacken (Fixes #74); intelligente Zeichensatzanalyse beim Durchsuchen und Extrahieren von ZIP-Dateien integriert; direktes Kopieren ausgewählter Einträge aus virtuellen ZIP-Panels wird nun vollständig unterstützt
- Maximale Breitenbegrenzung für Verzeichnissynchronisation & Stabilität: Sinnvolle Breitenbegrenzung für den Synchronisationsdialog eingeführt, um ein unbegrenztes horizontales Strecken der Tabellen bei großen Vergleichen zu verhindern (Fixes #76); verbesserte Zuverlässigkeit und Teststabilität auf ARM64- und x86_64-Plattformen
- Verbesserte Barrierefreiheit (a11y) & Terminal-Kontextaktion: Alle Symbolleistenaktionen mit barrierefreien Namen versehen und Tastatursteuerung ausgebaut; neuer Kontextmenüeintrag „Systemterminal öffnen“ im Dateipanel zum direkten Starten im aktuellen Verzeichnis; Aktualisierung aller 31 Sprachkataloge für neue Steuerelemente und Kapazitätsanzeigen

## 2.3.8 (2026-10-20)

- Überarbeitung der Dateipanel-Interaktion & visuelle Trennung: Vollständige Überarbeitung der Zeilen-Delegates mit dezenter, transluzenter Hervorhebung und abgerundeten Rändern, um Maus-Hover und tatsächliche Dateiauswahl klar voneinander abzugrenzen (Fixes #72); Beseitigung von Rechtsklick-Verzögerungen bei gleichzeitigem Erhalt bestehender Auswahlen (Fixes #60); neue Kontextmenüeinträge „Neue Datei“ (Shift+F4) und „Neuer Ordner“ (F7) mit vollständiger Übersetzung in 31 Sprachen (Fixes #61, #70); automatisches Zurücksetzen der Dateiauswahl beim Verzeichniswechsel zur Vermeidung von Fehlbedienungen (Fixes #67)
- Terminal-Ausführung aus der Befehlszeile & nahtlose Pfadnavigation: Das Drücken der Eingabetaste bei einem externen Befehl in der Befehlszeile startet automatisch das Systemterminal (Terminal.app / iTerm2) und führt den Befehl im aktuellen Verzeichnis aus (Fixes #63); direkte Verzeichniseingaben oder `cd`-Befehle navigieren zuverlässig mit sicherer Maskierung von Leerzeichen und Sonderzeichen
- Umfassendes Speicher-Lifecycle-Management & Ringpuffer für Systemstatistiken: Konsequente Durchsetzung von `WA_DeleteOnClose` und deterministischer Freigabe für Universal Viewer (F3), Editor (F4) und alle Modal-Dialoge verhindert Speicheranhäufung bei wiederholtem Öffnen; i18n-Benachrichtigungen nutzen nun `WeakMethod` zur Vermeidung zyklischer Referenzen, Beseitigung von Referenzzyklen in DiskTreeNode und Einführung eines QIcon-LRU-Caches; Systemstatus-Panel und AtbSysBridge nutzen 120-Elemente-Ringpuffer und Widget-Wiederverwendung für jitterfreie Telemetrieabfragen
- Symbolleisten-Konfigurationsfix & Sandbox-Hinweisabgleich: Behebung eines Fehlers, durch den neu hinzugefügte Tasten in der mittleren Symbolleiste beim Speichern überschrieben wurden (Fixes #62); Statusleisten-Hinweise für den vollständigen Festplattenzugriff (FDA) in der Sandbox mit dem Hauptmenü synchronisiert

## 2.3.7 (2026-10-16)

- macOS-Laufzeitintegrität & Absicherung des Anwendungsbeendens: Behebung fehlender `os`-, `sys`- und `traceback`-Importe in Plattform- und Protokollmodulen zur Beseitigung von `NameError`-Risiken bei eigenständiger Ausführung; Bereinigung redundanter Signaltrennungen in `MainWindow.closeEvent` verhindert zuverlässig sporadische `SIGSEGV`-Abstürze beim Beenden
- Optimierte FDA-Berechtigungsführung & defensive Ausweichlogik: Intelligentes Ausblenden der redundanten Systemeinstellungs-Schaltfläche bei nativer Drag-to-Grant-Unterstützung mit automatischer Statusaktualisierung auf „Vollständiger Festplattenzugriff erteilt ✓“; defensiver Fallback blendet die Schaltfläche wieder ein, falls das native Cocoa-Bedienfeld nicht angezeigt werden kann, und garantiert reibungslose Berechtigungserteilung

## 2.3.6 (2026-10-16)

- Nuitka-Compiler-Fixierung & Beseitigung von Apple Silicon (ARM64) Abstürzen: Verbindliche Festlegung auf die stabile Nuitka-Version 4.2.2 in allen CI-Workflows, wodurch eine schwere Speicherbeschädigung (`SIGSEGV / EXC_BAD_ACCESS`) durch Nuitka 4.3 unter PySide6/Shiboken behoben wurde; Ergänzung von Qt-Signal/Slot- und Compiler-Freelist-Integritätsprüfungen in `smoke_test.py`; Bereinigung aller Build-Skripte zur lückenlosen Übereinstimmung mit der CI-Umgebung
- Vertiefte Härtung des Fenster- und System-Tray-Lebenszyklus unter macOS 15 Sequoia: Überarbeitung der Fensterwiederherstellung, Aktivierung (`activate_app`) und Dock-Icon-Umschaltung zur Vermeidung fehlerhafter `FocusWindowEvent`-Weiterleitungen und Abstürze in Headless-/Testumgebungen; sichere Bereinigung der globalen pynput-Hotkeys zur Vermeidung von Thread-Leaks und verwaisten `CGEventTap`-Hooks; Bereinigung der Zwischenablage beim Beenden verhindert Abstürze im Destruktor von `QMimeData`
- Höhere Stabilität der Testsuite & optimierte CI-Pipelines: Beseitigung sporadischer Segmentation Faults beim Beenden von pytest-Tests für Tray und Hauptfenster; Beschleunigung der CI-Durchläufe durch automatisches Überspringen vollständiger Paketbuilds bei reinen Dokumentationsänderungen

## 2.3.5 (2026-10-15)

- Native Integration von Google Drive & Dropbox Cloud-VFS mit OAuth 2.0: Vollständige Unterstützung für Google Drive (`gdrive://`) und Dropbox (`dropbox://`) als native virtuelle Dateisysteme; neuer Konfigurationsbereich im Verbindungsmanager mit Unterstützung für benutzerdefinierte Client-ID / Client-Secret-Schlüssel und browserbasierte 1-Klick-OAuth-2.0-Autorisierung; optimierte Streaming-Uploads/-Downloads, Quota-Caching und verzögertes Laden von Verzeichnissen mit automatischer Profilspeicherung
- Zentrale Schlüsselbund-Sicherheitsverwaltung & verschlüsselter Import/Export von Anmeldedaten: Bereinigung der macOS-Schlüsselbund-Namespaces zur Beseitigung störender Startabfragen und Absicherung von Anmeldedaten und Lizenzen; neue kennwortgeschützte Export- und Importfunktion für gespeicherte Zugangsdaten zur sicheren geräteübergreifenden Migration inklusive Lokalisierung in allen 31 Sprachen
- Nuitka-Laufzeitstabilität & Verbesserungen bei Zip-Streaming-Kompression: Behebung sporadischer Abstürze in Nuitka-Standalone-Builds und Ausbau automatisierter Smoke-Tests in CI-Pipelines; Verfeinerung der Zip-Streaming-Verarbeitung im Archivsystem und Behebung unerwünschter Listenleerungen bei Cloud-Cache-Aktualisierungen
- Behebung von Sortier-Race-Conditions & umfassende Cloud-Anleitungen: Beseitigung von Timing-Problemen bei Verzeichnis- und natürlicher Sortierung (Fixes #58); Erweiterung von Kapitel 6 des Benutzerhandbuchs um detaillierte Schritt-für-Schritt-Anleitungen für die API-Einrichtung von Google Drive und Dropbox sowie Sicherheitshinweise

## 2.3.4 (2026-10-13)

- Überarbeitung der Sandbox-Berechtigungsführung & einheitlicher Autorisierungs-Workflow: Wiederherstellung und Zusammenführung der Autorisierung für das Benutzer-Homeverzeichnis (`~`) und externe Speicher (`/Volumes`) in einen intuitiven Ein-Klick-Workflow („Berechtigungen erteilen“); intelligenter Pfad-Erhöhungsmechanismus stuft Zugriffsanfragen für Unterordner automatisch auf das Stammverzeichnis hoch und speichert sicherheitsbezogene Bookmarks dauerhaft, wodurch wiederholte Berechtigungsabfragen in der macOS-Sandbox vollständig entfallen
- Lokalisierung von Qt-Standard-Schaltflächen & Ausbau des Katalogs für 31 Sprachen: Implementierung von `_GettextQtTranslator`, um Qt-Standardschaltflächen (Ja, Nein, OK, Abbrechen, Speichern, Verwerfen, Anwenden, Schließen, Öffnen, Zurücksetzen) dynamisch über gettext zu übersetzen und Tastenkürzel-Präfixe (`&`) automatisch zu bereinigen; Erweiterung aller Einstellungsseiten (Symbolleiste, Tastenkürzel, Favoriten-Tabs, Automatische Aktualisierung) sowie des Verbindungsmanagers und der Warteschlangenanzeige um dynamische Sprachumschaltung (`retranslate_ui`); Aktualisierung und Neukompilierung der `.po`/`.mo`-Dateien für alle 31 Sprachen inklusive automatisierter Tests

## 2.3.3 (2026-10-10)

- Packer-Überarbeitung, separates Archivieren & Streaming-Fortschritt: Neue Option „Separates Archiv für jedes ausgewählte Element erstellen“ im Archivdialog für bequemes Stapelpacken; Streaming-Fortschrittsanzeige für große Dateien (≥1 MB) in Zip-, Tar- und 7z-Treibern; threadsichere Dateikonfliktbehandlung (Überschreiben, Überspringen, Automatisches Umbenennen, Abbrechen), Fehlertoleranz und sichere Symlink-Behandlung inklusive Synchronisierung aller 31 Sprachen
- System-Tray-Geometrie & native globale macOS-Tastenkürzel gehärtet: Zuverlässige Wiederherstellung von Fensterposition, Größe und Maximierungsstatus beim Reaktivieren aus dem Tray; Tray-Kontextmenü stört den Hauptfensterfokus nicht mehr; Optimierung des globalen Aufruf-Tastenkürzels unter macOS mit Normalisierung von Option-Tasten und Hauptthread-Caching zur Vermeidung von macOS Sequoia-Assertionen; dynamischer Tray-Schalter in den Einstellungen
- Laufwerksauswahl & Tooltips mit Speicherplatzanzeige aufgewertet: Anzeige nativer Volume-Bezeichnungen und System-Laufwerkssymbole direkt in der Laufwerksleiste; ausführliche Tooltip-Vorschau mit Mount-Pfad, Dateisystemtyp, freiem Speicherplatz und Gesamtkapazität
- Nuitka-Build-Integrität & automatisierte Smoke-Tests: Ergänzung von `--include-package=atbcmder` in allen Build-Skripten beseitigt `ModuleNotFoundError` bei verzögert geladenen Dialogen; neuer Headless-Modus `--smoke-test` testet DMG-, App Store- und CI-Build-Artefakte vollautomatisch auf fehlerfreie Ausführbarkeit
- Mehrsprachige offizielle Produkt-Landingpage veröffentlicht: Offizieller Webauftritt mit modernem Design und intelligentem Sprach-Router (Deutsch, Englisch, Chinesisch, Japanisch, Koreanisch) zur Präsentation der Zwei-Fenster-Produktivität und der nativen macOS-Ergonomie

## 2.3.2 (2026-10-07)

- PySide6-Laufzeitspeicheroptimierung & Darwin-Heap-Bereinigung: Einführung von Lazy-Proxying für umfangreiche Dialoge (`_make_lazy_dialog`) und PEP 562-Modulexporten zur deutlichen Reduzierung des Speicherbedarfs; Kapselung von Cocoa-Aufrufen in `objc.autorelease_pool()` zur Vermeidung schleichender Speicheranhäufung beim Finder-Tag-Polling; Integration der nativen Darwin-Speicherbereinigung (`malloc_zone_pressure_relief`) im Leerlauf und beim Schließen von Fenstern; Begrenzung des ThumbnailManagers auf 4 Threads sowie intelligentes Icon-Caching
- Wiederherstellung des blinkenden Cursors & automatischer Fokus in F3-Betrachter und F4-Editor: Behebung von Fokusproblemen beim Öffnen des Betrachters oder Editors durch sofortige Fokussierung des Textpuffers für direkte Tastaturbedienung; Wiederherstellung des 1px blinkenden Cursors, Entkopplung der Cursor-Konfigurationen zwischen Betrachter und Editor sowie Unterstützung der Tastenkombination F6 (`cm_ShowCaret`) zum Umschalten der Cursor-Sichtbarkeit
- Ressourcen-Lebenszyklus abgesichert & Dokumentation aktualisiert: Zuweisung von `WA_DeleteOnClose` für den Universal-Viewer zur vollständigen Freigabe von Grafikressourcen beim Schließen; Aktualisierung des Benutzerhandbuchs und der Dokumentationsgrafiken

## 2.3.1 (2026-10-06)

- Optimierte Sandbox-Berechtigungsführung & intelligente Fensterplatzierung: Beim Anfordern des Festplattenvollzugriffs (FDA) und Öffnen der Systemeinstellungen passt sich der Dialog automatisch an und positioniert sich am linken Bildschirmrand, sodass er nahtlos neben dem macOS-Einstellungsfenster liegt, ohne dieses zu überdecken
- Klare Schritt-für-Schritt-Anleitung & Neustart-Hinweis: Vollständig überarbeitete Hinweistexte mit einer einfachen 1-2-3-4-Anleitung (ATBCmder finden oder hinzufügen, Schalter aktivieren, App beenden und neu starten) sowie deutlichem Hinweis auf den erforderlichen Neustart zur Übernahme der Berechtigungen
- Vollständige Glossar-Aktualisierung & Übersetzungssynchronisierung für 31 Sprachen: Aktualisierung des Übersetzungsglossars und Neukompilierung aller 31 Sprachkataloge (`.po`/`.mo`), um weltweit eine präzise und benutzerfreundliche Berechtigungsführung zu gewährleisten

## 2.3.0 (2026-10-05)

- Native macOS Finder-Farbetiketten & Live-Synchronisierung: Tiefe Integration von macOS Foundation-APIs (`NSURLTagNamesKey`) und `NSWorkspace` zur Anzeige farbiger Finder-Markierungen in Dateilisten; unterstützt Sortierung nach nativer Finder-Farbreihenfolge, 2-Sekunden-Viewport-Polling für Echtzeit-Tag-Updates, konfigurierbare Spaltensichtbarkeit in den Einstellungen und vollständige Lokalisierung der Farbnamen
- Umfassende Überarbeitung des Verzeichnisabgleichs (`cm_SyncDirs`): Vollständige Neugestaltung des Abgleichs zur Beseitigung von UI-Deadlocks inklusive neuem Fehlerdialog (`SyncErrorsDialog`); bietet Verzeichnistausch, beidseitiges Löschen (`OP_DELETE_BOTH`), Pipe-Ausschluss-Syntax (`|`), Live-Auswahlstatistiken, CSV-Export, Auswahl-Untermenüs, „Im Finder anzeigen“ sowie automatische Geometrie- und Spaltenbreitenspeicherung
- Apple HIG Milchglas-Tooltips mit interaktiven Karten: Neues zentrales Tooltip-System mit eleganten, zu 80 % durchscheinenden Milchglaskarten für helle und dunkle macOS-Erscheinungsbilder; nahtlose Tooltip-Einbindung für Symbolleisten, Trennleisten, Breadcrumbs, Fx-Funktionstasten und Dialoge mit nativen macOS-Tastenkürzel-Badges unter Unterdrückung redundanter Qt-Tooltips
- Vollständige Anpassung an macOS-Tastenkürzel-Standards & Konfliktbereinigung: Tastenkombinationen und Symbole entsprechen nun vollständig den offiziellen macOS-Richtlinien; Menü- und Symbolleisten-Kürzel wurden synchronisiert und historische 1:1-Konflikte durch automatische Deduplizierung in Einstellungen, Registry und XML-Speicher restlos beseitigt
- 100 % Übersetzung in 31 Sprachen & Erweiterung der Demo-Präsentation: Volle 100 % Lokalisierungsabdeckung mit akkurater Pluralgrammatik in allen 31 Sprachen; universeller Dateibetrachter (F3) um „Im Textmodus öffnen“ ergänzt; gekürzte Dateinamen werden beim Daraufzeigen vollständig eingeblendet; Demofunktionen für Schnellfilter, Mehrfach-Umbenennung, transparentes Archiv-VFS, Verzeichnisabgleich und Baumansicht erweitert

## 2.2.0 (2026-10-03)

- Hauptsymbolleiste mit verbesserter Ergonomie & Apple HIG-Farbverläufen: Vergrößerung der Haupt-Icons auf 38px und der Leistenhöhe auf 42px für optimale Klickbarkeit auf hochauflösenden Retina-Displays; neue Icons mit dynamischen Apple HIG-Farbverläufen und erhöhtem Kontrast; optimierte Größenhierarchie zwischen Haupt- und Mittelleiste
- Vollständige Einstellungsverknüpfung & Code-Editor-Korrekturen: Bisher nicht angebundene Optionen (Schriftzoom, Packer-Standardwerte, automatische Einrückung, Textumbruchbreite im Viewer) vollständig implementiert; Tabulatorbreite (`tab_size`) und Einrückungsregeln im integrierten Code-Editor (`CodeEditorWidget`) dauerhaft korrigiert
- Speicheroptimierung & tiefgreifende Leistungssteigerung: Umstrukturierung des Icon- und Metadaten-Cachings mit Lazy-Loading für komplexe Widgets; saubere Freigabe von Ressourcen und schwache Referenzen beseitigen Speicherlecks für dauerhaft flüssige Dateinavigation
- Dialog-Stabilität ohne Hänger & stabiler Fokus in der Baumansicht: Mögliche Hänger beim Schließen von `ArchiveDialog` und `SplitLinkDialog` behoben; der Tastaturfokus auf dem aktiven Tab bleibt beim Wechseln der Baumansicht (Tree View) nahtlos erhalten
- Optimiertes Nuitka-Packaging & Crash-Prävention: Effizientere Build-Skripte für eigenständige App- und DMG-Pakete senken den Speicherbedarf und die Dateigröße; Beseitigung problematischer Compiler-Flags verhindert Abstürze beim Programmstart

## 2.1.0 (2026-10-02)

- Apple HIG Neugestaltung für Laufwerksleiste & Tabs: Laufwerksleiste und Navigationsschaltflächen wurden im randlosen Apple-Stil (Borderless Controls) komplett neu gestaltet; Breadcrumb-Pfadleiste und Datei-Tabs erstrahlen nun in dezenten Tonal Surfaces nach Apple HIG für ein makelloses macOS-Erscheinungsbild
- Moderne HIG-Schrittschalter, Kapsel-Tooltips & Paginierung: Numerische Eingabefelder (QSpinBox / QDoubleSpinBox) wurden mit integrierten macOS-HIG-Steppern modernisiert; neue transluzente Kapsel-Tooltips mit intelligenter Ausrichtung unter Icons eingeführt und Einstellungsansichten an HIG-Standards angepasst
- Symbolleisten-Erweiterungen & Optimierung der Miniaturansicht: Neues Icon für „Zielverzeichnis an Quelle angleichen (`cm_TargetEqualSource`)“ in der mittleren vertikalen Leiste; Anzeigereihenfolge von Auswahl-Häkchen auf Miniaturbildern korrigiert; Überlauf von Zoom-Schaltflächen im Bildeditor behoben
- Umfassende Überprüfung aller 31 Sprachen & Terminologie-Feinschliff: Alle Menüs, Beschriftungen und Dialoge in sämtlichen 31 unterstützten Sprachen wurden gründlich auditiert, vereinheitlicht und sprachlich optimiert für ein konsistentes weltweites Erlebnis
- Verbesserungen der Entwickler-Tools & CI/CD-Infrastruktur: Standardisierter Lokalisierungs-Workflow (`atb-python-i18n`) eingeführt, Token-Auflösung für Release-Helfer optimiert und Test-Isolation für maximale Pipeline-Zuverlässigkeit gestärkt

## 2.0.0 (2026-09-28)

- 🎉 ATBCmder 2.0 Großer Architektur-Meilenstein: Dieser Meilenstein markiert die vollständige Reife der modernen Dual-Panel-Dateimanager-Architektur, die bewährte Tastatur-Workflows mit nativer macOS-Leistung und modernem Design vereint
- Vollständige Lokalisierung in allen 31 Sprachen: Vollständige muttersprachliche Übersetzung der Berechtigungsführung und des nativen Drag-to-Grant-Panels für alle 31 unterstützten Sprachen abgeschlossen; alle .mo-Kataloge neu kompiliert und automatisierte Sprachtests integriert
- Revolutionärer Festplattenvollzugriff mit „Drag-to-Grant“: Das schwebende Cocoa-NonactivatingPanel ermöglicht das direkte Hineinziehen des App-Symbols in die Systemeinstellungen ohne Fokusverlust; der Anleitungsdialog dockt sauber an und bietet eine benutzerfreundliche „Beenden und neu öffnen“-Option ohne lästige Timer
- Perfektionierter Dual-Panel-Workflow & Benutzerführung: Doppelklick auf die mittlere Leiste oder den Trenner setzt die Panels blitzschnell auf ein perfektes 50:50-Verhältnis zurück; die Hauptsymbolleiste enthält standardmäßig die Systemstatus-Kapsel mit Schnelltaste zum Schließen und Rechtsklick-Kontextmenü
- Moderner Texteditor & leistungsstarke ATBSys-Systemwerkzeuge: Der integrierte Editor unterstützt die macOS-Tasten Pos1/Ende mit Smart-Home-Zeilennavigation; nahtlose Anbindung an den Go-nativen `atbsys`-Daemon für 64-Bit-Präzisionsbereinigung und gründliche Anwendungsdeinstallation

## 1.9.9 (2026-09-27)

- Festplattenvollzugriff mit „Drag-to-Grant“ & Neugestaltung der Berechtigungsführung: Innovatives schwebendes Cocoa-NonactivatingPanel ermöglicht das direkte Ziehen des App-Symbols in die Systemeinstellungen ohne Fokusverlust; der Anleitungsdialog platziert sich automatisch neben den Systemeinstellungen und bietet nach der Freigabe eine benutzergesteuerte Option zum Beenden und Neustarten anstelle von automatischen Neustart-Timern
- Schnelle 5:5-Gleichverteilung für Dual-Panels & Verfeinerung der mittleren Leiste: Ein Doppelklick auf die mittlere Symbolleiste oder den Trenner setzt die Panelbreiten (oder -höhen) sofort auf ein exaktes 50:50-Verhältnis mit lokalisiertem Tooltip zurück; Speicherlecks bei Sprachabonnements sowie Cursor-Überhänge behoben und Detailansichten optimiert
- Tastatur-Navigation im Editor (Home/End & Smart Home): Der integrierte Texteditor unterstützt nun vollständig die macOS-Standardtasten Pos1/Ende; Smart Home springt beim ersten Tastendruck zum ersten Zeichen ohne Leerzeichen und beim zweiten Druck an den absoluten Zeilenanfang
- Systemstatus-Kapsel in der Symbolleiste & Kontextmenü: Die Systemstatusanzeige auf der Hauptsymbolleiste ist nun standardmäßig aktiv und verfügt über eine Schnelltrennschaltfläche (×); neues Rechtsklick-Kontextmenü für die Symbolleiste zur einfachen Steuerung von Symbolen und Systemmonitoren hinzugefügt
- Parität bei gemischter Ordnersortierung & schnellere Schriftarten-Darstellung: Der gemischte Sortiermodus (`sort_folder_mode = mixed`) ordnet Dateien und Ordner über alle Spalten hinweg nahtlos verschachtelt an; Pseudofont-Deklarationen wurden entfernt, um CoreText-Alias-Overhead zu vermeiden, und Interaktionskonflikte im Menü behoben

## 1.9.8 (2026-09-24)

- 64-Bit-Präzision über 2 GB in Systemwerkzeugen & Deinstallationsprogramm-Verbesserungen: 32-Bit-Integer-Signalüberlauf und 64-Bit-Genauigkeitsverlust bei Bereinigungsgrößen über 2 GB behoben; Anzeige und Sortierung nach Installationsdatum im Anwendungs-Deinstallationsprogramm hinzugefügt
- Mac App Store Sandbox-Konformität & Weitergabe des echten Benutzerordners: Übergabe des echten Benutzerverzeichnisses (`real_home`) an die `atbsys`-Brücke für präzise Bereinigung und Restdateierkennung in der App Sandbox; Berechtigungserhöhung, Terminal-Start und Scripting-APIs für App Store-Richtlinien gehärtet
- Layout-Steuerung in den Einstellungen & Korrekturen für die Verzeichnis-Favoritenliste: Neue Layout-Umschaltoptionen in den allgemeinen Einstellungen mit Live-Synchronisierung hinzugefügt und die Systemstatus-Kapsel in der Hauptsymbolleiste standardmäßig ausgeblendet; leere Dropdown-Menüs und dynamische Sprachübersetzung auf der Einstellungsseite der Favoritenliste (Directory Hotlist) behoben
- Vereinheitlichte Lokalisierung & optimierte Sprachauswahl: Chinesische Übersetzung für „Directory Hotlist“ auf „路径收藏夹“ vereinheitlicht und die Sprachauswahl in den Einstellungen um zweisprachige Anzeigenamen (Eigennamen + lokalisierte Bezeichnung) erweitert
- Beibehaltung der Schlüsselbund-ACL & Zuverlässigkeit beim Stream-Kopieren: Bestehende macOS-Schlüsselbund-Zugriffssteuerungslisten (ACLs) bleiben erhalten und redundante Schreibvorgänge beim Start werden vermieden, um wiederholte Passwortabfragen zu verhindern; deterministische `operation_completed`-Signalfolge im `StreamCopyWorker` sichergestellt

## 1.9.7 (2026-09-23)

- Sofortige Laufzeitübernahme der Einstellungen (Hot Reload): Alle Änderungen auf 7 zentralen Einstellungsseiten (Dateioperationen, Editor, Viewer, Schnellsuche & Filter, Tabs, Dateilisten-Icons und Sortierung) werden nun sofort ohne Neustart angewendet; konfigurierbarer Ordnersortiermodus hinzugefügt (Ordner zuerst, Dateien zuerst, Gemischt)
- Sicherheit und Parität bei der Verzeichnissynchronisierung: Umfassende Sicherheitsüberprüfung von Sync Dirs nach klassischen Dual-Panel-Standards; verbesserte bidirektionale Statusprüfungen verhindern versehentliche asymmetrische Synchronisationsrisiken
- Intelligente Tooltips für gekürzte Dateinamen mit CJK-Präzision: Tooltips erscheinen jetzt nur noch bei Dateinamen, die aufgrund der Spaltenbreite mit Auslassungspunkten gekürzt werden; hochpräzise Breitenberechnung für ostasiatische Schriftzeichen (CJK) verhindert Messfehler
- Verfeinerungen für den Dual-Panel-Workflow: Rechtsklick-Packen und -Entpacken verwendet automatisch das gegenüberliegende Panel als Zielverzeichnis mit Fokus auf der Start-Schaltfläche; Löschbestätigungsdialog für macOS optimiert; Zeigecursor auf der mittleren Symbolleiste wiederhergestellt
- Mac App Store Sandbox Real-Home & FDA-Härtung: Implementierung von `real_home` zur korrekten Auflösung des echten Benutzerverzeichnisses und der Favoritenliste unter App Sandbox; Festplattendirektzugriff-Erkennung (FDA) korrigiert mit automatischer Dialogschließung; CPU-Statistiken auf Mach host statistics umgestellt

## 1.9.6 (2026-09-21)

- Bildeditor mit benutzerdefinierter Größenänderung: Der Dialog zur Bildskalierung wurde um den Modus „Benutzerdefinierte Größe (Custom Size)“ erweitert, der die direkte Eingabe von Zielbreite und -höhe in Pixeln mit optionaler Seitenverhältnissperre ermöglicht
- Härtung der Mac App Store Sandbox & Richtlinienkonformität: Strikte Einhaltung der Apple App Store Review Guidelines 2.4.5(v) und 2.5.2; Abfragen zur Autorisierung des Root-Verzeichnisses wurden in der Sandbox entfernt und das Beenden externer Prozesse (SIGKILL/SIGTERM) samt UI in der MAS-Sandbox deaktiviert
- Automatische Toolbar-Überlaufbehandlung & Diff-Viewer-Stabilität: Die Hauptsymbolleiste verstaut überzählige Aktionsschaltflächen auf kleineren Bildschirmen nun automatisch in einem Überlaufmenü; ein zeitweiser Hänger des Diff-Viewers unter macOS x86 wurde behoben
- Vervollständigung der Menülokalisierung in 30 Sprachen: Das Hauptmenü „Werkzeuge (Tools)“ und die zugehörigen Aktionen wurden in allen 30 unterstützten Sprachen vollständig übersetzt
- UI-Performance & CI/CD-Stabilität: Beseitigung verwaister Widget-Referenzen im Textpanel zur spürbaren Beschleunigung des Theme-Wechsels; parametrisierte ARM64-Runner-Auswahl und exponentielles Backoff mit Wiederholungsversuchen für Build-Artefakte in GitHub Actions hinzugefügt

## 1.9.5 (2026-09-19)

- Sandbox-Vererbung für Hilfsprogramme im Mac App Store: Dedizierte Helper-Entitlements (`com.apple.security.app-sandbox` und `com.apple.security.inherit`) für alle Hilfsausführungsdateien (wie das `atbsys`-Systemtool-Binary) in `Contents/MacOS/` hinzugefügt. Dadurch erben Kindprozesse die App-Sandbox-Sicherheitsrichtlinien der Hauptanwendung vollständig, um den Bestimmungen des Mac App Store lückenlos zu entsprechen
- Hardened Runtime-Codesignierung für DMG-Hilfsprogramme: Für alle zusätzlichen Mach-O-Binärdateien in DMG-Distributionspaketen wurde Hardened Runtime (`--options runtime`) mit entsprechenden Berechtigungen aktiviert, um die Anforderungen für Apple Developer ID-Signierung und Notarisierung (Notarization) strikt zu erfüllen
- Bereinigung der Bundle-Struktur & Packaging-Integrationstests: Automatische Bereinigung redundanter Ressourcen-Binärverzeichnisse (`Contents/Resources/bin`) zur Optimierung der Paketstruktur; zusätzliche automatisierte Integrationstests zur Überprüfung von Sandbox-Berechtigungen und Hardened Runtime für alle Build-Skripte hinzugefügt

## 1.9.4 (2026-09-19)

- ATBSys Systemwerkzeuge & Wartungssuite: Vollständige Integration nativer Systemwartungstools, einschließlich der Systemstatus-Kapsel in der Hauptsymbolleiste (Echtzeitüberwachung von CPU, RAM, Festplatte und Netzwerkübertragungsrate mit Kontextmenü für Pause/Aktualisierungsintervall/Ausblenden sowie Einstellungsumschaltung), Systemstatus-Panel (vollständige Hardwareressourcen-Metriken und Prozessverwaltung mit Beenden/Kill per Rechtsklick), Festplattenanalysator (Treemap-Hierarchievisualisierung, Spaltensortierung, Öffnen/Im Finder anzeigen/In den Papierkorb sowie CSV/TXT-Export), zweistufiger sicherer Systembereiniger (Bereinigung von Caches, Protokollen, Dateiresten sowie Homebrew-, CocoaPods- und Docker-Kategorien mit `~/.config/mole/whitelist`-Schutz) und Deinstallationsprogramm für Anwendungen mit Erkennung verbleibender Restdateien
- Nativer Hochleistungs-Go-Engine & Audit-Protokollierung: Angetrieben durch die schlanke, eigenständige Go-basierte `atbsys`-Bridge mit asynchroner, nicht-blockierender QProcess-Kommunikation und Universal-Binary-Unterstützung; vollständig in automatisierte Builds und CI/CD-Pipelines integriert; alle Bereinigungs- und Deinstallationsvorgänge werden zur maximalen Sicherheit und Nachvollziehbarkeit im ATBCmder-Logverzeichnis strukturiert protokolliert
- Interaktives Einführungstutorial auf 27 Schritte erweitert: Das Onboarding-Curriculum wurde um praktische Übungen zu Systemüberwachungs- und Wartungstools erweitert; die Menüleisten-Hervorhebung wurde für präzise, sprachunabhängige Ausrichtung auf der nativen macOS-Menüleiste überarbeitet
- Vollständige Lokalisierung in 30 Sprachen & Dokumentation: Alle Komponenten von ATBSys, Statuskapsel-Menüs, Einstellungen und Tutorials wurden für alle 30 unterstützten Sprachen vollständig übersetzt; das offizielle englische Benutzerhandbuch wurde um Kapitel 7 („Chapter 7 System Tools & Maintenance“) erweitert
- UI-Optimierungen & Build-Stabilität: Statuskapsel und Netzwerk-Labels verbreitert, um Textabschneidungen bei hohen Übertragungsraten zuverlässig zu verhindern; rechtsbündiges Kapsel-Layout und Tastenkürzel-Synchronisation verbessert; dylib- und Binär-Injektionsprüfungen für Einzelarchitektur- und Universal-Binaries unter macOS 12 x86_64 gehärtet

## 1.9.3 (2026-09-17)

- Vorschau von .ini-Dateien im Universal-Betrachter: Native Klartext-Vorschauunterstützung für `.ini`-Konfigurationsdateien im Universal-Viewer (F3) und in der Schnellansicht (`Ctrl+Q` / `⌘Q`) hinzugefügt, sodass Konfigurationen ohne externe Editoren sofort eingesehen werden können
- App Store-Paketierung & Signierung dynamischer Bibliotheken: Automatische Kompilierung und Einbindung von `libATBLicenseKit.dylib` in `Contents/Frameworks/` für Mac App Store- und DMG-Builds; separate Codesignierung und Beglaubigung für Dynamic Libraries hinzugefügt, Bundle-Pfade zur Laufzeit verbessert und Zusammenführung von Universal-Binaries abgesichert
- Stabilität des interaktiven Tutorials optimiert: Zeitüberschreitungen und Blockaden bei Schritten zur Hotlist-Navigation behoben, ausstehende Schrittübergänge sauber zurückgesetzt und verwaiste Signalverbindungen getrennt, um Signal-Leaks im Onboarding zu verhindern

## 1.9.2 (2026-09-17)

- StoreKit 2 Lizenzierungs- & Testversionssystem: Natives Swift StoreKit 2 Lizenzierungs- und Einmalkauf-System für den Mac App Store mit kalendertäglicher Testphasen-Zählung, Offline-Belegprüfung und Kaufwiederherstellung; Lizenz-Badge in der Symbolleiste, Paywall-Dialog und universelle Unterstützung ab macOS 12+ (Apple Silicon & Intel)
- Integrierte Shell-Befehlsausführung & Terminal-Anbindung: Die untere Befehlszeile führt Shell-Befehle direkt im Systemterminal (Terminal / iTerm2) aus; unterstützt Tab-Vervollständigung und direkte Verzeichnisnavigation bei `cd`-Befehlen
- Verzeichnissynchronisation & Inline-Wort-Diff: Synchronisation (`cm_SyncDirs`) auf ein klassisches 7-Spalten-Layout umgestellt mit Doppelklick-Diff-Verknüpfung und Vermeidung asymmetrischer Datenverluste; Diff-Viewer bietet zeichen-/wortgenaue Inline-Hervorhebung und Navigation zum ersten/letzten Unterschied
- macOS Speicherplatzabgleich & VFS-Härtung: Laufwerkskapazitäts- und Freispeicheranzeige an macOS "Speicher"-Spezifikationen angepasst; Netzwerk-VFS (SFTP/FTP/Samba/WebDAV) mit Verbindungsprüfungen, automatischer Wiederverbindung und FTPS gehärtet; minimalistisches monochromes Tray-Icon

## 1.9.1 (2026-09-14)

- Interaktives Tutorial um Schnellsuche erweitert: Das Tutorial umfasst nun 25 Schritte inklusive Schnellsuche und Filterung (`⌘S` / `Ctrl+S`); neuer Eintrag im Befehlsmenü und saubere Overlay-Bereinigung bei Schrittwechseln
- CI-Build-Pipeline & Abhängigkeiten gehärtet: `ebooklib` in den Release-Build-Abhängigkeiten wiederhergestellt für volle EPUB-Vorschauunterstützung; verbesserte automatische Workspace-Bereinigung zur Vermeidung von Rechtekonflikten

## 1.9.0 (2026-09-13)

- Interaktives Einführungstutorial: Neues 24-stufiges interaktives Tutorial mit Begrüßungsdialog beim ersten Start (jederzeit über "Hilfe → Interaktives Tutorial" aufrufbar); ausgestattet mit Spotlight-Ausschnittsmaske, dynamischer Infokarte und kombinierter Menü-/Tastenkürzel-Anzeige
- SFTP-Netzwerksicherheits-Upgrade: Unsichere Richtlinien durch strikte TOFU-Hostschlüssel-Verifizierung (Trust-On-First-Use) ersetzt; neue SFTP-Verbindungen fordern nun eine SHA-256-Fingerabdruck-Bestätigung an, um MITM-Angriffe abzuwehren und Schlüssel sicher in `known_hosts` zu speichern
- macOS Tastenkürzel- & Navigationsoptimierung: Behebung von Tastenkonflikten bei `Command+Up` (Übergeordneter Ordner) und `Command+Shift+F1` (Miniaturansicht) sowie Vereinheitlichung der macOS-Tastatursymbole (⌘, ⌥, ⌃, ⇧)
- Kernleistung & Build-Workflows: Optimierte semantische Vorlagenzuordnung und Autovervollständigung; Neugestaltung der GitHub Actions Release-Workflows mit AppKit-Sandbox-Absturzsicherung

## 1.8.0 (2026-09-11)

- Intelligente Dateizuordnungen & externe Apps: Neues Dateizuordnungssystem (`extassoc.xml`) zur Konfiguration benutzerdefinierter Aktionen, externer Editoren und Betrachter; intelligenter Fallback auf macOS LaunchServices und dedizierter "Öffnen mit"-Auswahldialog
- Übertragung großer Dateien & 64-Bit-Überlaufschutz: Behebung von 32-Bit-Integer-Überläufen in Fortschrittssignalen und Schiebereglern für reibungslose Übertragungen und präzise Fortschrittsanzeige bei Dateien über 2 GB
- Vereinheitlichtes ESC-Verhalten im Viewer: Standardisierte mehrstufige ESC-Tastensteuerung (Suchleiste → Filter → Vollbild → Fenster schließen) zur Vermeidung von Tastaturkonflikten und verbesserter Ressourcenbereinigung
- Sofortige dynamische Lokalisierung: Die untere Funktionstastenleiste (F3–F8) wird beim Sprachwechsel in den Einstellungen sofort ohne App-Neustart aktualisiert

## 1.7.0 (2026-09-06)

- Universeller Dateibetrachter & Office-Vorschau: Native Vorschau für Excel (virtuelles Laden), Word (Seitennavigation & Bildeinbettung) und PowerPoint (Folienkarten); Unterstützung für SQLite, Markdown (mit Inhaltsverzeichnis), Jupyter Notebooks, Schriftarten, Archive, Audio; Streaming-Endlos-Scrollen für große Textdateien
- Integrierter Zwei-Wege-Datei-Diff-Betrachter: Vimdiff-ähnliches Vergleichstool mit Hervorhebung auf Zeichenebene, Hunk-Kopieren, Direktbearbeitung und Kodierungsschutz
- Überarbeitetes Suchsubsystem: Standardmäßige Fuzzy-Teilstring- und Regex-Suche; neue Funktion "An Dateiliste übergeben (Feed to ListBox)"; optimierte Batch-Verarbeitung verhindert UI-Einfrieren bei vielen Treffern
- Dateioperationen & UI-Verbesserungen: Doppelte Überschreibabfragen beim geräteübergreifenden Verschieben sowie Übertragungswarteschlangen-Deadlocks behoben; Dateierstellungsdatum in Eigenschaftenanzeige; vertikale Symbolleiste standardmäßig aktiv

## 1.6.2 (2026-09-03)

- Rahmenauswahl & verbesserte Interaktion: Unterstützung für Bereichsauswahl per Maus-Drag (Rubberband Selection) in Tabellen- und Miniaturansichten sowie Aufhebung der Auswahl per Klick in freie Bereiche
- Globaler Fenster-Hotkey & Tastenaufnahme: Neuer konfigurierbarer globaler Hotkey zum Ein-/Ausblenden des Fensters; Erfassung von 4-Tasten-Kombinationen in den Einstellungen behoben
- macOS Dock- & Tray-Wiederherstellung: Problem behoben, bei dem das Klicken auf das Dock-Icon nach dem Minimieren in die Menüleiste das Fenster nicht zuverlässig wiederherstellte
- Stabilitätsverbesserungen & Kernoptimierung: Potenzielle Abstürze beim Thread-Beenden behoben, VFS-Dateisysteme gehärtet und Test-Stabilität gesteigert

## 1.6.1 (2026-08-27)

- Umfassende macOS UI/UX-Überarbeitung: Basiert auf Apple HIG mit optimierten Hell-/Dunkel-Farbpaletten, Finder-Fokus-Hervorhebungen, Karten-Tooltips und flüssigen Animationen
- Vektor-Icon-Engine & moderne Widgets: Neuer SF Symbols-Vektor-Icon-Generator integriert; Laufwerksleiste, Breadcrumbs und Dropdown-Menüs modernisiert
- Interaktion & Layout-Optimierung: Mehrfach-Umbenennung mit 2-Spalten-Layout und Echtzeit-Kollisionserkennung; Miniaturansicht unterstützt `Cmd + Mausrad`-Zoom; neue leere Statusansichten

## 1.6.0 (2026-08-27)

- Dual-Distributions-Pipeline: Automatisierte Build-Workflows für eigenständige DMG-Verteilung und den Mac App Store (MAS) implementiert
- App Store-Richtlinienkonformität: In MAS-Builds werden externe Update-Prüfungen automatisch ausgeblendet, um die Apple-Richtlinien einzuhalten, während sie in DMG-Builds erhalten bleiben
- `itms-services` Binär-Patcher: Automatisches Scan- und Patch-Tool hinzugefügt, um private Protokollzeichenfolgen in PySide6/Qt-Binärdateien sicher zu ersetzen und eine reibungslose App Store Connect-Validierung zu gewährleisten

## 1.5.6 (2026-08-22)

- Unabhängige Tab-Ansichten: Jeder Tab behält nun seine eigene Ansichtskonfiguration (Flat View / Baumansicht), synchronisiert Menüs beim Tab-Wechsel und wird bei Sitzungsneustart vollständig wiederhergestellt
- Intelligentes Öffnen von Dateien & System-Fallback: Mehrstufige Dateityperkennung (Magic Bytes / MIME / Erweiterung) integriert, um unterstützte Medien im internen Viewer zu öffnen und nicht unterstützte Dateien an Standard-Apps zu übergeben

## 1.5.5 (2026-08-21)

- Update-Prüfungsrichtlinie Optimiert: Automatische Update-Prüfung beim Programmstart standardmäßig deaktiviert; manuelle Prüfung jetzt über `Hilfe` -> `Nach Updates suchen...` verfügbar, was den Start beschleunigt

## 1.5.4 (2026-08-21)

- Fokus-Hervorhebung & Auswahl Optimiert: Verbleibende Fokusumrandungen auf inaktiven Bedienfeldern beim Wechseln behoben; Auswahl-Reset-Logik nach dem Verschieben von Dateien verbessert, um Fehlbedienungen zu vermeiden

## 1.5.3 (2026-08-19)

- Breadcrumb-Kaskadenmenü Optimiert: Vertikale Ausrichtung der Unterordner-Menüs an der hervorgehobenen Zeile präzisiert, wodurch Layout-Sprünge beim Navigieren durch tiefe Ordnerstrukturen behoben wurden

## 1.5.2 (2026-08-19)

- Start & Versionshinweise Behoben: Problem behoben, bei dem der Versionshinweise-Dialog bei jedem Programmstart angezeigt wurde; Standardwert-Verarbeitung in `Config.get` verbessert, sodass Hinweise nur bei Erstinstallation oder Versions-Upgrade erscheinen

## 1.5.1 (2026-08-19)

- Mehrsprachige Versionshinweise: 7 neue Hauptsprachen hinzugefügt (zh_TW, ja, ko, de, fr, ru, es) mit dynamischer Erkennung und 5-stufigem Fallback-Mechanismus
- macOS-Codesignierung & Build-Optimierung: Paketierungsskripte mit Mach-O-Fokussierung und Zeitstempel-Wiederholungslogik überarbeitet, um Signaturfehler zu beheben

## 1.5.0 (2026-08-17)

- Globaler Sitzungsmanager: Anwendungsweite Sitzungspersistenz implementiert, die beim Neustart alle Registerkarten der linken/rechten Leiste, Pfade, Ansichtsmodi (Flat/Tree), Panel-Verhältnisse und Fensterpositionen auf mehreren Monitoren nahtlos wiederherstellt
- Einstellungen Import/Export: 1-Klick-ZIP-Export und -Import für alle Anwendungskonfigurationen und -daten hinzugefügt, um die Migration zwischen Geräten zu vereinfachen
- Bildeditor-Erweiterungen: Benutzerdefinierte Bildskalierung mit Seitenverhältnissperre und vordefinierten Auflösungen hinzugefügt

## 1.4.9 (2026-08-17)

- Erweiterter Bildeditor: Bildzuschnitt, Feinrotation, Filteranpassungen sowie ein OpenCV-basiertes KI-Modul zur Wasserzeichenentfernung und Bildreparatur (Inpainting) hinzugefügt
- Verbesserter Bildbetrachter: Vollständige Unterstützung für animierte GIFs, Zoomen, Schwenken, Drehung, EXIF-Metadatenanzeige und Diashow-Modus
- Spotlight-Suchintegration: Tief integrierte native macOS-Spotlight-Suche für sofortige Dateisuche und optimierte Fokusnavigation in Suchergebnissen

## 1.4.8 (2026-08-16)

- Umfassende Lokalisierung (i18n): Vollständige Überprüfung und Übersetzung der Benutzeroberfläche, des F3-Betrachters und des F4-Editors abgeschlossen; Lokalisierung von Mediaplayern und Vorschau-Widgets deutlich verbessert
- F3-Betrachter-Optimierungen: Verbesserte Behandlung externer Links und zyklische Suchlogik im einfachen EPUB-Betrachter (SimpleEpubPanel); PDF-Viewer-Symbolleiste durch Entfernen redundanter Drehschaltflächen vereinfacht

## 1.4.7 (2026-08-16)

- Media Player-Verbesserungen: Benutzeroberfläche, Benutzererlebnis und Stabilität der integrierten Audio- und Videoplayer deutlich verbessert
- Build-System-Refactoring: Umgebungsvariable `BUILD_EPUB` in `BUILD_WEBENGINE` umbenannt, um das Paketierungsverhalten präzise widerzuspiegeln
- Paketierungsabhängigkeiten: Sichergestellt, dass `ebooklib` für den einfachen EPUB-Betrachter auch in schlanken DMG-Builds immer enthalten ist

## 1.4.6 (2026-08-16)

- Schlanker EPUB-Betrachter (SimpleEpubPanel): WebEngine-freier EPUB-Ersatzbetrachter mit Kapitelnavigation und Suche hinzugefügt; `--epub-reader` CLI-Parameter hinzugefügt, um die Standard-Engine zu überschreiben
- Kaskadierende Breadcrumb-Menüs: Breadcrumb-Dropdown-Menü in ein einspaltiges, scrollbares Layout mit unbegrenzten kaskadierenden Untermenüs umgestaltet, wodurch Menüüberschneidungen und Maus-Fokusprobleme behoben wurden

## 1.4.5 (2026-08-15)

- Moderner Code-Betrachter (F3): Syntax-Highlighting (Pygments), Live-Dateiverfolgung (Tail), Regex-Suche und Zeilennummernanzeige hinzugefügt
- Moderner Code-Editor (F4): Dynamische Konvertierung von Zeilenumbrüchen/Kodierungen, atomares sicheres Speichern, intelligente Einrückung und Suchen/Ersetzen hinzugefügt
- Globales externes Drag & Drop: Nahtloses Ziehen von Dateien, einschließlich tief verschachtelter Archivinhalte, direkt auf den macOS-Schreibtisch oder in Drittanbieter-Editoren (z. B. VSCode)

## 1.4.4 (2026-08-15)

- Verbesserte Lesbarkeit: Schriftgrößen in Menüs, Schaltflächen, Tooltips und im Einstellungsdialog für bessere Lesbarkeit vergrößert
- Größenänderungs-Mauszeiger korrigiert: Fehlende Mauszeiger an Fensterrändern, Teilern und Tabellenspaltenköpfen wiederhergestellt
- macOS UI-Korrekturen: Schwarze Auswahlhintergründe in Dropdown-Menüs und Titelüberläufe in Gruppenfeldern behoben

## 1.4.3 (2026-08-14)

- Neues natives macOS-Design (Aqua Blue): Als neues Standarddesign eingeführt, mit interaktiver Breadcrumb-Navigation, Speicherbalken im Mac-Stil (Überlaufanzeige behoben) und abgerundeter Kapsel-Auswahlhervorhebung
- Detaillierter UI-Feinschliff: Layout der Schaltfläche zum Schließen von Registerkarten optimiert, Überlappung der Befehlszeile behoben und Leistenhintergründe, Trennlinien und Panelränder vereinheitlicht
- i18n & App-Upgrade: Vollständige Überprüfung der Übersetzungsabdeckung abgeschlossen; AList/OpenList-Freigabeprotokolle im automatischen Update-Modul hinzugefügt

## 1.4.2 (2026-08-13)

- Verbesserter KI-Semantikfilter: Unterstützung gängiger Dateiendungen, Pluralformen und vollständige i18n-Integration
- Semantische Suche UX: Wartecursor durch QProgressBar ersetzt und Verhalten der Eingabetaste bei Vervollständigung/Ausführung optimiert
- Semantische Parser-Korrekturen: Zieltyperkennung und Schlüsselwortbereinigung für präzisere Suchergebnisse verbessert

## 1.4.1 (2026-08-13)

- Umfassendes Codebase-Review und Refactoring (Batches A-D)
- Sicherheitsverbesserungen: Mögliche Schwachstellen bei der Pfadüberquerung behoben
- Nebenläufigkeit & Leistung: Thread-Sicherheit und Ausführungseffizienz von Hintergrundaufgaben verbessert
- Architektur: Stabilität und Ressourcenverwaltung in Kernkomponenten optimiert

## 1.4.0 (2026-08-12)

- VFS-Netzwerküberarbeitung: Unterstützung mehrerer Kodierungen, Protokolltreiber-Fixes, Mounten verschachtelter Archive und Konfliktbehandlung
- Verbessertes App-Upgrade-Modul: SSL-Verifizierungs-Fixes, DMG-Download-Validierung und UI-Integration
- Versionshinweise-UI: Vollständiger Versionsverlauf bei automatischen Updates angezeigt

## 1.3.9 (2026-08-12)

- Integrierter EPUB-Betrachter hinzugefügt (F3 Schnellansicht)
- Erkennungsmechanismus für automatische Anwendungsaktualisierungen implementiert
- Einfrieren des VFS-Workers bei der Dateikonfliktlösung behoben

## 1.3.8 (2026-08-08)

- Verfeinerung der Baumansicht-Benutzeroberfläche
- fsspec-basierte Netzwerkintegration refaktoriert
- Behandlung ungültiger Dateizeichen verbessert

## 1.3.7 (2026-08-06)

- Netzwerk-VFS-Architektur: Überarbeitung der Netzwerkdateisysteme (FTP/WebDAV/SMB) mit `fsspec`, asynchrones `VfsTableModel`, Streaming über `StreamCopyWorker`, Remote-Dateioperationen und F3/F4 Remote-Anzeige/Bearbeitung
- System-Tray & Hotkeys: Minimieren in die Menüleiste/Tray, globaler Shortcut (`Option+Cmd+H`), Umschalten des macOS Dock-Symbols und native Symbolvorlagen
- LLM-Konfiguration: Konfigurations-Singleton `default_llm.xml` und Einstellungsdialog für KI-Semantikfilter eingeführt
- Navigationserweiterungen: PageUp / PageDown / Home / End / Fn Navigationstasten in Dateipanels und Hotlists unterstützt
- Internationalisierung: VFS-Fehlermeldungen, Schnellansicht-Panel und Tray-Menüs mit Übersetzungskatalogen lokalisiert

## 1.3.6 (2026-08-04)

- Netzwerk-VFS-Verbesserungen: Automatische FTP-Kodierungserkennung (UTF-8/GBK), Fallback-Behandlung und Socket-Reset hinzugefügt; Timeouts und Desynchronisation behoben
- WebDAV & SMB-Korrekturen: Pfadbereinigung, Fehlerweiterleitung, Verbindungszuverlässigkeit, VFS-Icons und Tab-Titelanzeige korrigiert
- Miniaturansicht-Navigation: Reibungslose 2D-Tastaturnavigation mit Pfeiltasten in der Miniaturansicht implementiert
- i18n & Codequalität: Übersetzungen für das Schließen von Registerkarten in zh_CN/zh_TW korrigiert und Optimierungsaudit abgeschlossen

## 1.3.5 (2026-08-03)

- Schnellansichts-Panel: Schnellansichtsfunktion (`cm_QuickView`, `Cmd+Q`/`Ctrl+Q`) mit Mehrformatvorschau, Dateieigenschaften-Fallback, symmetrischem Umschalten und voller i18n-Unterstützung implementiert
- Schnellansichts-Widgets: `QuickViewContainer` und `QuickViewPropertiesWidget` in das Dateipanel integriert
- UI-Korrekturen: Ausrichtung von Registerkarten und Layoutverschiebungen im Einstellungsdialog bei hellem Design behoben

## 1.3.4 (2026-08-02)

- Dateipanel-UI: Mehrfachauswahl mit Shift+PageUp / Shift+PageDown hinzugefügt
- Dateioperationen: Fehler beim Kopieren (F5) und Verschieben (F6) von Dateien/Verzeichnissen behoben
- Build-Skripte: Eindeutige Zertifikatsnamen gesetzt, Zeitstempel zur Codesignatur hinzugefügt und macOS-Notarisierungsstatus sauber verarbeitet

## 1.3.3 (2026-08-01)

- Übertragungs-Engine: Exakte Echtzeit-Übertragungsgeschwindigkeit und Restzeitschätzung (ETA) in ProcessTransferWorker implementiert
- Berechtigungen & Sandbox: macOS-Sandbox-Prüfungen vom Erkennungsfluss für den vollständigen Festplattenzugriff getrennt
- Build-Skripte: Build-Konfiguration für signierte 1.3.3 DMG-Builds aktualisiert

## 1.3.2 (2026-08-01)

- Subprozess-Übertragungsworker: Einfrieren/Startfehler des Übertragungs-Subprozesses im Nuitka-Standalone- und App Store-Modus behoben
- Agent Skills: Prüfung der i18n-Vollständigkeit zum Code-Review-Skill hinzugefügt

## 1.3.1 (2026-08-01)

- macOS-Sandbox: Falsche Erkennung von „Vollständiger Festplattenzugriff gewährt“ durch `os.access`-Prüfung korrigiert
- Parallele Aufgaben: Status-Interferenzen bei gleichzeitigen Hintergrundoperationen behoben
- i18n: Deutsche Übersetzung für Stapel-Checkbox im Dialog zum endgültigen Löschen ergänzt
- Agent Skills: Code-Review-Optimierungsaudit-Skill hinzugefügt und aktualisiert

## 1.3.0 (2026-08-01)

- Prozessisolierte Übertragungs-Engine: ProcessTransferWorker & ProcessIOEngine implementiert, um blockierende Datei-I/O vom UI-Thread zu isolieren
- Übertragungsleistung & Reaktionsfähigkeit: 10Hz IPC-Ratenbegrenzung, adaptive Pufferung und macOS `F_NOCACHE`-Optimierung zur Vermeidung von Rucklern
- Code-Audit & Härtung: 4-Phasen-Refactoring inklusive Mutex-Sperren, Sicherheitsverbesserungen und Bereinigung der Architektur
- UI-Korrekturen: Shiboken C++ Löschfehler, horizontales Panel-Layout und Signalunterbrechungen bei der Fortschrittsanzeige behoben

## 1.2.0 (2026-07-30)

- Globalen I/O-Prozesspool (IoWorkerPool) implementiert, um blockierende Dateisystem-I/O zu isolieren
- Konfigurationsversionierung: app_version im XML-Wurzelknoten lesen/schreiben und automatische Migrationen hinzugefügt
- Drag & Drop / Zwischenablage: Native macOS Finder-Brücke, aufspringende Ordner und Zustandsautomat für die Zwischenablage integriert
- Pfaderweiterung: Gemeinsames `expand_path`-Dienstprogramm mit Unterstützung für `~`, `$VAR`, `%VAR%` und `%COMMANDER_PATH%` hinzugefügt
- Favoritenliste: Eigenständiges HotlistConfig-Singleton und Standardkonfiguration implementiert

## 1.1.0 (2026-07-29)

- Reihenfolge der Versionshinweise korrigiert, um umgekehrt chronologische Sortierung sicherzustellen
- Versionsverwaltungsskript angepasst, um den Knoten System/LastVersion in default_config.xml zu aktualisieren
- Tastenkombinationen: Standard-Tastenkürzel Meta+Tab und Meta+Shift+Tab für die Tab-Navigation hinzugefügt
- Favoriten-Tabs: Automatische Migration und Bereinigung alter Favoriten-Tabs aus der Hauptkonfiguration hinzugefügt
- Dateibetrachter: Ladeleistung und Speichernutzung für große Dateien optimiert

## 1.0.1 (2026-07-22)

> Fehler bei der F3-Textdateivorschau in App Store-Sandbox-Umgebungen behoben

## 1.0.0 (2026-07-18)

> Erste Implementierung der Python-Portierung von TotalCommander.
