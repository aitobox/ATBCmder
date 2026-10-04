"""
Curated terminology and polished native translations for ATBCmder.
"""
from __future__ import annotations

CURATED_TRANSLATIONS: dict[str, dict[str, str]] = {'de': {'%d %s occurred.': '%d %s aufgetreten.',
        '&About Editor': '&Über den Editor',
        '&Deep Scan': '&Tiefenscan',
        '&Go to Line...': '&Gehe zu Zeile...',
        '&License & Registration...': '&Lizenz & Registrierung...',
        '&Line Numbers': '&Zeilennummern',
        '&Quick Search': '&Schnellsuche',
        '&Reload / Revert': '&Neu laden / Zurücksetzen',
        '&Reset Zoom': 'Zoom &zurücksetzen',
        '2x HD Upscale': '2x HD-Hochskalierung',
        '= Equal': '= Gleich',
        'Activity Monitor': 'Aktivitätsanzeige',
        'Actual Size': 'Tatsächliche Größe',
        'Add Watermark': 'Wasserzeichen hinzufügen',
        'Administrator Privileges Required': 'Administratorrechte erforderlich',
        'All %d comparison items copied to clipboard.': 'Alle %d Vergleichselemente wurden in die Zwischenablage '
                                                        'kopiert.',
        'Angle:': 'Winkel:',
        'Annotate': 'Anmerkung',
        'Annotations & Mosaic': 'Anmerkungen & Mosaik',
        'Annotations (%d)': 'Anmerkungen (%d)',
        'App Sandbox Notice: In the App Store edition, Full Disk Access is recommended to discover and clean application caches and remnants in Library.': 'App '
                                                                                                                                                           'Sandbox-Hinweis: '
                                                                                                                                                           'In '
                                                                                                                                                           'der '
                                                                                                                                                           'App '
                                                                                                                                                           'Store-Edition '
                                                                                                                                                           'wird '
                                                                                                                                                           'der '
                                                                                                                                                           'Festplattenvollzugriff '
                                                                                                                                                           'empfohlen, '
                                                                                                                                                           'um '
                                                                                                                                                           'App-Caches '
                                                                                                                                                           'und '
                                                                                                                                                           'Reste '
                                                                                                                                                           'in '
                                                                                                                                                           'der '
                                                                                                                                                           'Library '
                                                                                                                                                           'zu '
                                                                                                                                                           'bereinigen.',
        'App Sandbox Notice: In the App Store edition, Full Disk Access is required to discover and clean user caches, logs, and trash.': 'App '
                                                                                                                                          'Sandbox-Hinweis: '
                                                                                                                                          'In '
                                                                                                                                          'der '
                                                                                                                                          'App '
                                                                                                                                          'Store-Edition '
                                                                                                                                          'ist '
                                                                                                                                          'der '
                                                                                                                                          'Festplattenvollzugriff '
                                                                                                                                          'erforderlich, '
                                                                                                                                          'um '
                                                                                                                                          'Benutzercaches, '
                                                                                                                                          'Protokolle '
                                                                                                                                          'und '
                                                                                                                                          'den '
                                                                                                                                          'Papierkorb '
                                                                                                                                          'zu '
                                                                                                                                          'bereinigen.',
        'Apply Crop': 'Zuschnitt anwenden',
        'Apply Resize': 'Größe anwenden',
        'ApplyFileAttr': 'Dateiattribute anwenden',
        'Arrow': 'Pfeil',
        'Aspect Ratio:': 'Seitenverhältnis:',
        'Asymmetric (Left -> Right Mirror)': 'Asymmetrisch (Links -> Rechts spiegeln)',
        'Audit Banner': 'Prüfungsbanner',
        'B&W Document': 'S/W-Dokument',
        'Black & White Document': 'Schwarzweiß-Dokument',
        'Bottom Right': 'Unten rechts',
        'Brush:': 'Pinsel:',
        'CONFIDENTIAL / 机密文件': 'CONFIDENTIAL / Vertraulich',
        'CancelFileOperation': 'Dateivorgang abbrechen',
        'Center': 'Zentriert',
        'ChangeFileAttr': 'Dateiattribute ändern',
        'ChangePanelRoot': 'Stammverzeichnis des Bereichs wechseln',
        'Choose Color': 'Farbe wählen',
        'Choose Image...': 'Bild auswählen...',
        'Clear': 'Löschen',
        'Close Locked Tab': 'Gesperrten Tab schließen',
        'Close the directory synchronization dialog': 'Verzeichnissynchronisation-Fenster schließen',
        'CmdLineInPath': 'Befehlszeile im aktuellen Pfad',
        'Color:': 'Farbe:',
        'Coming soon': 'Demnächst verfügbar',
        'Compare by Content (Diff Viewer)': 'Nach Inhalt vergleichen (Diff-Viewer)',
        'Compare by content': 'Nach Dateiinhalt vergleichen',
        'Compare by file size only and ignore timestamps; ideal for FAT drives or files copied across timezones': 'Nur '
                                                                                                                  'Dateigröße '
                                                                                                                  'vergleichen '
                                                                                                                  'und '
                                                                                                                  'Datumsangaben '
                                                                                                                  'ignorieren; '
                                                                                                                  'ideal '
                                                                                                                  'für '
                                                                                                                  'FAT-Laufwerke '
                                                                                                                  'oder '
                                                                                                                  'Zeitzonenwechsel',
        'Compare subdirectories': 'Unterverzeichnisse einbeziehen',
        'Comparing: %s (%d items)': 'Vergleiche: %s (%d Elemente)',
        'Confidential Stamp': 'Vertraulich-Stempel',
        'Configure Toolbar...': 'Symbolleiste anpassen...',
        'Confirm overwrite of existing files': 'Überschreiben vorhandener Dateien bestätigen',
        'Confirm overwrite of existing files (%d will be overwritten)': 'Überschreiben vorhandener Dateien bestätigen '
                                                                        '(%d werden überschrieben)',
        'Conflict (same time, different content)': 'Konflikt (gleiches Datum, anderer Inhalt)',
        'Connect without saving.\n\nEnter host details directly to establish a temporary connection.': 'Ohne Speichern '
                                                                                                       'verbinden.\n'
                                                                                                       '\n'
                                                                                                       'Host-Details '
                                                                                                       'direkt '
                                                                                                       'eingeben, um '
                                                                                                       'temporäre '
                                                                                                       'Verbindung '
                                                                                                       'herzustellen.',
        'Connection Manager.\n\nAdd, edit, delete and connect to saved FTP/SFTP/Samba connections.': 'Verbindungsmanager.\n'
                                                                                                     '\n'
                                                                                                     'Gespeicherte '
                                                                                                     'FTP/SFTP/Samba-Verbindungen '
                                                                                                     'verwalten und '
                                                                                                     'verbinden.',
        'Contrast Enhance': 'Kontrast verstärken',
        'Copy All to Clipboard': 'Alles in die Zwischenablage kopieren',
        'Copy Left -> Right (%d %s)': 'Links -> Rechts kopieren (%d %s)',
        'Copy Left -> Right (->)': 'Von links nach rechts kopieren (->)',
        'Copy Right -> Left (%d %s)': 'Rechts -> Links kopieren (%d %s)',
        'Copy Right -> Left (<-)': 'Von rechts nach links kopieren (<-)',
        'Copy Selected to Clipboard': 'Auswahl in die Zwischenablage kopieren',
        'Crop': 'Zuschneiden',
        'Crop & Transform': 'Zuschneiden & Transformieren',
        'Current color': 'Aktuelle Farbe',
        'Custom Size': 'Benutzerdefinierte Größe',
        'Custom color': 'Benutzerdefinierte Farbe',
        'DO NOT COPY / 严禁复制': 'DO NOT COPY / Nicht kopieren',
        'Default Directions': 'Standardrichtungen wiederherstellen',
        'Delete Selected': 'Ausgewählte löschen',
        'Delete from Left (%d %s)': 'Von links löschen (%d %s)',
        'Delete from Right (%d %s)': 'Von rechts löschen (%d %s)',
        'Delete on Both': 'Auf beiden Seiten löschen',
        'Delete on Both (%d %s)': 'Auf beiden Seiten löschen (%d %s)',
        'Delete on Both (X-X)': 'Auf beiden Seiten löschen (X-X)',
        'Delete on Left (-X)': 'Nur links löschen (-X)',
        'Delete on Right (X-)': 'Nur rechts löschen (X-)',
        'Different (date ignored)': 'Ungleich (Datum ignoriert)',
        'Dir/File Conflict Warning': 'Verzeichnis-/Dateikonflikt-Warnung',
        'Direction': 'Richtung',
        'Directory History.\n\nShortcut: Alt+Down': 'Ordner-Historie.\n\nTastenkürzel: Alt+Ab',
        'Do you really want to close all tabs?': 'Möchten Sie wirklich alle Tabs schließen?',
        'Double-click to change sync action': 'Doppelklick zum Ändern der Synchronisierungsaktion',
        'Double-click to edit': 'Doppelklicken zum Bearbeiten',
        'Duplicates': 'Auf beiden Seiten',
        'Elevated Operation': 'Erweiterte Operation',
        'Enter text to filter the current panel.\n\nType letters to quickly jump to matching files.': 'Text zum '
                                                                                                      'Filtern des '
                                                                                                      'aktuellen '
                                                                                                      'Panels '
                                                                                                      'eingeben.\n'
                                                                                                      '\n'
                                                                                                      'Tippen Sie '
                                                                                                      'Buchstaben, um '
                                                                                                      'direkt zu '
                                                                                                      'passenden '
                                                                                                      'Dateien zu '
                                                                                                      'springen.',
        'Enter watermark text...': 'Wasserzeichentext eingeben...',
        'Equal': 'Identisch',
        'Equal to Opposite Panel Path.\n\nShortcut: Ctrl+=': 'Gleich wie Pfad des gegenüberliegenden Panels.\n'
                                                             '\n'
                                                             'Tastenkürzel: Strg+=',
        'Error loading image': 'Fehler beim Laden des Bildes',
        "Execute system commands directly.\n\nUse 'cd' to quickly change the panel's directory.\nUse UP/DOWN arrows for command history.": 'Systembefehle '
                                                                                                                                           'direkt '
                                                                                                                                           'ausführen.\n'
                                                                                                                                           '\n'
                                                                                                                                           'Mit '
                                                                                                                                           "'cd' "
                                                                                                                                           'schnell '
                                                                                                                                           'das '
                                                                                                                                           'Verzeichnis '
                                                                                                                                           'wechseln.\n'
                                                                                                                                           'Pfeiltasten '
                                                                                                                                           'Auf/Ab '
                                                                                                                                           'für '
                                                                                                                                           'Befehlshistorie '
                                                                                                                                           'nutzen.',
        'Existing:': 'Vorhanden:',
        'Export / Copy': 'Exportieren / Kopieren',
        'Export Comparison to CSV': 'Vergleichsergebnis nach CSV exportieren',
        'Export to CSV...': 'Nach CSV exportieren...',
        'Exported %d items successfully to:\n%s': '%d Elemente erfolgreich exportiert nach:\n%s',
        'FOR AUDIT ONLY / 仅供审核使用': 'FOR AUDIT ONLY / Nur zur Prüfung',
        'File Details': 'Dateidetails',
        'Files found: %d  (Equal: %d, → Right: %d, ← Left: %d, Delete Right: %d, Delete Left: %d, Delete Both: %d, Conflict/Skip: %d)': 'Dateien '
                                                                                                                                        'gefunden: '
                                                                                                                                        '%d  '
                                                                                                                                        '(Gleich: '
                                                                                                                                        '%d, '
                                                                                                                                        '→ '
                                                                                                                                        'Nach '
                                                                                                                                        'rechts: '
                                                                                                                                        '%d, '
                                                                                                                                        '← '
                                                                                                                                        'Nach '
                                                                                                                                        'links: '
                                                                                                                                        '%d, '
                                                                                                                                        'Rechts '
                                                                                                                                        'löschen: '
                                                                                                                                        '%d, '
                                                                                                                                        'Links '
                                                                                                                                        'löschen: '
                                                                                                                                        '%d, '
                                                                                                                                        'Beidseitig '
                                                                                                                                        'löschen: '
                                                                                                                                        '%d, '
                                                                                                                                        'Konflikt/Überspringen: '
                                                                                                                                        '%d)',
        'Filter': 'Filter',
        'Filter failed: %s': 'Filter fehlgeschlagen: %s',
        'Filter:': 'Filter:',
        'Fit to Window': 'An Fenster anpassen',
        'Flip H': 'Horizontal spiegeln',
        'Flip Horizontal': 'Horizontal spiegeln',
        'Flip V': 'Vertikal spiegeln',
        'Flip Vertical': 'Vertikal spiegeln',
        'Font:': 'Schriftart:',
        'Free Drag': 'Freies Ziehen',
        'Freeform': 'Freies Format',
        'Freehand': 'Freihand',
        'Full Disk Access Required': 'Festplattenvollzugriff erforderlich',
        'Full Disk Access is Required for System Cleaner': 'Festplattenvollzugriff ist für den System-Cleaner '
                                                           'erforderlich',
        'Go to Home Directory.': 'Zum Benutzerordner wechseln.',
        "Go to Parent Directory.\n\nShortcut: Backspace\nOr double-click '..' at the top of the file list.": 'Zum '
                                                                                                             'übergeordneten '
                                                                                                             'Ordner '
                                                                                                             'wechseln.\n'
                                                                                                             '\n'
                                                                                                             'Tastenkürzel: '
                                                                                                             'Rücktaste\n'
                                                                                                             'Oder '
                                                                                                             'Doppelklick '
                                                                                                             "auf '..' "
                                                                                                             'oben in '
                                                                                                             'der '
                                                                                                             'Dateiliste.',
        'Go to Root Directory.\n\nShortcut: Ctrl+\\': 'Zum Stammverzeichnis wechseln.\n\nTastenkürzel: Strg+\\',
        'Grant Access in Settings…': 'Zugriff in Systemeinstellungen gewähren…',
        'H:': 'H:',
        'Heal': 'Retuschieren',
        'Ignore date': 'Änderungsdatum ignorieren',
        "Image '%s' has unsaved changes.\nDo you want to save before closing?": "Bild '%s' enthält ungespeicherte "
                                                                                'Änderungen.\n'
                                                                                'Vor dem Schließen speichern?',
        'Image Editor': 'Bildeditor',
        'Image Watermark': 'Bild-Wasserzeichen',
        'Images (*.png *.jpg *.jpeg *.bmp *.svg)': 'Bilddateien (*.png *.jpg *.jpeg *.bmp *.svg)',
        'Immediately cancel the ongoing directory comparison or file synchronization': 'Laufenden Verzeichnisvergleich '
                                                                                       'oder Synchronisationsvorgang '
                                                                                       'sofort abbrechen',
        'In the Mac App Store edition, macOS App Sandbox prevents scanning user caches, logs, and trash without Full Disk Access.\n\nWould you like to open System Settings to grant access now?': 'In '
                                                                                                                                                                                                   'der '
                                                                                                                                                                                                   'Mac '
                                                                                                                                                                                                   'App '
                                                                                                                                                                                                   'Store-Edition '
                                                                                                                                                                                                   'verhindert '
                                                                                                                                                                                                   'die '
                                                                                                                                                                                                   'macOS '
                                                                                                                                                                                                   'App '
                                                                                                                                                                                                   'Sandbox '
                                                                                                                                                                                                   'das '
                                                                                                                                                                                                   'Scannen '
                                                                                                                                                                                                   'von '
                                                                                                                                                                                                   'Caches '
                                                                                                                                                                                                   'und '
                                                                                                                                                                                                   'Protokollen '
                                                                                                                                                                                                   'ohne '
                                                                                                                                                                                                   'Festplattenvollzugriff.\n'
                                                                                                                                                                                                   '\n'
                                                                                                                                                                                                   'Möchten '
                                                                                                                                                                                                   'Sie '
                                                                                                                                                                                                   'die '
                                                                                                                                                                                                   'Systemeinstellungen '
                                                                                                                                                                                                   'jetzt '
                                                                                                                                                                                                   'öffnen?',
        'Intensity:': 'Intensität:',
        'Invert Selection': 'Auswahl umkehren',
        'Left Date': 'Linkes Datum',
        'Left Size': 'Linke Größe',
        'Left directory does not exist:\n%s': 'Linkes Verzeichnis existiert nicht:\n%s',
        'Left is newer': 'Links ist neuer',
        'Left missing': 'Links fehlt (nur rechts)',
        'Left:': 'Links:',
        'Limit comparison only to the files and folders selected in the main panel': 'Vergleich auf die im '
                                                                                     'Hauptfenster ausgewählten '
                                                                                     'Dateien und Ordner beschränken',
        'Limit comparison only to the files and folders selected in the main panel (disabled because no files were selected in the panel)': 'Vergleich '
                                                                                                                                            'auf '
                                                                                                                                            'die '
                                                                                                                                            'im '
                                                                                                                                            'Hauptpanel '
                                                                                                                                            'ausgewählten '
                                                                                                                                            'Dateien '
                                                                                                                                            'und '
                                                                                                                                            'Ordner '
                                                                                                                                            'beschränken '
                                                                                                                                            '(deaktiviert, '
                                                                                                                                            'da '
                                                                                                                                            'keine '
                                                                                                                                            'Dateien '
                                                                                                                                            'ausgewählt '
                                                                                                                                            'wurden)',
        'Manual Brush': 'Manueller Pinsel',
        'More toolbar actions': 'Weitere Symbolleisten-Aktionen',
        'Mosaic': 'Mosaik',
        'New:': 'Neu:',
        'No operational directions were selected.': 'Es wurden keine Synchronisationsrichtungen ausgewählt.',
        'Nothing to Synchronize': 'Keine Unterschiede (keine Synchronisation nötig)',
        'One or more operations replace a directory with a file or a file with a directory.\nExisting target items will be replaced. Do you want to continue?': 'Eine '
                                                                                                                                                                'oder '
                                                                                                                                                                'mehrere '
                                                                                                                                                                'Operationen '
                                                                                                                                                                'ersetzen '
                                                                                                                                                                'ein '
                                                                                                                                                                'Verzeichnis '
                                                                                                                                                                'durch '
                                                                                                                                                                'eine '
                                                                                                                                                                'Datei '
                                                                                                                                                                'oder '
                                                                                                                                                                'eine '
                                                                                                                                                                'Datei '
                                                                                                                                                                'durch '
                                                                                                                                                                'ein '
                                                                                                                                                                'Verzeichnis.\n'
                                                                                                                                                                'Vorhandene '
                                                                                                                                                                'Zielelemente '
                                                                                                                                                                'werden '
                                                                                                                                                                'ersetzt. '
                                                                                                                                                                'Möchten '
                                                                                                                                                                'Sie '
                                                                                                                                                                'fortfahren?',
        'Only selected': 'Nur ausgewählte',
        'Only selected (%d)': 'Nur ausgewählte (%d)',
        'Opacity:': 'Deckkraft:',
        'Open System Settings': 'Systemeinstellungen öffnen',
        'Open macOS Activity Monitor for system process management': 'macOS Aktivitätsanzeige zur Prozessverwaltung '
                                                                     'öffnen',
        'Open pre-flight dialog to preview and execute the file copy and delete operations': 'Vorschau-Dialog öffnen, '
                                                                                             'um die Kopiervorgänge '
                                                                                             'und Löschungen zu '
                                                                                             'bestätigen und '
                                                                                             'auszuführen',
        'Operation stopped.': 'Vorgang angehalten.',
        'Overwrite': 'Überschreiben',
        'Paths': 'Pfade',
        'Perform byte-by-byte content comparison; slower, but catches differing files even if dates match': 'Byte-für-Byte-Inhaltsvergleich '
                                                                                                            'durchführen; '
                                                                                                            'langsamer, '
                                                                                                            'erkennt '
                                                                                                            'Unterschiede '
                                                                                                            'aber auch '
                                                                                                            'bei '
                                                                                                            'gleichem '
                                                                                                            'Datum',
        'Permission Denied': 'Zugriff verweigert',
        'Placement:': 'Platzierung:',
        'Portrait Beautify': 'Porträt verschönern',
        'Presets:': 'Vorlagen:',
        "Press '/' to activate command mode.": "'/' drücken, um den Befehlsmodus zu aktivieren.",
        'Proportional': 'Proportional',
        'Re-check': 'Erneut prüfen',
        "Ready. Click 'Compare' to inspect directories.": 'Bereit. Klicken Sie auf „Vergleichen“, um Verzeichnisse zu '
                                                          'analysieren.',
        'Rectangle': 'Rechteck',
        'Recursively dive into all subdirectories to compare files across every nested level': 'Alle '
                                                                                               'Unterverzeichnisse '
                                                                                               'rekursiv durchsuchen '
                                                                                               'und Dateien auf jeder '
                                                                                               'Ebene vergleichen',
        'Redo': 'Wiederholen',
        'Removal Tools:': 'Entfernungswerkzeuge:',
        'Remove Watermark': 'Wasserzeichen entfernen',
        'Reset': 'Zurücksetzen',
        'Resize Image': 'Größe ändern',
        'Reveal Left in Finder': 'Linke Datei im Finder anzeigen',
        'Reveal Right in Finder': 'Rechte Datei im Finder anzeigen',
        'Reverse Directions': 'Synchronisationsrichtung umkehren',
        'Right Date': 'Rechtes Datum',
        'Right Size': 'Rechte Größe',
        'Right directory does not exist:\n%s': 'Rechtes Verzeichnis existiert nicht:\n%s',
        'Right is newer': 'Rechts ist neuer',
        'Right is newer (skipped in asymmetric)': 'Rechts ist neuer (im asymmetrischen Modus übersprungen)',
        'Right missing': 'Rechts fehlt (nur links)',
        'Right:': 'Rechts:',
        'Rotate Left': 'Nach links drehen',
        'Rotate Right': 'Nach rechts drehen',
        'Run as Administrator': 'Als Administrator ausführen',
        'SAMPLE / 示例水印': 'SAMPLE / Muster',
        'Save As': 'Speichern unter',
        'Save Image As': 'Bild speichern unter...',
        'SaveFilePosition': 'Dateiposition speichern',
        'Scale:': 'Skalierung:',
        'Scan Anyway': 'Trotzdem scannen',
        'Scan both directories and list all differences between them': 'Beide Verzeichnisse scannen und alle '
                                                                       'Unterschiede auflisten',
        'Select Area': 'Bereich auswählen',
        'Select Left Directory': 'Linkes Verzeichnis auswählen',
        'Select Right Directory': 'Rechtes Verzeichnis auswählen',
        'Select the source directory on the left': 'Quellverzeichnis auf der linken Seite auswählen',
        'Select the target directory on the right': 'Zielverzeichnis auf der rechten Seite auswählen',
        'Selection': 'Auswahl',
        'SendByEmail': 'Per E-Mail senden',
        'SetLocale': 'Sprache/Region festlegen',
        'SetRelativePath': 'Relativen Pfad festlegen',
        'Show Left in File Manager': 'Linke Datei im Dateimanager anzeigen',
        'Show Right in File Manager': 'Rechte Datei im Dateimanager anzeigen',
        'Show files marked for deletion on either or both sides': 'Dateien anzeigen, die auf einer oder beiden Seiten '
                                                                  'gelöscht werden sollen',
        'Show files that are completely identical on both sides': 'Dateien anzeigen, die auf beiden Seiten völlig '
                                                                  'identisch sind',
        'Show files that exist on both sides, whether identical or different': 'Dateien anzeigen, die auf beiden '
                                                                               'Seiten vorhanden sind (egal ob gleich '
                                                                               'oder verschieden)',
        'Show files that need to be copied or updated from Left to Right': 'Dateien anzeigen, die von links nach '
                                                                           'rechts kopiert oder aktualisiert werden '
                                                                           'müssen',
        'Show files that need to be copied or updated from Right to Left': 'Dateien anzeigen, die von rechts nach '
                                                                           'links kopiert oder aktualisiert werden '
                                                                           'müssen',
        'Show items with conflicts (like file vs directory) or manually skipped entries': 'Dateien mit Konflikten (z. '
                                                                                          'B. Datei vs. Ordner) oder '
                                                                                          'manuell übersprungene '
                                                                                          'Einträge anzeigen',
        'Show orphan files that exist on one side only': 'Einzeldateien anzeigen, die nur auf einer Seite vorhanden '
                                                         'sind',
        'Show:': 'Anzeigen:',
        'ShowContextMenu': 'Kontextmenü anzeigen',
        'Single Mark': 'Einzelmarke',
        'Singles': 'Nur auf einer Seite',
        'Size:': 'Größe:',
        'Skip / Do Nothing (--)': 'Überspringen / Nichts tun (--)',
        'Skipped / Conflicts: %d items (will not be synchronized)': 'Übersprungen / Konflikte: %d Elemente (werden '
                                                                    'nicht synchronisiert)',
        'Smart Box': 'Intelligenter Rahmen',
        'Soft Enhance': 'Sanfte Optimierung',
        'Source:': 'Quelle:',
        'Start Synchronization': 'Synchronisation starten',
        'Straighten:': 'Begradigen:',
        'Strict mirror from Left to Right: right-only files will be deleted, and newer right files will not overwrite left': 'Exakte '
                                                                                                                             'Spiegelung '
                                                                                                                             'von '
                                                                                                                             'links '
                                                                                                                             'nach '
                                                                                                                             'rechts: '
                                                                                                                             'Rechts '
                                                                                                                             'überzählige '
                                                                                                                             'Dateien '
                                                                                                                             'werden '
                                                                                                                             'gelöscht, '
                                                                                                                             'neuere '
                                                                                                                             'rechte '
                                                                                                                             'Dateien '
                                                                                                                             'überschreiben '
                                                                                                                             'links '
                                                                                                                             'nicht',
        'Swap Left and Right directories and re-compare': 'Linkes und rechtes Verzeichnis tauschen und sofort neu '
                                                          'vergleichen',
        'Synchronize Directories': 'Verzeichnisse synchronisieren',
        'Synchronized %d %s successfully.': '%d %s erfolgreich synchronisiert.',
        'Synchronizing: %s': 'Synchronisiere: %s',
        'System status monitor hidden. Re-enable via View menu or toolbar right-click.': 'Systemstatusanzeige '
                                                                                         'ausgeblendet. Über '
                                                                                         'Ansichtsmenü oder '
                                                                                         'Rechtsklick auf Symbolleiste '
                                                                                         'reaktivieren.',
        "Tab '%s' is locked. Do you really want to close it?": "Tab '%s' ist gesperrt. Wirklich schließen?",
        'Target file already exists. Overwrite?': 'Zieldatei existiert bereits. Überschreiben?',
        'Target:': 'Ziel:',
        'Text': 'Text',
        'Text Watermark': 'Text-Wasserzeichen',
        'Tiled': 'Gekachelt',
        'Tiled Anti-Copy': 'Kopierschutz-Kachelung',
        'Top Left': 'Oben links',
        'Touch-up / Healing': 'Retusche & Reparatur',
        'Type:': 'Typ:',
        'Undo': 'Rückgängig',
        'View Left File': 'Linke Datei anzeigen',
        'View Right File': 'Rechte Datei anzeigen',
        'View in Activity Monitor…': 'In Aktivitätsanzeige anzeigen…',
        'W:': 'B:',
        'Watermark': 'Wasserzeichen',
        'Width:': 'Linienstärke:',
        'Wildcard filter, e.g. *.py;*.txt or *.txt | temp*;*.bak': 'Wildcard-Filter, z. B. *.py;*.txt oder *.txt | '
                                                                   'temp*;*.bak',
        'Wildcard filter, e.g. *.py;*.txt to include, or *.txt | temp*;*.bak to exclude patterns': 'Dateifilter mit '
                                                                                                   'Wildcards '
                                                                                                   '(*.py;*.txt); mit '
                                                                                                   "'|' können Muster "
                                                                                                   'ausgeschlossen '
                                                                                                   'werden (*.* | '
                                                                                                   '*.bak;*.tmp)',
        "Wildcard filter: patterns before '|' are included, and patterns after '|' are excluded from comparison. For example, '*.*|*.tmp;*.bak' compares all files while completely skipping any *.tmp and *.bak files.": 'Wildcard-Filter: '
                                                                                                                                                                                                                          'Muster '
                                                                                                                                                                                                                          'vor '
                                                                                                                                                                                                                          "'|' "
                                                                                                                                                                                                                          'werden '
                                                                                                                                                                                                                          'eingeschlossen, '
                                                                                                                                                                                                                          'Muster '
                                                                                                                                                                                                                          'nach '
                                                                                                                                                                                                                          "'|' "
                                                                                                                                                                                                                          'vom '
                                                                                                                                                                                                                          'Vergleich '
                                                                                                                                                                                                                          'ausgeschlossen. '
                                                                                                                                                                                                                          'Beispiel: '
                                                                                                                                                                                                                          "'*.*|*.tmp;*.bak' "
                                                                                                                                                                                                                          'vergleicht '
                                                                                                                                                                                                                          'alle '
                                                                                                                                                                                                                          'Dateien, '
                                                                                                                                                                                                                          'schließt '
                                                                                                                                                                                                                          'jedoch '
                                                                                                                                                                                                                          'alle '
                                                                                                                                                                                                                          '*.tmp- '
                                                                                                                                                                                                                          'und '
                                                                                                                                                                                                                          '*.bak-Dateien '
                                                                                                                                                                                                                          'vollständig '
                                                                                                                                                                                                                          'aus.',
        'Zoom In': 'Vergrößern',
        'Zoom Out': 'Verkleinern',
        '[Selected: %d / %d items, Left: %s, Right: %s]': '[Ausgewählt: %d / %d Elemente, Links: %s, Rechts: %s]',
        '[Warning: %d paths permission denied]': '[Warnung: Zugriff auf %d Pfade verweigert]',
        'file': 'Datei(en)',
        'item': 'Element(e)',
        'will be overwritten': 'wird überschrieben',
        '← Copy Left': '← Nach links kopieren',
        '→ Copy Right': '→ Nach rechts kopieren',
        '≠ Conflict / Skip': '≠ Konflikt/Überspringen',
        '⚠ Full Disk Access not granted. Some folders may be inaccessible. Go to Tools → Grant Filesystem Access… to fix this.': '⚠ '
                                                                                                                                 'Festplattenvollzugriff '
                                                                                                                                 'nicht '
                                                                                                                                 'gewährt. '
                                                                                                                                 'Einige '
                                                                                                                                 'Ordner '
                                                                                                                                 'sind '
                                                                                                                                 'möglicherweise '
                                                                                                                                 'nicht '
                                                                                                                                 'zugänglich. '
                                                                                                                                 'Gehen '
                                                                                                                                 'Sie '
                                                                                                                                 'zu '
                                                                                                                                 'Werkzeuge '
                                                                                                                                 '→ '
                                                                                                                                 'Dateisystemzugriff '
                                                                                                                                 'gewähren… '
                                                                                                                                 'um '
                                                                                                                                 'dies '
                                                                                                                                 'zu '
                                                                                                                                 'beheben.',
        '✕ Delete': '✕ Löschen'},
 'es': {'%d %s occurred.': 'Ocurrieron %d %s.',
        '&About Editor': '&Acerca del editor',
        '&Deep Scan': '&Escaneo profundo',
        '&Go to Line...': '&Ir a la línea...',
        '&License & Registration...': '&Licencia y registro...',
        '&Line Numbers': '&Números de línea',
        '&Quick Search': '&Búsqueda rápida',
        '&Reload / Revert': '&Recargar / Revertir',
        '&Reset Zoom': '&Restablecer zoom',
        '2x HD Upscale': 'Ampliación HD 2x',
        '= Equal': '= Idéntico',
        'Activity Monitor': 'Monitor de actividad',
        'Actual Size': 'Tamaño real',
        'Add Watermark': 'Añadir marca de agua',
        'Administrator Privileges Required': 'Se requieren privilegios de administrador',
        'All %d comparison items copied to clipboard.': 'Se copiaron los %d elementos de comparación al portapapeles.',
        'Angle:': 'Ángulo:',
        'Annotate': 'Anotar',
        'Annotations & Mosaic': 'Anotaciones y mosaico',
        'Annotations (%d)': 'Anotaciones (%d)',
        'Apply Crop': 'Aplicar recorte',
        'Apply Resize': 'Aplicar tamaño',
        'ApplyFileAttr': 'Aplicar atributos de archivo',
        'Arrow': 'Flecha',
        'Aspect Ratio:': 'Relación de aspecto:',
        'Asymmetric (Left -> Right Mirror)': 'Asimétrico (Espejo izquierda -> derecha)',
        'Audit Banner': 'Pancarta de auditoría',
        'B&W Document': 'Documento en B/N',
        'Black & White Document': 'Documento en blanco y negro',
        'Bottom Right': 'Inferior derecha',
        'Brush:': 'Pincel:',
        'CONFIDENTIAL / 机密文件': 'CONFIDENTIAL / Confidencial',
        'CancelFileOperation': 'Cancelar operación de archivo',
        'Center': 'Centro',
        'ChangeFileAttr': 'Cambiar atributos de archivo',
        'ChangePanelRoot': 'Cambiar la raíz del panel',
        'Choose Color': 'Elegir color',
        'Choose Image...': 'Elegir imagen...',
        'Clear': 'Borrar',
        'Close Locked Tab': 'Cerrar pestaña bloqueada',
        'Close the directory synchronization dialog': 'Cerrar la ventana de sincronización de directorios',
        'CmdLineInPath': 'Línea de comandos en la ruta actual',
        'Color:': 'Color:',
        'Coming soon': 'Próximamente',
        'Compare by Content (Diff Viewer)': 'Comparar por contenido (Visor de diferencias)',
        'Compare by content': 'Comparar por contenido',
        'Compare by file size only and ignore timestamps; ideal for FAT drives or files copied across timezones': 'Comparar '
                                                                                                                  'solo '
                                                                                                                  'por '
                                                                                                                  'tamaño '
                                                                                                                  'e '
                                                                                                                  'ignorar '
                                                                                                                  'marcas '
                                                                                                                  'de '
                                                                                                                  'tiempo; '
                                                                                                                  'ideal '
                                                                                                                  'para '
                                                                                                                  'unidades '
                                                                                                                  'FAT '
                                                                                                                  'o '
                                                                                                                  'copias '
                                                                                                                  'entre '
                                                                                                                  'zonas '
                                                                                                                  'horarias',
        'Compare subdirectories': 'Incluir subdirectorios',
        'Comparing: %s (%d items)': 'Comparando: %s (%d elementos)',
        'Confidential Stamp': 'Sello confidencial',
        'Confirm overwrite of existing files': 'Confirmar sobrescritura de archivos existentes',
        'Confirm overwrite of existing files (%d will be overwritten)': 'Confirmar sobrescritura de archivos '
                                                                        'existentes (%d serán sobrescritos)',
        'Conflict (same time, different content)': 'Conflicto (misma fecha, contenido diferente)',
        'Contrast Enhance': 'Mejorar contraste',
        'Copy All to Clipboard': 'Copiar todo al portapapeles',
        'Copy Left -> Right (->)': 'Copiar de izquierda a derecha (->)',
        'Copy Right -> Left (<-)': 'Copiar de derecha a izquierda (<-)',
        'Copy Selected to Clipboard': 'Copiar seleccionado al portapapeles',
        'Crop': 'Recortar',
        'Crop & Transform': 'Recortar y transformar',
        'Current color': 'Color actual',
        'Custom Size': 'Tamaño personalizado',
        'Custom color': 'Color personalizado',
        'DO NOT COPY / 严禁复制': 'DO NOT COPY / Prohibida la copia',
        'Default Directions': 'Restaurar direcciones predeterminadas',
        'Delete Selected': 'Eliminar selección',
        'Delete on Both': 'Eliminar en ambos lados',
        'Delete on Both (%d %s)': 'Eliminar en ambos lados (%d %s)',
        'Delete on Both (X-X)': 'Eliminar en ambos lados (X-X)',
        'Delete on Left (-X)': 'Eliminar solo a la izquierda (-X)',
        'Delete on Right (X-)': 'Eliminar solo a la derecha (X-)',
        'Different (date ignored)': 'Diferente (fecha ignorada)',
        'Dir/File Conflict Warning': 'Advertencia de conflicto de directorio/archivo',
        'Direction': 'Dirección',
        'Double-click to change sync action': 'Doble clic para cambiar la acción de sincronización',
        'Double-click to edit': 'Doble clic para editar',
        'Duplicates': 'En ambos lados',
        'Elevated Operation': 'Operación con privilegios elevados',
        'Enter watermark text...': 'Introducir texto de la marca...',
        'Equal': 'Idéntico',
        'Error loading image': 'Error al cargar la imagen',
        'Export / Copy': 'Exportar / Copiar',
        'Export Comparison to CSV': 'Exportar comparación a CSV',
        'Export to CSV...': 'Exportar a CSV...',
        'Exported %d items successfully to:\n%s': 'Se exportaron con éxito %d elementos a:\n%s',
        'FOR AUDIT ONLY / 仅供审核使用': 'FOR AUDIT ONLY / Solo para auditoría',
        'Files found: %d  (Equal: %d, → Right: %d, ← Left: %d, Delete Right: %d, Delete Left: %d, Delete Both: %d, Conflict/Skip: %d)': 'Archivos '
                                                                                                                                        'encontrados: '
                                                                                                                                        '%d  '
                                                                                                                                        '(Iguales: '
                                                                                                                                        '%d, '
                                                                                                                                        '→ '
                                                                                                                                        'Derecha: '
                                                                                                                                        '%d, '
                                                                                                                                        '← '
                                                                                                                                        'Izquierda: '
                                                                                                                                        '%d, '
                                                                                                                                        'Eliminar '
                                                                                                                                        'derecha: '
                                                                                                                                        '%d, '
                                                                                                                                        'Eliminar '
                                                                                                                                        'izquierda: '
                                                                                                                                        '%d, '
                                                                                                                                        'Eliminar '
                                                                                                                                        'ambos: '
                                                                                                                                        '%d, '
                                                                                                                                        'Conflicto/Omitir: '
                                                                                                                                        '%d)',
        'Filter': 'Filtrar',
        'Filter failed: %s': 'Fallo en el filtro: %s',
        'Filter:': 'Filtro:',
        'Fit to Window': 'Ajustar a la ventana',
        'Flip H': 'Voltear horizontalmente',
        'Flip Horizontal': 'Voltear horizontalmente',
        'Flip V': 'Voltear verticalmente',
        'Flip Vertical': 'Voltear verticalmente',
        'Font:': 'Fuente:',
        'Free Drag': 'Arrastre libre',
        'Freeform': 'Formato libre',
        'Freehand': 'Mano alzada',
        'H:': 'Al:',
        'Heal': 'Retocar',
        'Ignore date': 'Ignorar fecha de modificación',
        "Image '%s' has unsaved changes.\nDo you want to save before closing?": "La imagen '%s' tiene cambios sin "
                                                                                'guardar.\n'
                                                                                '¿Desea guardar antes de cerrar?',
        'Image Editor': 'Editor de imágenes',
        'Image Watermark': 'Marca de imagen',
        'Images (*.png *.jpg *.jpeg *.bmp *.svg)': 'Archivos de imagen (*.png *.jpg *.jpeg *.bmp *.svg)',
        'Immediately cancel the ongoing directory comparison or file synchronization': 'Cancelar de inmediato la '
                                                                                       'comparación o sincronización '
                                                                                       'en curso',
        'Intensity:': 'Intensidad:',
        'Invert Selection': 'Invertir selección',
        'Left Date': 'Fecha izquierda',
        'Left Size': 'Tamaño izquierdo',
        'Left directory does not exist:\n%s': 'El directorio izquierdo no existe:\n%s',
        'Left is newer': 'Izquierda más reciente',
        'Left missing': 'Falta a la izquierda (solo a la derecha)',
        'Left:': 'Izquierda:',
        'Limit comparison only to the files and folders selected in the main panel': 'Limitar la comparación solo a '
                                                                                     'los archivos y carpetas '
                                                                                     'seleccionados en el panel '
                                                                                     'principal',
        'Limit comparison only to the files and folders selected in the main panel (disabled because no files were selected in the panel)': 'Limitar '
                                                                                                                                            'la '
                                                                                                                                            'comparación '
                                                                                                                                            'solo '
                                                                                                                                            'a '
                                                                                                                                            'los '
                                                                                                                                            'archivos '
                                                                                                                                            'y '
                                                                                                                                            'carpetas '
                                                                                                                                            'seleccionados '
                                                                                                                                            'en '
                                                                                                                                            'el '
                                                                                                                                            'panel '
                                                                                                                                            'principal '
                                                                                                                                            '(desactivado '
                                                                                                                                            'porque '
                                                                                                                                            'no '
                                                                                                                                            'hay '
                                                                                                                                            'archivos '
                                                                                                                                            'seleccionados)',
        'Manual Brush': 'Pincel manual',
        'Mosaic': 'Mosaico',
        'Nothing to Synchronize': 'Sin diferencias (no se requiere sincronización)',
        'One or more operations replace a directory with a file or a file with a directory.\nExisting target items will be replaced. Do you want to continue?': 'Una '
                                                                                                                                                                'o '
                                                                                                                                                                'más '
                                                                                                                                                                'operaciones '
                                                                                                                                                                'reemplazan '
                                                                                                                                                                'un '
                                                                                                                                                                'directorio '
                                                                                                                                                                'por '
                                                                                                                                                                'un '
                                                                                                                                                                'archivo '
                                                                                                                                                                'o '
                                                                                                                                                                'un '
                                                                                                                                                                'archivo '
                                                                                                                                                                'por '
                                                                                                                                                                'un '
                                                                                                                                                                'directorio.\n'
                                                                                                                                                                'Los '
                                                                                                                                                                'elementos '
                                                                                                                                                                'de '
                                                                                                                                                                'destino '
                                                                                                                                                                'existentes '
                                                                                                                                                                'se '
                                                                                                                                                                'reemplazarán. '
                                                                                                                                                                '¿Desea '
                                                                                                                                                                'continuar?',
        'Only selected': 'Solo seleccionados',
        'Only selected (%d)': 'Solo seleccionados (%d)',
        'Opacity:': 'Opacidad:',
        'Open pre-flight dialog to preview and execute the file copy and delete operations': 'Abrir ventana de '
                                                                                             'confirmación para '
                                                                                             'previsualizar y ejecutar '
                                                                                             'las operaciones de copia '
                                                                                             'y borrado',
        'Operation stopped.': 'Operación detenida.',
        'Overwrite': 'Sobrescribir',
        'Perform byte-by-byte content comparison; slower, but catches differing files even if dates match': 'Comparar '
                                                                                                            'contenido '
                                                                                                            'byte a '
                                                                                                            'byte; más '
                                                                                                            'lento, '
                                                                                                            'pero '
                                                                                                            'detecta '
                                                                                                            'diferencias '
                                                                                                            'aunque '
                                                                                                            'las '
                                                                                                            'fechas '
                                                                                                            'coincidan',
        'Permission Denied': 'Permiso denegado',
        'Placement:': 'Ubicación:',
        'Portrait Beautify': 'Embellecimiento de retrato',
        'Presets:': 'Plantillas:',
        'Proportional': 'Proporcional',
        "Ready. Click 'Compare' to inspect directories.": "Listo. Haga clic en 'Comparar' para examinar los "
                                                          'directorios.',
        'Rectangle': 'Rectángulo',
        'Recursively dive into all subdirectories to compare files across every nested level': 'Examinar '
                                                                                               'recursivamente todos '
                                                                                               'los subdirectorios y '
                                                                                               'comparar archivos en '
                                                                                               'todos los niveles',
        'Redo': 'Rehacer',
        'Removal Tools:': 'Herramientas de eliminación:',
        'Remove Watermark': 'Quitar marca de agua',
        'Reset': 'Restablecer',
        'Resize Image': 'Cambiar tamaño de imagen',
        'Reveal Left in Finder': 'Mostrar izquierda en Finder',
        'Reveal Right in Finder': 'Mostrar derecha en Finder',
        'Reverse Directions': 'Invertir direcciones de sincronización',
        'Right Date': 'Fecha derecha',
        'Right Size': 'Tamaño derecho',
        'Right directory does not exist:\n%s': 'El directorio derecho no existe:\n%s',
        'Right is newer': 'Derecha más reciente',
        'Right is newer (skipped in asymmetric)': 'Derecha más reciente (omitido en modo asimétrico)',
        'Right missing': 'Falta a la derecha (solo a la izquierda)',
        'Right:': 'Derecha:',
        'Rotate Left': 'Girar a la izquierda',
        'Rotate Right': 'Girar a la derecha',
        'Run as Administrator': 'Ejecutar como administrador',
        'SAMPLE / 示例水印': 'SAMPLE / Muestra',
        'Save As': 'Guardar como',
        'Save Image As': 'Guardar imagen como...',
        'SaveFilePosition': 'Guardar posición del archivo',
        'Scale:': 'Escala:',
        'Scan both directories and list all differences between them': 'Escanear ambos directorios y listar todas las '
                                                                       'diferencias encontradas',
        'Select Area': 'Seleccionar área',
        'Select Left Directory': 'Seleccionar directorio izquierdo',
        'Select Right Directory': 'Seleccionar directorio derecho',
        'Select the source directory on the left': 'Seleccionar el directorio de origen a la izquierda',
        'Select the target directory on the right': 'Seleccionar el directorio de destino a la derecha',
        'Selection': 'Selección',
        'SendByEmail': 'Enviar por correo electrónico',
        'SetLocale': 'Establecer idioma',
        'SetRelativePath': 'Establecer ruta relativa',
        'Show Left in File Manager': 'Mostrar izquierda en el gestor de archivos',
        'Show Right in File Manager': 'Mostrar derecha en el gestor de archivos',
        'Show files marked for deletion on either or both sides': 'Mostrar archivos marcados para eliminar en uno o '
                                                                  'ambos lados',
        'Show files that are completely identical on both sides': 'Mostrar archivos que son completamente idénticos en '
                                                                  'ambos lados',
        'Show files that exist on both sides, whether identical or different': 'Mostrar archivos presentes en ambos '
                                                                               'lados, sean idénticos o diferentes',
        'Show files that need to be copied or updated from Left to Right': 'Mostrar archivos que deben copiarse o '
                                                                           'actualizarse de izquierda a derecha',
        'Show files that need to be copied or updated from Right to Left': 'Mostrar archivos que deben copiarse o '
                                                                           'actualizarse de derecha a izquierda',
        'Show items with conflicts (like file vs directory) or manually skipped entries': 'Mostrar elementos con '
                                                                                          'conflictos (p. ej. archivo '
                                                                                          'frente a carpeta) o '
                                                                                          'entradas omitidas',
        'Show orphan files that exist on one side only': 'Mostrar archivos aislados que solo existen en un lado',
        'Show:': 'Mostrar:',
        'ShowContextMenu': 'Mostrar menú contextual',
        'Single Mark': 'Marca única',
        'Singles': 'En un solo lado',
        'Size:': 'Tamaño:',
        'Skip / Do Nothing (--)': 'Omitir / No hacer nada (--)',
        'Skipped / Conflicts: %d items (will not be synchronized)': 'Omitidos / Conflictos: %d elementos (no se '
                                                                    'sincronizarán)',
        'Smart Box': 'Recuadro inteligente',
        'Soft Enhance': 'Mejora suave',
        'Start Synchronization': 'Iniciar sincronización',
        'Straighten:': 'Enderezar:',
        'Strict mirror from Left to Right: right-only files will be deleted, and newer right files will not overwrite left': 'Reflejo '
                                                                                                                             'estricto '
                                                                                                                             'de '
                                                                                                                             'izquierda '
                                                                                                                             'a '
                                                                                                                             'derecha: '
                                                                                                                             'se '
                                                                                                                             'eliminarán '
                                                                                                                             'los '
                                                                                                                             'archivos '
                                                                                                                             'solo '
                                                                                                                             'a '
                                                                                                                             'la '
                                                                                                                             'derecha '
                                                                                                                             'y '
                                                                                                                             'los '
                                                                                                                             'más '
                                                                                                                             'recientes '
                                                                                                                             'no '
                                                                                                                             'sobrescribirán '
                                                                                                                             'la '
                                                                                                                             'izquierda',
        'Swap Left and Right directories and re-compare': 'Intercambiar directorios y volver a comparar de inmediato',
        'Synchronize Directories': 'Sincronizar directorios',
        'Synchronized %d %s successfully.': 'Se sincronizaron con éxito %d %s.',
        'Synchronizing: %s': 'Sincronizando: %s',
        'Text': 'Texto',
        'Text Watermark': 'Marca de texto',
        'Tiled': 'En mosaico',
        'Tiled Anti-Copy': 'Protección anticopia en mosaico',
        'Top Left': 'Superior izquierda',
        'Touch-up / Healing': 'Retoque y corrección',
        'Type:': 'Tipo:',
        'Undo': 'Deshacer',
        'View Left File': 'Ver archivo izquierdo',
        'View Right File': 'Ver archivo derecho',
        'W:': 'An:',
        'Watermark': 'Marca de agua',
        'Width:': 'Grosor:',
        'Wildcard filter, e.g. *.py;*.txt or *.txt | temp*;*.bak': 'Filtro de comodines, p. ej. *.py;*.txt o *.txt | '
                                                                   'temp*;*.bak',
        'Wildcard filter, e.g. *.py;*.txt to include, or *.txt | temp*;*.bak to exclude patterns': 'Filtro con '
                                                                                                   'comodines '
                                                                                                   '(*.py;*.txt); use '
                                                                                                   "'|' para excluir "
                                                                                                   'patrones (*.* | '
                                                                                                   '*.bak;*.tmp)',
        "Wildcard filter: patterns before '|' are included, and patterns after '|' are excluded from comparison. For example, '*.*|*.tmp;*.bak' compares all files while completely skipping any *.tmp and *.bak files.": 'Filtro '
                                                                                                                                                                                                                          'de '
                                                                                                                                                                                                                          'comodines: '
                                                                                                                                                                                                                          'los '
                                                                                                                                                                                                                          'patrones '
                                                                                                                                                                                                                          'antes '
                                                                                                                                                                                                                          'de '
                                                                                                                                                                                                                          "'|' "
                                                                                                                                                                                                                          'se '
                                                                                                                                                                                                                          'incluyen '
                                                                                                                                                                                                                          'y '
                                                                                                                                                                                                                          'los '
                                                                                                                                                                                                                          'patrones '
                                                                                                                                                                                                                          'después '
                                                                                                                                                                                                                          'de '
                                                                                                                                                                                                                          "'|' "
                                                                                                                                                                                                                          'se '
                                                                                                                                                                                                                          'excluyen '
                                                                                                                                                                                                                          'de '
                                                                                                                                                                                                                          'la '
                                                                                                                                                                                                                          'comparación. '
                                                                                                                                                                                                                          'Por '
                                                                                                                                                                                                                          'ejemplo, '
                                                                                                                                                                                                                          "'*.*|*.tmp;*.bak' "
                                                                                                                                                                                                                          'compara '
                                                                                                                                                                                                                          'todos '
                                                                                                                                                                                                                          'los '
                                                                                                                                                                                                                          'archivos '
                                                                                                                                                                                                                          'pero '
                                                                                                                                                                                                                          'omite '
                                                                                                                                                                                                                          'por '
                                                                                                                                                                                                                          'completo '
                                                                                                                                                                                                                          'los '
                                                                                                                                                                                                                          'archivos '
                                                                                                                                                                                                                          '*.tmp '
                                                                                                                                                                                                                          'y '
                                                                                                                                                                                                                          '*.bak.',
        'Zoom In': 'Acercar',
        'Zoom Out': 'Alejar',
        '[Selected: %d / %d items, Left: %s, Right: %s]': '[Seleccionados: %d / %d elementos, Izquierda: %s, Derecha: '
                                                          '%s]',
        '[Warning: %d paths permission denied]': '[Advertencia: permiso denegado para %d rutas]',
        '← Copy Left': '← Copiar a la izquierda',
        '→ Copy Right': '→ Copiar a la derecha',
        '≠ Conflict / Skip': '≠ Conflicto/Omitir',
        '✕ Delete': '✕ Eliminar'},
 'fr': {'%d %s occurred.': "%d %s s'est/se sont produit(s).",
        '&About Editor': "À &propos de l'éditeur",
        '&Deep Scan': '&Analyse approfondie',
        '&Go to Line...': '&Atteindre la ligne...',
        '&License & Registration...': '&Licence & Enregistrement...',
        '&Line Numbers': '&Numéros de ligne',
        '&Quick Search': 'Recherche &rapide',
        '&Reload / Revert': '&Recharger / Rétablir',
        '&Reset Zoom': '&Réinitialiser le zoom',
        '2x HD Upscale': 'Agrandissement HD 2x',
        '= Equal': '= Identique',
        'Activity Monitor': "Moniteur d'activité",
        'Actual Size': 'Taille réelle',
        'Add Watermark': 'Ajouter un filigrane',
        'Administrator Privileges Required': "Privilèges d'administrateur requis",
        'All %d comparison items copied to clipboard.': 'Tous les %d éléments de comparaison ont été copiés dans le '
                                                        'presse-papiers.',
        'Angle:': 'Angle :',
        'Annotate': 'Annoter',
        'Annotations & Mosaic': 'Annotations et mosaïque',
        'Annotations (%d)': 'Annotations (%d)',
        'App Sandbox Notice: In the App Store edition, Full Disk Access is recommended to discover and clean application caches and remnants in Library.': 'Avis '
                                                                                                                                                           'App '
                                                                                                                                                           'Sandbox '
                                                                                                                                                           ': '
                                                                                                                                                           'Dans '
                                                                                                                                                           "l'édition "
                                                                                                                                                           'App '
                                                                                                                                                           'Store, '
                                                                                                                                                           "l'accès "
                                                                                                                                                           'complet '
                                                                                                                                                           'au '
                                                                                                                                                           'disque '
                                                                                                                                                           'est '
                                                                                                                                                           'recommandé '
                                                                                                                                                           'pour '
                                                                                                                                                           'nettoyer '
                                                                                                                                                           'les '
                                                                                                                                                           'caches '
                                                                                                                                                           'et '
                                                                                                                                                           'résidus '
                                                                                                                                                           'dans '
                                                                                                                                                           'la '
                                                                                                                                                           'Bibliothèque.',
        'App Sandbox Notice: In the App Store edition, Full Disk Access is required to discover and clean user caches, logs, and trash.': 'Avis '
                                                                                                                                          'App '
                                                                                                                                          'Sandbox '
                                                                                                                                          ': '
                                                                                                                                          'Dans '
                                                                                                                                          "l'édition "
                                                                                                                                          'App '
                                                                                                                                          'Store, '
                                                                                                                                          "l'accès "
                                                                                                                                          'complet '
                                                                                                                                          'au '
                                                                                                                                          'disque '
                                                                                                                                          'est '
                                                                                                                                          'requis '
                                                                                                                                          'pour '
                                                                                                                                          'nettoyer '
                                                                                                                                          'les '
                                                                                                                                          'caches, '
                                                                                                                                          'journaux '
                                                                                                                                          'et '
                                                                                                                                          'la '
                                                                                                                                          'corbeille.',
        'Apply Crop': 'Appliquer le recadrage',
        'Apply Resize': 'Appliquer la taille',
        'ApplyFileAttr': 'Appliquer les attributs de fichier',
        'Arrow': 'Flèche',
        'Aspect Ratio:': "Format d'image :",
        'Asymmetric (Left -> Right Mirror)': 'Asymétrique (Miroir gauche -> droite)',
        'Audit Banner': "Bannière d'audit",
        'B&W Document': 'Document N&B',
        'Black & White Document': 'Document noir et blanc',
        'Bottom Right': 'En bas à droite',
        'Brush:': 'Pinceau :',
        'CONFIDENTIAL / 机密文件': 'CONFIDENTIAL / Confidentiel',
        'CancelFileOperation': "Annuler l'opération de fichier",
        'Center': 'Centré',
        'ChangeFileAttr': 'Modifier les attributs de fichier',
        'ChangePanelRoot': 'Changer la racine du panneau',
        'Choose Color': 'Choisir une couleur',
        'Choose Image...': 'Choisir une image...',
        'Clear': 'Effacer',
        'Close Locked Tab': "Fermer l'onglet verrouillé",
        'Close the directory synchronization dialog': 'Fermer la boîte de dialogue de synchronisation',
        'CmdLineInPath': 'Ligne de commande dans le chemin actif',
        'Color:': 'Couleur :',
        'Coming soon': 'Bientôt disponible',
        'Compare by Content (Diff Viewer)': 'Comparer par contenu (Visionneuse de diff)',
        'Compare by content': 'Comparer par contenu',
        'Compare by file size only and ignore timestamps; ideal for FAT drives or files copied across timezones': 'Comparer '
                                                                                                                  'uniquement '
                                                                                                                  'par '
                                                                                                                  'taille '
                                                                                                                  'sans '
                                                                                                                  'tenir '
                                                                                                                  'compte '
                                                                                                                  'des '
                                                                                                                  'dates '
                                                                                                                  '; '
                                                                                                                  'idéal '
                                                                                                                  'pour '
                                                                                                                  'clés '
                                                                                                                  'FAT '
                                                                                                                  'ou '
                                                                                                                  'copies '
                                                                                                                  'inter-fuseaux',
        'Compare subdirectories': 'Inclure les sous-répertoires',
        'Comparing: %s (%d items)': 'Comparaison : %s (%d éléments)',
        'Confidential Stamp': 'Tampon confidentiel',
        'Configure Toolbar...': "Configurer la barre d'outils...",
        'Confirm overwrite of existing files': "Confirmer l'écrasement des fichiers existants",
        'Confirm overwrite of existing files (%d will be overwritten)': "Confirmer l'écrasement des fichiers existants "
                                                                        '(%d seront écrasés)',
        'Conflict (same time, different content)': 'Conflit (même date, contenu différent)',
        'Connect without saving.\n\nEnter host details directly to establish a temporary connection.': 'Connexion '
                                                                                                       'rapide sans '
                                                                                                       'enregistrer.\n'
                                                                                                       '\n'
                                                                                                       'Entrez les '
                                                                                                       "détails d'hôte "
                                                                                                       'pour une '
                                                                                                       'connexion '
                                                                                                       'temporaire.',
        'Connection Manager.\n\nAdd, edit, delete and connect to saved FTP/SFTP/Samba connections.': 'Gestionnaire de '
                                                                                                     'connexions.\n'
                                                                                                     '\n'
                                                                                                     'Ajoutez, '
                                                                                                     'modifiez, '
                                                                                                     'supprimez et '
                                                                                                     'connectez vos '
                                                                                                     'accès '
                                                                                                     'FTP/SFTP/Samba.',
        'Contrast Enhance': 'Améliorer le contraste',
        'Copy All to Clipboard': 'Tout copier dans le presse-papiers',
        'Copy Left -> Right (%d %s)': 'Copier Gauche -> Droite (%d %s)',
        'Copy Left -> Right (->)': 'Copier de gauche à droite (->)',
        'Copy Right -> Left (%d %s)': 'Copier Droite -> Gauche (%d %s)',
        'Copy Right -> Left (<-)': 'Copier de droite à gauche (<-)',
        'Copy Selected to Clipboard': 'Copier la sélection dans le presse-papiers',
        'Crop': 'Recadrer',
        'Crop & Transform': 'Recadrer et transformer',
        'Current color': 'Couleur actuelle',
        'Custom Size': 'Taille personnalisée',
        'Custom color': 'Couleur personnalisée',
        'DO NOT COPY / 严禁复制': 'DO NOT COPY / Ne pas copier',
        'Default Directions': 'Restaurer les directions par défaut',
        'Delete Selected': 'Supprimer la sélection',
        'Delete from Left (%d %s)': 'Supprimer à gauche (%d %s)',
        'Delete from Right (%d %s)': 'Supprimer à droite (%d %s)',
        'Delete on Both': 'Supprimer des deux côtés',
        'Delete on Both (%d %s)': 'Supprimer des deux côtés (%d %s)',
        'Delete on Both (X-X)': 'Supprimer des deux côtés (X-X)',
        'Delete on Left (-X)': 'Supprimer uniquement à gauche (-X)',
        'Delete on Right (X-)': 'Supprimer uniquement à droite (X-)',
        'Different (date ignored)': 'Différent (date ignorée)',
        'Dir/File Conflict Warning': 'Avertissement de conflit répertoire/fichier',
        'Direction': 'Direction',
        'Directory History.\n\nShortcut: Alt+Down': 'Historique des dossiers.\n\nRaccourci : Alt+Bas',
        'Do you really want to close all tabs?': 'Voulez-vous vraiment fermer tous les onglets ?',
        'Double-click to change sync action': "Double-cliquez pour modifier l'action de synchronisation",
        'Double-click to edit': 'Double-cliquez pour modifier',
        'Duplicates': 'Présents des deux côtés',
        'Elevated Operation': 'Opération avec élévation',
        'Enter text to filter the current panel.\n\nType letters to quickly jump to matching files.': 'Saisissez du '
                                                                                                      'texte pour '
                                                                                                      'filtrer le '
                                                                                                      'panneau.\n'
                                                                                                      '\n'
                                                                                                      'Tapez des '
                                                                                                      'lettres pour '
                                                                                                      'atteindre '
                                                                                                      'directement les '
                                                                                                      'fichiers '
                                                                                                      'correspondants.',
        'Enter watermark text...': 'Saisir le texte du filigrane...',
        'Equal': 'Identique',
        'Equal to Opposite Panel Path.\n\nShortcut: Ctrl+=': 'Identique au panneau opposé.\n\nRaccourci : Ctrl+=',
        'Error loading image': "Erreur lors du chargement de l'image",
        "Execute system commands directly.\n\nUse 'cd' to quickly change the panel's directory.\nUse UP/DOWN arrows for command history.": 'Exécuter '
                                                                                                                                           'des '
                                                                                                                                           'commandes '
                                                                                                                                           'système '
                                                                                                                                           'directement.\n'
                                                                                                                                           '\n'
                                                                                                                                           "'cd' "
                                                                                                                                           'pour '
                                                                                                                                           'changer '
                                                                                                                                           'de '
                                                                                                                                           'dossier.\n'
                                                                                                                                           'Flèches '
                                                                                                                                           'Haut/Bas '
                                                                                                                                           'pour '
                                                                                                                                           "l'historique.",
        'Existing:': 'Existant :',
        'Export / Copy': 'Exporter / Copier',
        'Export Comparison to CSV': 'Exporter la comparaison en CSV',
        'Export to CSV...': 'Exporter vers CSV...',
        'Exported %d items successfully to:\n%s': '%d éléments exportés avec succès vers :\n%s',
        'FOR AUDIT ONLY / 仅供审核使用': 'FOR AUDIT ONLY / Pour audit uniquement',
        'File Details': 'Détails du fichier',
        'Files found: %d  (Equal: %d, → Right: %d, ← Left: %d, Delete Right: %d, Delete Left: %d, Delete Both: %d, Conflict/Skip: %d)': 'Fichiers '
                                                                                                                                        'trouvés '
                                                                                                                                        ': '
                                                                                                                                        '%d  '
                                                                                                                                        '(Identiques '
                                                                                                                                        ': '
                                                                                                                                        '%d, '
                                                                                                                                        '→ '
                                                                                                                                        'Droite '
                                                                                                                                        ': '
                                                                                                                                        '%d, '
                                                                                                                                        '← '
                                                                                                                                        'Gauche '
                                                                                                                                        ': '
                                                                                                                                        '%d, '
                                                                                                                                        'Supprimer '
                                                                                                                                        'à '
                                                                                                                                        'droite '
                                                                                                                                        ': '
                                                                                                                                        '%d, '
                                                                                                                                        'Supprimer '
                                                                                                                                        'à '
                                                                                                                                        'gauche '
                                                                                                                                        ': '
                                                                                                                                        '%d, '
                                                                                                                                        'Supprimer '
                                                                                                                                        'des '
                                                                                                                                        'deux '
                                                                                                                                        'côtés '
                                                                                                                                        ': '
                                                                                                                                        '%d, '
                                                                                                                                        'Conflit/Ignoré '
                                                                                                                                        ': '
                                                                                                                                        '%d)',
        'Filter': 'Filtrer',
        'Filter failed: %s': 'Échec du filtre : %s',
        'Filter:': 'Filtre :',
        'Fit to Window': 'Ajuster à la fenêtre',
        'Flip H': 'Retourner horizontalement',
        'Flip Horizontal': 'Retourner horizontalement',
        'Flip V': 'Retourner verticalement',
        'Flip Vertical': 'Retourner verticalement',
        'Font:': 'Police :',
        'Free Drag': 'Glisser librement',
        'Freeform': 'Format libre',
        'Freehand': 'Tracé libre',
        'Full Disk Access Required': 'Accès complet au disque requis',
        'Full Disk Access is Required for System Cleaner': "L'accès complet au disque est requis pour le nettoyeur",
        'Go to Home Directory.': 'Dossier personnel.',
        "Go to Parent Directory.\n\nShortcut: Backspace\nOr double-click '..' at the top of the file list.": 'Dossier '
                                                                                                             'parent.\n'
                                                                                                             '\n'
                                                                                                             'Raccourci '
                                                                                                             ': Retour '
                                                                                                             'arrière\n'
                                                                                                             'Ou '
                                                                                                             'double-cliquez '
                                                                                                             "sur '..' "
                                                                                                             'en haut '
                                                                                                             'de la '
                                                                                                             'liste.',
        'Go to Root Directory.\n\nShortcut: Ctrl+\\': 'Répertoire racine.\n\nRaccourci : Ctrl+\\',
        'Grant Access in Settings…': 'Autoriser dans Réglages Système…',
        'H:': 'H :',
        'Heal': 'Retoucher',
        'Ignore date': 'Ignorer la date de modification',
        "Image '%s' has unsaved changes.\nDo you want to save before closing?": "L'image '%s' contient des "
                                                                                'modifications non enregistrées.\n'
                                                                                'Voulez-vous enregistrer avant de '
                                                                                'fermer ?',
        'Image Editor': "Éditeur d'images",
        'Image Watermark': 'Filigrane image',
        'Images (*.png *.jpg *.jpeg *.bmp *.svg)': 'Fichiers image (*.png *.jpg *.jpeg *.bmp *.svg)',
        'Immediately cancel the ongoing directory comparison or file synchronization': 'Annuler immédiatement la '
                                                                                       'comparaison ou la '
                                                                                       'synchronisation en cours',
        'In the Mac App Store edition, macOS App Sandbox prevents scanning user caches, logs, and trash without Full Disk Access.\n\nWould you like to open System Settings to grant access now?': 'Dans '
                                                                                                                                                                                                   "l'édition "
                                                                                                                                                                                                   'Mac '
                                                                                                                                                                                                   'App '
                                                                                                                                                                                                   'Store, '
                                                                                                                                                                                                   "l'App "
                                                                                                                                                                                                   'Sandbox '
                                                                                                                                                                                                   'empêche '
                                                                                                                                                                                                   "l'analyse "
                                                                                                                                                                                                   'des '
                                                                                                                                                                                                   'caches '
                                                                                                                                                                                                   'sans '
                                                                                                                                                                                                   'accès '
                                                                                                                                                                                                   'complet '
                                                                                                                                                                                                   'au '
                                                                                                                                                                                                   'disque.\n'
                                                                                                                                                                                                   '\n'
                                                                                                                                                                                                   'Souhaitez-vous '
                                                                                                                                                                                                   'ouvrir '
                                                                                                                                                                                                   'Réglages '
                                                                                                                                                                                                   'Système '
                                                                                                                                                                                                   'maintenant '
                                                                                                                                                                                                   '?',
        'Intensity:': 'Intensité :',
        'Invert Selection': 'Inverser la sélection',
        'Left Date': 'Date gauche',
        'Left Size': 'Taille gauche',
        'Left directory does not exist:\n%s': "Le répertoire gauche n'existe pas :\n%s",
        'Left is newer': 'Gauche plus récente',
        'Left missing': 'Absent à gauche (uniquement à droite)',
        'Left:': 'Gauche :',
        'Limit comparison only to the files and folders selected in the main panel': 'Limiter la comparaison aux '
                                                                                     'fichiers et dossiers '
                                                                                     'sélectionnés dans le panneau '
                                                                                     'principal',
        'Limit comparison only to the files and folders selected in the main panel (disabled because no files were selected in the panel)': 'Limiter '
                                                                                                                                            'la '
                                                                                                                                            'comparaison '
                                                                                                                                            'aux '
                                                                                                                                            'fichiers '
                                                                                                                                            'et '
                                                                                                                                            'dossiers '
                                                                                                                                            'sélectionnés '
                                                                                                                                            'dans '
                                                                                                                                            'le '
                                                                                                                                            'panneau '
                                                                                                                                            'principal '
                                                                                                                                            '(désactivé '
                                                                                                                                            'car '
                                                                                                                                            'aucun '
                                                                                                                                            'fichier '
                                                                                                                                            "n'est "
                                                                                                                                            'sélectionné)',
        'Manual Brush': 'Pinceau manuel',
        'More toolbar actions': "Plus d'actions de barre d'outils",
        'Mosaic': 'Mosaïque',
        'New:': 'Nouveau :',
        'No operational directions were selected.': 'Aucune direction de synchronisation sélectionnée.',
        'Nothing to Synchronize': 'Aucune différence (synchronisation inutile)',
        'One or more operations replace a directory with a file or a file with a directory.\nExisting target items will be replaced. Do you want to continue?': 'Une '
                                                                                                                                                                'ou '
                                                                                                                                                                'plusieurs '
                                                                                                                                                                'opérations '
                                                                                                                                                                'remplacent '
                                                                                                                                                                'un '
                                                                                                                                                                'répertoire '
                                                                                                                                                                'par '
                                                                                                                                                                'un '
                                                                                                                                                                'fichier '
                                                                                                                                                                'ou '
                                                                                                                                                                'un '
                                                                                                                                                                'fichier '
                                                                                                                                                                'par '
                                                                                                                                                                'un '
                                                                                                                                                                'répertoire.\n'
                                                                                                                                                                'Les '
                                                                                                                                                                'éléments '
                                                                                                                                                                'cibles '
                                                                                                                                                                'existants '
                                                                                                                                                                'seront '
                                                                                                                                                                'remplacés. '
                                                                                                                                                                'Voulez-vous '
                                                                                                                                                                'continuer '
                                                                                                                                                                '?',
        'Only selected': 'Sélection uniquement',
        'Only selected (%d)': 'Sélection uniquement (%d)',
        'Opacity:': 'Opacité :',
        'Open System Settings': 'Ouvrir Réglages Système',
        'Open macOS Activity Monitor for system process management': "Ouvrir le Moniteur d'activité macOS pour la "
                                                                     'gestion des processus',
        'Open pre-flight dialog to preview and execute the file copy and delete operations': 'Ouvrir le dialogue de '
                                                                                             'confirmation pour '
                                                                                             'prévisualiser et '
                                                                                             'exécuter les copies et '
                                                                                             'suppressions',
        'Operation stopped.': 'Opération arrêtée.',
        'Overwrite': 'Écraser',
        'Paths': 'Chemins',
        'Perform byte-by-byte content comparison; slower, but catches differing files even if dates match': 'Comparer '
                                                                                                            'le '
                                                                                                            'contenu '
                                                                                                            'octet par '
                                                                                                            'octet ; '
                                                                                                            'plus '
                                                                                                            'lent, '
                                                                                                            'mais '
                                                                                                            'détecte '
                                                                                                            'les '
                                                                                                            'différences '
                                                                                                            'même si '
                                                                                                            'les dates '
                                                                                                            'coïncident',
        'Permission Denied': 'Accès refusé',
        'Placement:': 'Emplacement :',
        'Portrait Beautify': 'Embellissement de portrait',
        'Presets:': 'Préréglages :',
        "Press '/' to activate command mode.": "Appuyez sur '/' pour activer le mode commande.",
        'Proportional': 'Proportionnel',
        'Re-check': 'Revérifier',
        "Ready. Click 'Compare' to inspect directories.": 'Prêt. Cliquez sur « Comparer » pour inspecter les '
                                                          'répertoires.',
        'Rectangle': 'Rectangle',
        'Recursively dive into all subdirectories to compare files across every nested level': 'Parcourir '
                                                                                               'récursivement tous les '
                                                                                               'sous-répertoires et '
                                                                                               'comparer les fichiers '
                                                                                               'à tous les niveaux',
        'Redo': 'Rétablir',
        'Removal Tools:': 'Outils de suppression :',
        'Remove Watermark': 'Supprimer le filigrane',
        'Reset': 'Réinitialiser',
        'Resize Image': "Redimensionner l'image",
        'Reveal Left in Finder': 'Afficher à gauche dans le Finder',
        'Reveal Right in Finder': 'Afficher à droite dans le Finder',
        'Reverse Directions': 'Inverser les directions de synchronisation',
        'Right Date': 'Date droite',
        'Right Size': 'Taille droite',
        'Right directory does not exist:\n%s': "Le répertoire droit n'existe pas :\n%s",
        'Right is newer': 'Droite plus récente',
        'Right is newer (skipped in asymmetric)': 'Droite plus récente (ignoré en mode asymétrique)',
        'Right missing': 'Absent à droite (uniquement à gauche)',
        'Right:': 'Droite :',
        'Rotate Left': 'Tourner à gauche',
        'Rotate Right': 'Tourner à droite',
        'Run as Administrator': "Exécuter en tant qu'administrateur",
        'SAMPLE / 示例水印': 'SAMPLE / Échantillon',
        'Save As': 'Enregistrer sous',
        'Save Image As': "Enregistrer l'image sous...",
        'SaveFilePosition': 'Enregistrer la position du fichier',
        'Scale:': 'Échelle :',
        'Scan Anyway': 'Analyser quand même',
        'Scan both directories and list all differences between them': 'Scanner les deux répertoires et lister toutes '
                                                                       'les différences',
        'Select Area': 'Sélectionner la zone',
        'Select Left Directory': 'Sélectionner le répertoire gauche',
        'Select Right Directory': 'Sélectionner le répertoire droit',
        'Select the source directory on the left': 'Sélectionner le répertoire source à gauche',
        'Select the target directory on the right': 'Sélectionner le répertoire cible à droite',
        'Selection': 'Sélection',
        'SendByEmail': 'Envoyer par e-mail',
        'SetLocale': 'Définir la langue',
        'SetRelativePath': 'Définir le chemin relatif',
        'Show Left in File Manager': 'Afficher à gauche dans le gestionnaire de fichiers',
        'Show Right in File Manager': 'Afficher à droite dans le gestionnaire de fichiers',
        'Show files marked for deletion on either or both sides': "Afficher les fichiers marqués pour suppression d'un "
                                                                  'côté ou des deux côtés',
        'Show files that are completely identical on both sides': 'Afficher les fichiers parfaitement identiques des '
                                                                  'deux côtés',
        'Show files that exist on both sides, whether identical or different': 'Afficher les fichiers présents des '
                                                                               "deux côtés, qu'ils soient identiques "
                                                                               'ou non',
        'Show files that need to be copied or updated from Left to Right': 'Afficher les fichiers à copier ou mettre à '
                                                                           'jour de gauche à droite',
        'Show files that need to be copied or updated from Right to Left': 'Afficher les fichiers à copier ou mettre à '
                                                                           'jour de droite à gauche',
        'Show items with conflicts (like file vs directory) or manually skipped entries': 'Afficher les éléments en '
                                                                                          'conflit (ex. fichier contre '
                                                                                          'dossier) ou ignorés '
                                                                                          'manuellement',
        'Show orphan files that exist on one side only': "Afficher les fichiers isolés n'existant que d'un seul côté",
        'Show:': 'Afficher :',
        'ShowContextMenu': 'Afficher le menu contextuel',
        'Single Mark': 'Marque unique',
        'Singles': 'Sur un seul côté',
        'Size:': 'Taille :',
        'Skip / Do Nothing (--)': 'Ignorer / Ne rien faire (--)',
        'Skipped / Conflicts: %d items (will not be synchronized)': 'Ignorés / Conflits : %d éléments (ne seront pas '
                                                                    'synchronisés)',
        'Smart Box': 'Cadre intelligent',
        'Soft Enhance': 'Amélioration douce',
        'Source:': 'Source :',
        'Start Synchronization': 'Démarrer la synchronisation',
        'Straighten:': 'Redresser :',
        'Strict mirror from Left to Right: right-only files will be deleted, and newer right files will not overwrite left': 'Miroir '
                                                                                                                             'strict '
                                                                                                                             'de '
                                                                                                                             'gauche '
                                                                                                                             'à '
                                                                                                                             'droite '
                                                                                                                             ': '
                                                                                                                             'les '
                                                                                                                             'fichiers '
                                                                                                                             'uniquement '
                                                                                                                             'à '
                                                                                                                             'droite '
                                                                                                                             'seront '
                                                                                                                             'supprimés, '
                                                                                                                             'et '
                                                                                                                             'les '
                                                                                                                             'plus '
                                                                                                                             'récents '
                                                                                                                             'à '
                                                                                                                             'droite '
                                                                                                                             "n'écraseront "
                                                                                                                             'pas '
                                                                                                                             'la '
                                                                                                                             'gauche',
        'Swap Left and Right directories and re-compare': 'Permuter les répertoires gauche et droit et recomparer '
                                                          'aussitôt',
        'Synchronize Directories': 'Synchroniser les dossiers',
        'Synchronized %d %s successfully.': '%d %s synchronisé(s) avec succès.',
        'Synchronizing: %s': 'Synchronisation : %s',
        'System status monitor hidden. Re-enable via View menu or toolbar right-click.': "Moniteur d'état du système "
                                                                                         'masqué. Réactivez via le '
                                                                                         'menu Présentation ou clic '
                                                                                         'droit.',
        "Tab '%s' is locked. Do you really want to close it?": "L'onglet '%s' est verrouillé. Voulez-vous vraiment le "
                                                               'fermer ?',
        'Target file already exists. Overwrite?': 'Le fichier cible existe déjà. Écraser ?',
        'Target:': 'Cible :',
        'Text': 'Texte',
        'Text Watermark': 'Filigrane texte',
        'Tiled': 'En mosaïque',
        'Tiled Anti-Copy': 'Protection anti-copie en mosaïque',
        'Top Left': 'En haut à gauche',
        'Touch-up / Healing': 'Retouche et correction',
        'Type:': 'Type :',
        'Undo': 'Annuler',
        'View Left File': 'Afficher le fichier de gauche',
        'View Right File': 'Afficher le fichier de droite',
        'View in Activity Monitor…': "Afficher dans le Moniteur d'activité…",
        'W:': 'L :',
        'Watermark': 'Filigrane',
        'Width:': 'Épaisseur :',
        'Wildcard filter, e.g. *.py;*.txt or *.txt | temp*;*.bak': 'Filtre avec caractères génériques, ex. *.py;*.txt '
                                                                   'ou *.txt | temp*;*.bak',
        'Wildcard filter, e.g. *.py;*.txt to include, or *.txt | temp*;*.bak to exclude patterns': 'Filtre avec jokers '
                                                                                                   '(*.py;*.txt) ; '
                                                                                                   "utilisez '|' pour "
                                                                                                   'exclure des motifs '
                                                                                                   '(*.* | '
                                                                                                   '*.bak;*.tmp)',
        "Wildcard filter: patterns before '|' are included, and patterns after '|' are excluded from comparison. For example, '*.*|*.tmp;*.bak' compares all files while completely skipping any *.tmp and *.bak files.": 'Filtre '
                                                                                                                                                                                                                          'avec '
                                                                                                                                                                                                                          'jokers '
                                                                                                                                                                                                                          ': '
                                                                                                                                                                                                                          'les '
                                                                                                                                                                                                                          'motifs '
                                                                                                                                                                                                                          'avant '
                                                                                                                                                                                                                          "'|' "
                                                                                                                                                                                                                          'sont '
                                                                                                                                                                                                                          'inclus, '
                                                                                                                                                                                                                          'ceux '
                                                                                                                                                                                                                          'après '
                                                                                                                                                                                                                          "'|' "
                                                                                                                                                                                                                          'sont '
                                                                                                                                                                                                                          'exclus '
                                                                                                                                                                                                                          'de '
                                                                                                                                                                                                                          'la '
                                                                                                                                                                                                                          'comparaison. '
                                                                                                                                                                                                                          'Par '
                                                                                                                                                                                                                          'exemple, '
                                                                                                                                                                                                                          "'*.*|*.tmp;*.bak' "
                                                                                                                                                                                                                          'compare '
                                                                                                                                                                                                                          'tous '
                                                                                                                                                                                                                          'les '
                                                                                                                                                                                                                          'fichiers '
                                                                                                                                                                                                                          'tout '
                                                                                                                                                                                                                          'en '
                                                                                                                                                                                                                          'ignorant '
                                                                                                                                                                                                                          'complètement '
                                                                                                                                                                                                                          'les '
                                                                                                                                                                                                                          'fichiers '
                                                                                                                                                                                                                          '*.tmp '
                                                                                                                                                                                                                          'et '
                                                                                                                                                                                                                          '*.bak.',
        'Zoom In': 'Zoom avant',
        'Zoom Out': 'Zoom arrière',
        '[Selected: %d / %d items, Left: %s, Right: %s]': '[Sélectionnés : %d / %d éléments, Gauche : %s, Droite : %s]',
        '[Warning: %d paths permission denied]': '[Avertissement : accès refusé pour %d chemins]',
        'file': 'fichier(s)',
        'item': 'élément(s)',
        'will be overwritten': 'sera écrasé',
        '← Copy Left': '← Copier vers la gauche',
        '→ Copy Right': '→ Copier vers la droite',
        '≠ Conflict / Skip': '≠ Conflit/Ignoré',
        '⚠ Full Disk Access not granted. Some folders may be inaccessible. Go to Tools → Grant Filesystem Access… to fix this.': '⚠ '
                                                                                                                                 'Accès '
                                                                                                                                 'complet '
                                                                                                                                 'au '
                                                                                                                                 'disque '
                                                                                                                                 'non '
                                                                                                                                 'accordé. '
                                                                                                                                 'Certains '
                                                                                                                                 'dossiers '
                                                                                                                                 'peuvent '
                                                                                                                                 'être '
                                                                                                                                 'inaccessibles. '
                                                                                                                                 'Allez '
                                                                                                                                 'dans '
                                                                                                                                 'Outils '
                                                                                                                                 '→ '
                                                                                                                                 'Accorder '
                                                                                                                                 "l'accès "
                                                                                                                                 'au '
                                                                                                                                 'système '
                                                                                                                                 'de '
                                                                                                                                 'fichiers… '
                                                                                                                                 'pour '
                                                                                                                                 'régler '
                                                                                                                                 'cela.',
        '✕ Delete': '✕ Supprimer'},
 'ja': {'%d %s occurred.': '%d 件の%sが発生しました。',
        '&About Editor': 'エディターについて(&A)',
        '&Deep Scan': 'ディープスキャン(&D)',
        '&Go to Line...': '指定行へ移動(&G)...',
        '&License & Registration...': 'ライセンスと製品登録(&L)...',
        '&Line Numbers': '行番号(&L)',
        '&Quick Search': 'クイック検索(&Q)',
        '&Reload / Revert': '再読み込み・元に戻す(&R)',
        '&Reset Zoom': '拡大率をリセット(&R)',
        '2x HD Upscale': '2倍超解像拡大',
        '= Equal': '= 一致',
        'Activity Monitor': 'アクティビティモニタ',
        'Actual Size': '実際のサイズ',
        'Add Watermark': '透かしを追加',
        'Administrator Privileges Required': '管理者権限が必要です',
        'All %d comparison items copied to clipboard.': 'すべての比較項目 (%d 件) をクリップボードにコピーしました。',
        'Angle:': '角度:',
        'Annotate': '注釈',
        'Annotations & Mosaic': '注釈とモザイク',
        'Annotations (%d)': '注釈 (%d)',
        'App Sandbox Notice: In the App Store edition, Full Disk Access is recommended to discover and clean application caches and remnants in Library.': 'App '
                                                                                                                                                           'Sandbox '
                                                                                                                                                           'の通知: '
                                                                                                                                                           'App '
                                                                                                                                                           'Store '
                                                                                                                                                           '版では、ライブラリ内のアプリキャッシュや残存ファイルを検出してクリーンアップするためにフルディスクアクセスの許可を推奨します。',
        'App Sandbox Notice: In the App Store edition, Full Disk Access is required to discover and clean user caches, logs, and trash.': 'App '
                                                                                                                                          'Sandbox '
                                                                                                                                          'の通知: '
                                                                                                                                          'App '
                                                                                                                                          'Store '
                                                                                                                                          '版では、ユーザーキャッシュ、ログ、ゴミ箱のスキャンとクリーンアップにフルディスクアクセスが必要です。',
        'Apply Crop': 'トリミング適用',
        'Apply Resize': 'サイズ適用',
        'ApplyFileAttr': 'ファイル属性を適用',
        'Arrow': '矢印',
        'Aspect Ratio:': 'アスペクト比:',
        'Asymmetric (Left -> Right Mirror)': '非対称 (左 -> 右のミラーリング)',
        'Audit Banner': '監査用バナー',
        'B&W Document': '白黒文書化',
        'Black & White Document': '白黒文書化',
        'Bottom Right': '右下',
        'Brush:': 'ブラシ幅:',
        'CONFIDENTIAL / 机密文件': 'CONFIDENTIAL / 社外秘',
        'CancelFileOperation': 'ファイル操作を中止',
        'Center': '中央',
        'ChangeFileAttr': 'ファイル属性を変更',
        'ChangePanelRoot': 'パネルのルートディレクトリを変更',
        'Choose Color': 'カラーを選択',
        'Choose Image...': '画像を選択...',
        'Clear': 'クリア',
        'Close Locked Tab': 'ロックされたタブを閉じる',
        'Close the directory synchronization dialog': 'ディレクトリ同期ダイアログを閉じる',
        'CmdLineInPath': '現在のパスでコマンドラインを開く',
        'Color:': 'カラー:',
        'Coming soon': '近日公開',
        'Compare by Content (Diff Viewer)': '内容の差分を比較 (差分ビューアー)',
        'Compare by content': 'ファイル内容で比較',
        'Compare by file size only and ignore timestamps; ideal for FAT drives or files copied across timezones': '日時は無視しサイズだけで比較。FATドライブやタイムゾーンをまたいだコピーに便利',
        'Compare subdirectories': 'サブディレクトリを含める',
        'Comparing: %s (%d items)': '比較中: %s (%d 件)',
        'Confidential Stamp': '社外秘スタンプ',
        'Configure Toolbar...': 'ツールバーの設定...',
        'Confirm overwrite of existing files': '既存ファイルを上書きする前に確認',
        'Confirm overwrite of existing files (%d will be overwritten)': '既存ファイルを上書きする前に確認 (%d 件が上書きされます)',
        'Conflict (same time, different content)': '競合 (日時は一致、内容が不一致)',
        'Connect without saving.\n\nEnter host details directly to establish a temporary connection.': '保存せずにクイック接続します。\n'
                                                                                                       '\n'
                                                                                                       'ホスト情報を直接入力して一時接続を確立します。',
        'Connection Manager.\n\nAdd, edit, delete and connect to saved FTP/SFTP/Samba connections.': '接続マネージャー。\n'
                                                                                                     '\n'
                                                                                                     '保存された '
                                                                                                     'FTP/SFTP/Samba '
                                                                                                     '接続の追加・編集・削除・接続を行います。',
        'Contrast Enhance': 'コントラスト強調',
        'Copy All to Clipboard': 'すべてクリップボードにコピー',
        'Copy Left -> Right (%d %s)': '左から右へコピー (%d %s)',
        'Copy Left -> Right (->)': '左から右へコピー (->)',
        'Copy Right -> Left (%d %s)': '右から左へコピー (%d %s)',
        'Copy Right -> Left (<-)': '右から左へコピー (<-)',
        'Copy Selected to Clipboard': '選択項目をクリップボードにコピー',
        'Crop': 'トリミング',
        'Crop & Transform': 'トリミングと変形',
        'Current color': '現在のカラー',
        'Custom Size': 'カスタムサイズ',
        'Custom color': 'カスタムカラー',
        'DO NOT COPY / 严禁复制': 'DO NOT COPY / 複製禁止',
        'Default Directions': '既定の方向に戻す',
        'Delete Selected': '選択項目を削除',
        'Delete from Left (%d %s)': '左側から削除 (%d %s)',
        'Delete from Right (%d %s)': '右側から削除 (%d %s)',
        'Delete on Both': '両方で削除',
        'Delete on Both (%d %s)': '両方で削除 (%d %s)',
        'Delete on Both (X-X)': '両方で削除 (X-X)',
        'Delete on Left (-X)': '左側のみ削除 (-X)',
        'Delete on Right (X-)': '右側のみ削除 (X-)',
        'Different (date ignored)': '内容不一致 (日時は無視)',
        'Dir/File Conflict Warning': 'ディレクトリ/ファイルの競合の警告',
        'Direction': '方向',
        'Directory History.\n\nShortcut: Alt+Down': 'ディレクトリ履歴。\n\nショートカット: Alt+Down',
        'Do you really want to close all tabs?': 'すべてのタブを本当に閉じますか？',
        'Double-click to change sync action': 'ダブルクリックで同期動作を変更',
        'Double-click to edit': 'ダブルクリックで編集',
        'Duplicates': '両方に存在',
        'Elevated Operation': '昇格操作',
        'Enter text to filter the current panel.\n\nType letters to quickly jump to matching files.': '現在のパネルを絞り込むテキストを入力します。\n'
                                                                                                      '\n'
                                                                                                      '文字を入力すると一致するファイルへ素早くジャンプします。',
        'Enter watermark text...': '透かしテキストを入力...',
        'Equal': '一致',
        'Equal to Opposite Panel Path.\n\nShortcut: Ctrl+=': '反対側パネルと同じパスに移動します。\n\nショートカット: Ctrl+=',
        'Error loading image': '画像の読み込みエラー',
        "Execute system commands directly.\n\nUse 'cd' to quickly change the panel's directory.\nUse UP/DOWN arrows for command history.": 'システムコマンドを直接実行します。\n'
                                                                                                                                           '\n'
                                                                                                                                           "'cd' "
                                                                                                                                           'でパネルのディレクトリを素早く変更できます。\n'
                                                                                                                                           '上下矢印キーでコマンド履歴を参照できます。',
        'Existing:': '既存:',
        'Export / Copy': 'エクスポート / コピー',
        'Export Comparison to CSV': '比較結果を CSV にエクスポート',
        'Export to CSV...': 'CSV にエクスポート...',
        'Exported %d items successfully to:\n%s': '%d 件の項目を正常にエクスポートしました:\n%s',
        'FOR AUDIT ONLY / 仅供审核使用': 'FOR AUDIT ONLY / 監査専用',
        'File Details': 'ファイル詳細',
        'Files found: %d  (Equal: %d, → Right: %d, ← Left: %d, Delete Right: %d, Delete Left: %d, Delete Both: %d, Conflict/Skip: %d)': '検出ファイル: '
                                                                                                                                        '%d  '
                                                                                                                                        '(一致: '
                                                                                                                                        '%d, '
                                                                                                                                        '→ '
                                                                                                                                        '右へコピー: '
                                                                                                                                        '%d, '
                                                                                                                                        '← '
                                                                                                                                        '左へコピー: '
                                                                                                                                        '%d, '
                                                                                                                                        '右側を削除: '
                                                                                                                                        '%d, '
                                                                                                                                        '左側を削除: '
                                                                                                                                        '%d, '
                                                                                                                                        '両方を削除: '
                                                                                                                                        '%d, '
                                                                                                                                        '競合/スキップ: '
                                                                                                                                        '%d)',
        'Filter': 'フィルター',
        'Filter failed: %s': 'フィルター処理に失敗しました: %s',
        'Filter:': 'フィルター:',
        'Fit to Window': 'ウィンドウに合わせる',
        'Flip H': '左右反転',
        'Flip Horizontal': '左右反転',
        'Flip V': '上下反転',
        'Flip Vertical': '上下反転',
        'Font:': 'フォント:',
        'Free Drag': '自由配置',
        'Freeform': '自由比率',
        'Freehand': 'フリーハンド',
        'Full Disk Access Required': 'フルディスクアクセス権限が必要です',
        'Full Disk Access is Required for System Cleaner': 'システムクリーナーにはフルディスクアクセスが必要です',
        'Go to Home Directory.': 'ホームディレクトリに移動します。',
        "Go to Parent Directory.\n\nShortcut: Backspace\nOr double-click '..' at the top of the file list.": '親ディレクトリに移動します。\n'
                                                                                                             '\n'
                                                                                                             'ショートカット: '
                                                                                                             'Backspace\n'
                                                                                                             'またはファイルリスト先頭の '
                                                                                                             "'..' "
                                                                                                             'をダブルクリックします。',
        'Go to Root Directory.\n\nShortcut: Ctrl+\\': 'ルートディレクトリに移動します。\n\nショートカット: Ctrl+\\',
        'Grant Access in Settings…': 'システム設定でアクセスを許可…',
        'H:': '高:',
        'Heal': 'レタッチ',
        'Ignore date': '更新日時を無視',
        "Image '%s' has unsaved changes.\nDo you want to save before closing?": "画像 '%s' に未保存の変更があります。\n閉じる前に保存しますか？",
        'Image Editor': '画像エディター',
        'Image Watermark': '画像透かし',
        'Images (*.png *.jpg *.jpeg *.bmp *.svg)': '画像ファイル (*.png *.jpg *.jpeg *.bmp *.svg)',
        'Immediately cancel the ongoing directory comparison or file synchronization': '現在実行中の比較スキャンや同期処理を直ちに中止',
        'In the Mac App Store edition, macOS App Sandbox prevents scanning user caches, logs, and trash without Full Disk Access.\n\nWould you like to open System Settings to grant access now?': 'Mac '
                                                                                                                                                                                                   'App '
                                                                                                                                                                                                   'Store '
                                                                                                                                                                                                   '版では、フルディスクアクセスがない場合、macOS '
                                                                                                                                                                                                   'App '
                                                                                                                                                                                                   'Sandbox '
                                                                                                                                                                                                   'によりユーザーキャッシュやゴミ箱をスキャンできません。\n'
                                                                                                                                                                                                   '\n'
                                                                                                                                                                                                   '今すぐシステム設定を開いてアクセスを許可しますか？',
        'Intensity:': '適用強度:',
        'Invert Selection': '選択を反転',
        'Left Date': '左の日時',
        'Left Size': '左のサイズ',
        'Left directory does not exist:\n%s': '左側のディレクトリが存在しません:\n%s',
        'Left is newer': '左側が新しい',
        'Left missing': '右側のみ存在',
        'Left:': '左側:',
        'Limit comparison only to the files and folders selected in the main panel': 'メインパネルで現在選択されているファイルやフォルダーのみを対象に比較',
        'Limit comparison only to the files and folders selected in the main panel (disabled because no files were selected in the panel)': 'メインパネルで現在選択されているファイルとフォルダーのみを比較します '
                                                                                                                                            '(パネルでファイルが選択されていないため無効)',
        'Manual Brush': 'ブラシ除去',
        'More toolbar actions': 'その他のツールバー操作',
        'Mosaic': 'モザイク',
        'New:': '新規:',
        'No operational directions were selected.': '同期の方向が選択されていません。',
        'Nothing to Synchronize': '差異なし (同期の必要はありません)',
        'One or more operations replace a directory with a file or a file with a directory.\nExisting target items will be replaced. Do you want to continue?': '1つ以上の操作でディレクトリがファイルに、またはファイルがディレクトリに置き換えられます。\n'
                                                                                                                                                                '既存のターゲット項目は上書き置換されます。続行しますか？',
        'Only selected': '選択項目のみ',
        'Only selected (%d)': '選択項目のみ (%d)',
        'Opacity:': '不透明度:',
        'Open System Settings': 'システム設定を開く',
        'Open macOS Activity Monitor for system process management': 'macOS アクティビティモニタを開いてシステムプロセスを管理',
        'Open pre-flight dialog to preview and execute the file copy and delete operations': '確認ダイアログを開き、マークされたコピーや削除を安全に実行',
        'Operation stopped.': '操作が停止されました。',
        'Overwrite': '上書き保存',
        'Paths': 'パス',
        'Perform byte-by-byte content comparison; slower, but catches differing files even if dates match': 'バイト単位でファイル内容を比較。少し時間はかかりますが、日付が一致していても違いを検出',
        'Permission Denied': 'アクセスが拒否されました',
        'Placement:': '配置:',
        'Portrait Beautify': '美肌補正',
        'Presets:': 'プリセット:',
        "Press '/' to activate command mode.": "'/' キーを押してコマンドモードをアクティブにします。",
        'Proportional': '縦横比を固定',
        'Re-check': '再確認',
        "Ready. Click 'Compare' to inspect directories.": '準備完了。「比較」をクリックしてディレクトリを比較します。',
        'Rectangle': '矩形',
        'Recursively dive into all subdirectories to compare files across every nested level': 'すべてのサブディレクトリを再帰的に巡回し、深い階層のファイルまで漏れなく比較',
        'Redo': 'やり直し',
        'Removal Tools:': '除去ツール:',
        'Remove Watermark': '透かしを除去',
        'Reset': 'リセット',
        'Resize Image': 'サイズ変更',
        'Reveal Left in Finder': 'Finder で左側を表示',
        'Reveal Right in Finder': 'Finder で右側を表示',
        'Reverse Directions': '同期の方向を反転',
        'Right Date': '右の日時',
        'Right Size': '右のサイズ',
        'Right directory does not exist:\n%s': '右側のディレクトリが存在しません:\n%s',
        'Right is newer': '右側が新しい',
        'Right is newer (skipped in asymmetric)': '右側が新しい (非対称モードのためスキップ)',
        'Right missing': '左側のみ存在',
        'Right:': '右側:',
        'Rotate Left': '左に90°回転',
        'Rotate Right': '右に90°回転',
        'Run as Administrator': '管理者として実行',
        'SAMPLE / 示例水印': 'SAMPLE / サンプル透かし',
        'Save As': '別名保存',
        'Save Image As': '画像を別名で保存',
        'SaveFilePosition': 'カーソル位置を保存',
        'Scale:': '縮小・拡大:',
        'Scan Anyway': 'そのままスキャン',
        'Scan both directories and list all differences between them': '両方のディレクトリをスキャンしてすべてのファイル差分を一覧表示',
        'Select Area': '範囲選択',
        'Select Left Directory': '左側のディレクトリを選択',
        'Select Right Directory': '右側のディレクトリを選択',
        'Select the source directory on the left': '比べる元の左側ディレクトリを選択',
        'Select the target directory on the right': '比べる対象の右側ディレクトリを選択',
        'Selection': '選択',
        'SendByEmail': 'メールで送信',
        'SetLocale': '表示言語を設定',
        'SetRelativePath': '相対パスを設定',
        'Show Left in File Manager': 'ファイルマネージャーで左側を表示',
        'Show Right in File Manager': 'ファイルマネージャーで右側を表示',
        'Show files marked for deletion on either or both sides': '削除対象としてマークされたファイルを表示 (片側または両側)',
        'Show files that are completely identical on both sides': '左右で完全に一致している、何もしなくてよいファイルを表示',
        'Show files that exist on both sides, whether identical or different': '左右両方に存在するファイルを表示 (同一・不一致を問わず)',
        'Show files that need to be copied or updated from Left to Right': '左から右へコピーまたは更新が必要なファイルを表示',
        'Show files that need to be copied or updated from Right to Left': '右から左へコピーまたは更新が必要なファイルを表示',
        'Show items with conflicts (like file vs directory) or manually skipped entries': 'ファイルとフォルダーの不一致などの競合項目や、スキップ設定された項目を表示',
        'Show orphan files that exist on one side only': '片方にしか存在しない孤立ファイルを表示',
        'Show:': '表示:',
        'ShowContextMenu': 'コンテキストメニューを表示',
        'Single Mark': '単一マーク',
        'Singles': '片側のみ',
        'Size:': 'サイズ:',
        'Skip / Do Nothing (--)': 'スキップ / 処理しない (--)',
        'Skipped / Conflicts: %d items (will not be synchronized)': 'スキップ / 競合: %d 件 (同期されません)',
        'Smart Box': 'スマート矩形選択',
        'Soft Enhance': 'ソフト補正',
        'Source:': 'コピー元:',
        'Start Synchronization': '同期を開始',
        'Straighten:': '傾き補正:',
        'Strict mirror from Left to Right: right-only files will be deleted, and newer right files will not overwrite left': '左を基準にした一方向ミラーリング。右側のみのファイルは削除され、右側が新しくても左側には逆流しません',
        'Swap Left and Right directories and re-compare': '左右のディレクトリを入れ替えてすぐに再比較',
        'Synchronize Directories': 'ディレクトリの同期',
        'Synchronized %d %s successfully.': '%d 個の%sを正常に同期しました。',
        'Synchronizing: %s': '同期中: %s',
        'System status monitor hidden. Re-enable via View menu or toolbar right-click.': 'システムステータスモニターが非表示になりました。[表示] '
                                                                                         'メニューまたはツールバー右クリックで再有効化できます。',
        "Tab '%s' is locked. Do you really want to close it?": "タブ '%s' はロックされています。本当に閉じますか？",
        'Target file already exists. Overwrite?': '対象ファイルは既に存在します。上書きしますか？',
        'Target:': '対象:',
        'Text': 'テキスト',
        'Text Watermark': 'テキスト透かし',
        'Tiled': 'タイル配置',
        'Tiled Anti-Copy': '複製防止（全面タイル）',
        'Top Left': '左上',
        'Touch-up / Healing': 'レタッチ・修復',
        'Type:': '種類:',
        'Undo': '元に戻す',
        'View Left File': '左側のファイルを表示',
        'View Right File': '右側のファイルを表示',
        'View in Activity Monitor…': 'アクティビティモニタで表示…',
        'W:': '幅:',
        'Watermark': '透かし',
        'Width:': '線幅:',
        'Wildcard filter, e.g. *.py;*.txt or *.txt | temp*;*.bak': 'ワイルドカードフィルター (例: *.py;*.txt または *.txt | '
                                                                   'temp*;*.bak)',
        'Wildcard filter, e.g. *.py;*.txt to include, or *.txt | temp*;*.bak to exclude patterns': 'ワイルドカードでファイル絞り込み '
                                                                                                   '(*.py;*.txt)。「|」の後に除外パターンを指定可能 '
                                                                                                   '(*.* | *.bak)',
        "Wildcard filter: patterns before '|' are included, and patterns after '|' are excluded from comparison. For example, '*.*|*.tmp;*.bak' compares all files while completely skipping any *.tmp and *.bak files.": 'ワイルドカード絞り込み:「|」の前の一致ファイルを含め、「|」の後の一致ファイルを除外します。例えば「*.*|*.tmp;*.bak」はすべてのファイルを比較対象にしつつ、*.tmp '
                                                                                                                                                                                                                          'や '
                                                                                                                                                                                                                          '*.bak '
                                                                                                                                                                                                                          'ファイルを完全に除外して比較しません。',
        'Zoom In': '拡大',
        'Zoom Out': '縮小',
        '[Selected: %d / %d items, Left: %s, Right: %s]': '[選択: %d / %d 件, 左: %s, 右: %s]',
        '[Warning: %d paths permission denied]': '[警告: %d 個のパスへのアクセスが拒否されました]',
        'file': 'ファイル',
        'item': '個',
        'will be overwritten': 'が上書きされます',
        '← Copy Left': '← 左へコピー',
        '→ Copy Right': '→ 右へコピー',
        '≠ Conflict / Skip': '≠ 競合/スキップ',
        '⚠ Full Disk Access not granted. Some folders may be inaccessible. Go to Tools → Grant Filesystem Access… to fix this.': '⚠ '
                                                                                                                                 'フルディスクアクセスが許可されていません。一部のフォルダにアクセスできない場合があります。[ツール] '
                                                                                                                                 '→ '
                                                                                                                                 '[ファイルシステムアクセスを許可…] '
                                                                                                                                 'から設定してください。',
        '✕ Delete': '✕ 削除'},
 'ko': {'%d %s occurred.': '%d개 %s이(가) 발생했습니다.',
        '&About Editor': '편집기 정보(&A)',
        '&Deep Scan': '정밀 검사(&D)',
        '&Go to Line...': '줄로 이동(&G)...',
        '&License & Registration...': '라이선스 및 등록(&L)...',
        '&Line Numbers': '줄 번호(&L)',
        '&Quick Search': '빠른 검색(&Q)',
        '&Reload / Revert': '다시 불러오기 / 되돌리기(&R)',
        '&Reset Zoom': '확대/축소 초기화(&R)',
        '2x HD Upscale': '2배 초고해상도 확대',
        '= Equal': '= 일치',
        'Activity Monitor': '활성 상태 보기',
        'Actual Size': '실제 크기',
        'Add Watermark': '워터마크 추가',
        'Administrator Privileges Required': '관리자 권한이 필요합니다',
        'All %d comparison items copied to clipboard.': '모든 %d개 비교 항목이 클립보드에 복사되었습니다.',
        'Angle:': '각도:',
        'Annotate': '주석',
        'Annotations & Mosaic': '주석 및 모자이크',
        'Annotations (%d)': '주석 (%d)',
        'Apply Crop': '자르기 적용',
        'Apply Resize': '크기 적용',
        'ApplyFileAttr': '파일 속성 적용',
        'Arrow': '화살표',
        'Aspect Ratio:': '가로세로 비율:',
        'Asymmetric (Left -> Right Mirror)': '단방향 미러 (왼쪽 -> 오른쪽)',
        'Audit Banner': '감사용 배너',
        'B&W Document': '흑백 문서화',
        'Black & White Document': '흑백 문서화',
        'Bottom Right': '오른쪽 아래',
        'Brush:': '브러시 크기:',
        'CONFIDENTIAL / 机密文件': 'CONFIDENTIAL / 대외비',
        'CancelFileOperation': '파일 작업 취소',
        'Center': '가운데',
        'ChangeFileAttr': '파일 속성 변경',
        'ChangePanelRoot': '패널 루트 디렉터리 변경',
        'Choose Color': '색상 선택',
        'Choose Image...': '이미지 선택...',
        'Clear': '지우기',
        'Close Locked Tab': '잠긴 탭 닫기',
        'Close the directory synchronization dialog': '디렉터리 동기화 대화상자 닫기',
        'CmdLineInPath': '현재 경로에서 명령줄 실행',
        'Color:': '색상:',
        'Coming soon': '출시 예정',
        'Compare by Content (Diff Viewer)': '내용별 차이 비교 (비교 뷰어)',
        'Compare by content': '파일 내용으로 비교',
        'Compare by file size only and ignore timestamps; ideal for FAT drives or files copied across timezones': '수정 '
                                                                                                                  '시간을 '
                                                                                                                  '무시하고 '
                                                                                                                  '크기만 '
                                                                                                                  '비교합니다. '
                                                                                                                  'FAT '
                                                                                                                  '드라이브나 '
                                                                                                                  '시간대가 '
                                                                                                                  '다른 '
                                                                                                                  '곳에서 '
                                                                                                                  '복사된 '
                                                                                                                  '파일에 '
                                                                                                                  '유용합니다',
        'Compare subdirectories': '하위 디렉터리 포함',
        'Comparing: %s (%d items)': '비교 중: %s (%d개 항목)',
        'Confidential Stamp': '기밀 문서 스탬프',
        'Confirm overwrite of existing files': '기존 파일 덮어쓰기 확인',
        'Confirm overwrite of existing files (%d will be overwritten)': '기존 파일 덮어쓰기 확인 (%d개 덮어씀)',
        'Conflict (same time, different content)': '충돌 (시간 동일, 내용 다름)',
        'Contrast Enhance': '대비 향상',
        'Copy All to Clipboard': '전체 클립보드로 복사',
        'Copy Left -> Right (->)': '왼쪽에서 오른쪽으로 복사 (->)',
        'Copy Right -> Left (<-)': '오른쪽에서 왼쪽으로 복사 (<-)',
        'Copy Selected to Clipboard': '선택 항목 클립보드로 복사',
        'Crop': '자르기',
        'Crop & Transform': '자르기 및 변형',
        'Current color': '현재 색상',
        'Custom Size': '사용자 지정 크기',
        'Custom color': '사용자 지정 색상',
        'DO NOT COPY / 严禁复制': 'DO NOT COPY / 무단 복제 금지',
        'Default Directions': '기본 동기화 방향으로 복원',
        'Delete Selected': '선택 항목 삭제',
        'Delete on Both': '양쪽 모두에서 삭제',
        'Delete on Both (%d %s)': '양쪽 모두에서 삭제 (%d %s)',
        'Delete on Both (X-X)': '양쪽 모두에서 삭제 (X-X)',
        'Delete on Left (-X)': '왼쪽만 삭제 (-X)',
        'Delete on Right (X-)': '오른쪽만 삭제 (X-)',
        'Different (date ignored)': '내용 다름 (시간 무시됨)',
        'Dir/File Conflict Warning': '디렉터리/파일 충돌 경고',
        'Direction': '방향',
        'Double-click to change sync action': '더블클릭하여 동기화 작업 변경',
        'Double-click to edit': '더블클릭하여 편집',
        'Duplicates': '양쪽 모두 존재',
        'Elevated Operation': '권한 상승 작업',
        'Enter watermark text...': '워터마크 텍스트 입력...',
        'Equal': '일치',
        'Error loading image': '이미지 불러오기 오류',
        'Export / Copy': '내보내기 / 복사',
        'Export Comparison to CSV': '비교 결과를 CSV로 내보내기',
        'Export to CSV...': 'CSV로 내보내기...',
        'Exported %d items successfully to:\n%s': '%d개 항목을 다음 위치로 성공적으로 내보냈습니다:\n%s',
        'FOR AUDIT ONLY / 仅供审核使用': 'FOR AUDIT ONLY / 감사 전용',
        'Files found: %d  (Equal: %d, → Right: %d, ← Left: %d, Delete Right: %d, Delete Left: %d, Delete Both: %d, Conflict/Skip: %d)': '발견된 '
                                                                                                                                        '파일: '
                                                                                                                                        '%d  '
                                                                                                                                        '(일치: '
                                                                                                                                        '%d, '
                                                                                                                                        '→ '
                                                                                                                                        '오른쪽: '
                                                                                                                                        '%d, '
                                                                                                                                        '← '
                                                                                                                                        '왼쪽: '
                                                                                                                                        '%d, '
                                                                                                                                        '오른쪽 '
                                                                                                                                        '삭제: '
                                                                                                                                        '%d, '
                                                                                                                                        '왼쪽 '
                                                                                                                                        '삭제: '
                                                                                                                                        '%d, '
                                                                                                                                        '양쪽 '
                                                                                                                                        '삭제: '
                                                                                                                                        '%d, '
                                                                                                                                        '충돌/건너뜀: '
                                                                                                                                        '%d)',
        'Filter': '필터',
        'Filter failed: %s': '필터 적용 실패: %s',
        'Filter:': '필터:',
        'Fit to Window': '창에 맞추기',
        'Flip H': '좌우 대칭',
        'Flip Horizontal': '좌우 대칭',
        'Flip V': '상하 대칭',
        'Flip Vertical': '상하 대칭',
        'Font:': '글꼴:',
        'Free Drag': '자유 이동',
        'Freeform': '자유 비율',
        'Freehand': '자유 그리기',
        'H:': '높이:',
        'Heal': '보정',
        'Ignore date': '수정 시간 무시',
        "Image '%s' has unsaved changes.\nDo you want to save before closing?": "이미지 '%s'에 저장되지 않은 변경 사항이 있습니다.\n"
                                                                                '닫기 전에 저장하시겠습니까?',
        'Image Editor': '이미지 편집기',
        'Image Watermark': '이미지 워터마크',
        'Images (*.png *.jpg *.jpeg *.bmp *.svg)': '이미지 파일 (*.png *.jpg *.jpeg *.bmp *.svg)',
        'Immediately cancel the ongoing directory comparison or file synchronization': '진행 중인 디렉터리 비교 또는 파일 동기화 작업을 즉시 '
                                                                                       '중단',
        'Intensity:': '강도:',
        'Invert Selection': '선택 반전',
        'Left Date': '왼쪽 시간',
        'Left Size': '왼쪽 크기',
        'Left directory does not exist:\n%s': '왼쪽 디렉터리가 존재하지 않습니다:\n%s',
        'Left is newer': '왼쪽이 더 최신',
        'Left missing': '왼쪽 없음 (오른쪽에만 존재)',
        'Left:': '왼쪽:',
        'Limit comparison only to the files and folders selected in the main panel': '전체 탐색 대신 메인 패널에서 현재 선택한 파일 및 폴더만 '
                                                                                     '비교',
        'Limit comparison only to the files and folders selected in the main panel (disabled because no files were selected in the panel)': '기본 '
                                                                                                                                            '패널에서 '
                                                                                                                                            '선택한 '
                                                                                                                                            '파일 '
                                                                                                                                            '및 '
                                                                                                                                            '폴더만 '
                                                                                                                                            '비교합니다 '
                                                                                                                                            '(선택한 '
                                                                                                                                            '파일이 '
                                                                                                                                            '없어 '
                                                                                                                                            '비활성화됨)',
        'Manual Brush': '브러시 제거',
        'Mosaic': '모자이크',
        'Nothing to Synchronize': '차이 없음 (동기화 불필요)',
        'One or more operations replace a directory with a file or a file with a directory.\nExisting target items will be replaced. Do you want to continue?': '하나 '
                                                                                                                                                                '이상의 '
                                                                                                                                                                '작업에서 '
                                                                                                                                                                '디렉터리를 '
                                                                                                                                                                '파일로 '
                                                                                                                                                                '대체하거나 '
                                                                                                                                                                '파일을 '
                                                                                                                                                                '디렉터리로 '
                                                                                                                                                                '대체합니다.\n'
                                                                                                                                                                '기존 '
                                                                                                                                                                '대상 '
                                                                                                                                                                '항목이 '
                                                                                                                                                                '대체됩니다. '
                                                                                                                                                                '계속하시겠습니까?',
        'Only selected': '선택 항목만',
        'Only selected (%d)': '선택 항목만 (%d)',
        'Opacity:': '불투명도:',
        'Open pre-flight dialog to preview and execute the file copy and delete operations': '동기화 실행 대화상자를 열어 복사 및 삭제 '
                                                                                             '작업을 최종 확인 후 실행',
        'Operation stopped.': '작업이 중지되었습니다.',
        'Overwrite': '덮어쓰기',
        'Perform byte-by-byte content comparison; slower, but catches differing files even if dates match': '바이트 단위로 '
                                                                                                            '파일 내용을 '
                                                                                                            '비교합니다. '
                                                                                                            '속도는 다소 '
                                                                                                            '느리지만 수정 '
                                                                                                            '시간이 같아도 '
                                                                                                            '내용 차이를 '
                                                                                                            '감지합니다',
        'Permission Denied': '접근 권한이 없습니다',
        'Placement:': '배치:',
        'Portrait Beautify': '인물 보정',
        'Presets:': '프리셋:',
        'Proportional': '비율 유지',
        "Ready. Click 'Compare' to inspect directories.": "준비 완료. '비교'를 클릭하여 양쪽 디렉터리를 비교하세요.",
        'Rectangle': '직사각형',
        'Recursively dive into all subdirectories to compare files across every nested level': '모든 하위 디렉터리를 재귀적으로 탐색하여 '
                                                                                               '깊은 계층의 파일까지 꼼꼼하게 비교',
        'Redo': '다시 실행',
        'Removal Tools:': '제거 도구:',
        'Remove Watermark': '워터마크 제거',
        'Reset': '초기화',
        'Resize Image': '크기 조정',
        'Reveal Left in Finder': 'Finder에서 왼쪽 항목 보기',
        'Reveal Right in Finder': 'Finder에서 오른쪽 항목 보기',
        'Reverse Directions': '동기화 방향 반전',
        'Right Date': '오른쪽 시간',
        'Right Size': '오른쪽 크기',
        'Right directory does not exist:\n%s': '오른쪽 디렉터리가 존재하지 않습니다:\n%s',
        'Right is newer': '오른쪽이 더 최신',
        'Right is newer (skipped in asymmetric)': '오른쪽이 더 최신 (단방향 미러 모드에서 건너뜀)',
        'Right missing': '오른쪽 없음 (왼쪽에만 존재)',
        'Right:': '오른쪽:',
        'Rotate Left': '왼쪽으로 90° 회전',
        'Rotate Right': '오른쪽으로 90° 회전',
        'Run as Administrator': '관리자 권한으로 실행',
        'SAMPLE / 示例水印': 'SAMPLE / 샘플 워터마크',
        'Save As': '다른 이름으로 저장',
        'Save Image As': '다른 이름으로 이미지 저장',
        'SaveFilePosition': '파일 내 위치 저장',
        'Scale:': '비율:',
        'Scan both directories and list all differences between them': '양쪽 디렉터리를 스캔하여 모든 파일 차이점을 목록으로 표시',
        'Select Area': '영역 선택',
        'Select Left Directory': '왼쪽 디렉터리 선택',
        'Select Right Directory': '오른쪽 디렉터리 선택',
        'Select the source directory on the left': '비교할 원본 왼쪽 디렉터리 선택',
        'Select the target directory on the right': '비교 대상 오른쪽 디렉터리 선택',
        'Selection': '선택',
        'SendByEmail': '이메일로 보내기',
        'SetLocale': '언어 설정',
        'SetRelativePath': '상대 경로 설정',
        'Show Left in File Manager': '파일 관리자에서 왼쪽 항목 보기',
        'Show Right in File Manager': '파일 관리자에서 오른쪽 항목 보기',
        'Show files marked for deletion on either or both sides': '삭제 대상으로 지정된 파일 표시 (한쪽 또는 양쪽 모두)',
        'Show files that are completely identical on both sides': '양쪽이 완전히 일치하여 어떤 동기화 작업도 필요 없는 파일 표시',
        'Show files that exist on both sides, whether identical or different': '양쪽에 모두 존재하는 파일 표시 (내용 일치 여부 무관)',
        'Show files that need to be copied or updated from Left to Right': '왼쪽에서 오른쪽으로 복사하거나 업데이트해야 하는 파일 표시',
        'Show files that need to be copied or updated from Right to Left': '오른쪽에서 왼쪽으로 복사하거나 업데이트해야 하는 파일 표시',
        'Show items with conflicts (like file vs directory) or manually skipped entries': '파일 대 폴더 충돌이나 수동으로 건너뛴 항목 표시',
        'Show orphan files that exist on one side only': '한쪽에만 존재하는 고아 파일 표시',
        'Show:': '표시:',
        'ShowContextMenu': '컨텍스트 메뉴 표시',
        'Single Mark': '단일 마크',
        'Singles': '한쪽에만 존재',
        'Size:': '크기:',
        'Skip / Do Nothing (--)': '건너뛰기 / 작업 안 함 (--)',
        'Skipped / Conflicts: %d items (will not be synchronized)': '건너뜀 / 충돌: %d개 항목 (동기화되지 않음)',
        'Smart Box': '스마트 영역 선택',
        'Soft Enhance': '부드러운 보정',
        'Start Synchronization': '동기화 시작',
        'Straighten:': '기울기 보정:',
        'Strict mirror from Left to Right: right-only files will be deleted, and newer right files will not overwrite left': '왼쪽 '
                                                                                                                             '기준 '
                                                                                                                             '단방향 '
                                                                                                                             '미러링: '
                                                                                                                             '오른쪽에만 '
                                                                                                                             '있는 '
                                                                                                                             '파일은 '
                                                                                                                             '삭제되며 '
                                                                                                                             '오른쪽이 '
                                                                                                                             '더 '
                                                                                                                             '최신이어도 '
                                                                                                                             '왼쪽을 '
                                                                                                                             '덮어쓰지 '
                                                                                                                             '않습니다',
        'Swap Left and Right directories and re-compare': '좌우 디렉터리를 맞바꾸고 즉시 다시 비교',
        'Synchronize Directories': '디렉터리 동기화',
        'Synchronized %d %s successfully.': '%d개 %s을(를) 성공적으로 동기화했습니다.',
        'Synchronizing: %s': '동기화 중: %s',
        'Text': '텍스트',
        'Text Watermark': '텍스트 워터마크',
        'Tiled': '바둑판식',
        'Tiled Anti-Copy': '복제 방지(전체 바둑판식)',
        'Top Left': '왼쪽 위',
        'Touch-up / Healing': '보정 및 복원',
        'Type:': '종류:',
        'Undo': '실행 취소',
        'View Left File': '왼쪽 파일 보기',
        'View Right File': '오른쪽 파일 보기',
        'W:': '너비:',
        'Watermark': '워터마크',
        'Width:': '선 굵기:',
        'Wildcard filter, e.g. *.py;*.txt or *.txt | temp*;*.bak': '와일드카드 필터 (예: *.py;*.txt 또는 *.txt | temp*;*.bak)',
        'Wildcard filter, e.g. *.py;*.txt to include, or *.txt | temp*;*.bak to exclude patterns': '와일드카드 파일 필터 '
                                                                                                   "(*.py;*.txt). '|' "
                                                                                                   '기호 뒤에 제외할 패턴 지정 가능 '
                                                                                                   '(*.* | '
                                                                                                   '*.bak;*.tmp)',
        "Wildcard filter: patterns before '|' are included, and patterns after '|' are excluded from comparison. For example, '*.*|*.tmp;*.bak' compares all files while completely skipping any *.tmp and *.bak files.": '와일드카드 '
                                                                                                                                                                                                                          '필터: '
                                                                                                                                                                                                                          "'|' "
                                                                                                                                                                                                                          '앞의 '
                                                                                                                                                                                                                          '패턴은 '
                                                                                                                                                                                                                          '포함하고, '
                                                                                                                                                                                                                          "'|' "
                                                                                                                                                                                                                          '뒤의 '
                                                                                                                                                                                                                          '패턴은 '
                                                                                                                                                                                                                          '비교에서 '
                                                                                                                                                                                                                          '제외합니다. '
                                                                                                                                                                                                                          '예를 '
                                                                                                                                                                                                                          '들어 '
                                                                                                                                                                                                                          "'*.*|*.tmp;*.bak'는 "
                                                                                                                                                                                                                          '모든 '
                                                                                                                                                                                                                          '파일을 '
                                                                                                                                                                                                                          '비교하지만 '
                                                                                                                                                                                                                          '*.tmp '
                                                                                                                                                                                                                          '및 '
                                                                                                                                                                                                                          '*.bak '
                                                                                                                                                                                                                          '파일은 '
                                                                                                                                                                                                                          '완전히 '
                                                                                                                                                                                                                          '제외하여 '
                                                                                                                                                                                                                          '비교하지 '
                                                                                                                                                                                                                          '않습니다.',
        'Zoom In': '확대',
        'Zoom Out': '축소',
        '[Selected: %d / %d items, Left: %s, Right: %s]': '[선택됨: %d / %d 항목, 왼쪽: %s, 오른쪽: %s]',
        '[Warning: %d paths permission denied]': '[경고: %d개 경로의 접근 권한이 거부됨]',
        '← Copy Left': '← 왼쪽으로 복사',
        '→ Copy Right': '→ 오른쪽으로 복사',
        '≠ Conflict / Skip': '≠ 충돌/건너뜀',
        '✕ Delete': '✕ 삭제'},
 'ru': {'%d %s occurred.': 'Произошло %d %s.',
        '&About Editor': '&О редакторе',
        '&Deep Scan': '&Глубокое сканирование',
        '&Go to Line...': '&Перейти к строке...',
        '&License & Registration...': '&Лицензия и регистрация...',
        '&Line Numbers': '&Номера строк',
        '&Quick Search': '&Быстрый поиск',
        '&Reload / Revert': '&Перезагрузить / Откатить',
        '&Reset Zoom': '&Сбросить масштаб',
        '2x HD Upscale': '2x HD масштабирование',
        '= Equal': '= Одинаковые',
        'Activity Monitor': 'Мониторинг активности',
        'Actual Size': 'Реальный размер',
        'Add Watermark': 'Добавить водяной знак',
        'Administrator Privileges Required': 'Требуются права администратора',
        'All %d comparison items copied to clipboard.': 'Все %d элементов сравнения скопированы в буфер обмена.',
        'Angle:': 'Угол:',
        'Annotate': 'Аннотации',
        'Annotations & Mosaic': 'Аннотации и мозаика',
        'Annotations (%d)': 'Аннотации (%d)',
        'App Sandbox Notice: In the App Store edition, Full Disk Access is recommended to discover and clean application caches and remnants in Library.': 'Уведомление '
                                                                                                                                                           'App '
                                                                                                                                                           'Sandbox: '
                                                                                                                                                           'В '
                                                                                                                                                           'версии '
                                                                                                                                                           'App '
                                                                                                                                                           'Store '
                                                                                                                                                           'рекомендуется '
                                                                                                                                                           'полный '
                                                                                                                                                           'доступ '
                                                                                                                                                           'к '
                                                                                                                                                           'диску '
                                                                                                                                                           'для '
                                                                                                                                                           'очистки '
                                                                                                                                                           'кэшей '
                                                                                                                                                           'и '
                                                                                                                                                           'остатков '
                                                                                                                                                           'приложений '
                                                                                                                                                           'в '
                                                                                                                                                           'Library.',
        'App Sandbox Notice: In the App Store edition, Full Disk Access is required to discover and clean user caches, logs, and trash.': 'Уведомление '
                                                                                                                                          'App '
                                                                                                                                          'Sandbox: '
                                                                                                                                          'В '
                                                                                                                                          'версии '
                                                                                                                                          'App '
                                                                                                                                          'Store '
                                                                                                                                          'требуется '
                                                                                                                                          'полный '
                                                                                                                                          'доступ '
                                                                                                                                          'к '
                                                                                                                                          'диску '
                                                                                                                                          'для '
                                                                                                                                          'очистки '
                                                                                                                                          'кэшей, '
                                                                                                                                          'логов '
                                                                                                                                          'и '
                                                                                                                                          'корзины.',
        'Apply Crop': 'Применить кадрирование',
        'Apply Resize': 'Применить размер',
        'ApplyFileAttr': 'Применить атрибуты файла',
        'Arrow': 'Стрелка',
        'Aspect Ratio:': 'Соотношение сторон:',
        'Asymmetric (Left -> Right Mirror)': 'Асимметрично (Зеркало слева направо)',
        'Audit Banner': 'Баннер аудита',
        'B&W Document': 'Ч/Б документ',
        'Black & White Document': 'Черно-белый документ',
        'Bottom Right': 'Снизу справа',
        'Brush:': 'Кисть:',
        'CONFIDENTIAL / 机密文件': 'CONFIDENTIAL / Конфиденциально',
        'CancelFileOperation': 'Отменить файловую операцию',
        'Center': 'По центру',
        'ChangeFileAttr': 'Изменить атрибуты файла',
        'ChangePanelRoot': 'Сменить корневой каталог панели',
        'Choose Color': 'Выбрать цвет',
        'Choose Image...': 'Выбрать изображение...',
        'Clear': 'Очистить',
        'Close Locked Tab': 'Закрыть заблокированную вкладку',
        'Close the directory synchronization dialog': 'Закрыть окно синхронизации каталогов',
        'CmdLineInPath': 'Командная строка в текущем пути',
        'Color:': 'Цвет:',
        'Coming soon': 'Скоро появится',
        'Compare by Content (Diff Viewer)': 'Сравнить по содержимому (Просмотр различий)',
        'Compare by content': 'Сравнивать по содержимому',
        'Compare by file size only and ignore timestamps; ideal for FAT drives or files copied across timezones': 'Сравнивать '
                                                                                                                  'только '
                                                                                                                  'по '
                                                                                                                  'размеру, '
                                                                                                                  'игнорируя '
                                                                                                                  'время; '
                                                                                                                  'полезно '
                                                                                                                  'для '
                                                                                                                  'дисков '
                                                                                                                  'FAT '
                                                                                                                  'или '
                                                                                                                  'копирования '
                                                                                                                  'между '
                                                                                                                  'часовыми '
                                                                                                                  'поясами',
        'Compare subdirectories': 'Включать подкаталоги',
        'Comparing: %s (%d items)': 'Сравнение: %s (%d элементов)',
        'Confidential Stamp': 'Штамп «Конфиденциально»',
        'Configure Toolbar...': 'Настроить панель инструментов...',
        'Confirm overwrite of existing files': 'Подтверждать перезапись существующих файлов',
        'Confirm overwrite of existing files (%d will be overwritten)': 'Подтверждать перезапись существующих файлов '
                                                                        '(%d будет перезаписано)',
        'Conflict (same time, different content)': 'Конфликт (одинаковое время, разное содержимое)',
        'Connect without saving.\n\nEnter host details directly to establish a temporary connection.': 'Быстрое '
                                                                                                       'подключение '
                                                                                                       'без '
                                                                                                       'сохранения.\n'
                                                                                                       '\n'
                                                                                                       'Введите данные '
                                                                                                       'узла для '
                                                                                                       'временного '
                                                                                                       'подключения.',
        'Connection Manager.\n\nAdd, edit, delete and connect to saved FTP/SFTP/Samba connections.': 'Менеджер '
                                                                                                     'подключений.\n'
                                                                                                     '\n'
                                                                                                     'Управление '
                                                                                                     'сохраненными '
                                                                                                     'подключениями '
                                                                                                     'FTP/SFTP/Samba.',
        'Contrast Enhance': 'Повышение контраста',
        'Copy All to Clipboard': 'Копировать всё в буфер обмена',
        'Copy Left -> Right (%d %s)': 'Копировать слева направо (%d %s)',
        'Copy Left -> Right (->)': 'Копировать слева направо (->)',
        'Copy Right -> Left (%d %s)': 'Копировать справа налево (%d %s)',
        'Copy Right -> Left (<-)': 'Копировать справа налево (<-)',
        'Copy Selected to Clipboard': 'Копировать выделенное в буфер обмена',
        'Crop': 'Кадрировать',
        'Crop & Transform': 'Кадрирование и трансформация',
        'Current color': 'Текущий цвет',
        'Custom Size': 'Свой размер',
        'Custom color': 'Выбрать цвет',
        'DO NOT COPY / 严禁复制': 'DO NOT COPY / Копирование запрещено',
        'Default Directions': 'Восстановить направления по умолчанию',
        'Delete Selected': 'Удалить выбранное',
        'Delete from Left (%d %s)': 'Удалить слева (%d %s)',
        'Delete from Right (%d %s)': 'Удалить справа (%d %s)',
        'Delete on Both': 'Удалить с обеих сторон',
        'Delete on Both (%d %s)': 'Удалить с обеих сторон (%d %s)',
        'Delete on Both (X-X)': 'Удалить с обеих сторон (X-X)',
        'Delete on Left (-X)': 'Удалить только слева (-X)',
        'Delete on Right (X-)': 'Удалить только справа (X-)',
        'Different (date ignored)': 'Различаются (дата проигнорирована)',
        'Dir/File Conflict Warning': 'Предупреждение о конфликте каталога и файла',
        'Direction': 'Направление',
        'Directory History.\n\nShortcut: Alt+Down': 'История каталогов.\n\nAlt+Вниз',
        'Do you really want to close all tabs?': 'Действительно закрыть все вкладки?',
        'Double-click to change sync action': 'Дважды щелкните, чтобы изменить действие синхронизации',
        'Double-click to edit': 'Дважды щелкните для редактирования',
        'Duplicates': 'С обеих сторон',
        'Elevated Operation': 'Операция с повышением привилегий',
        'Enter text to filter the current panel.\n\nType letters to quickly jump to matching files.': 'Введите текст '
                                                                                                      'для фильтрации '
                                                                                                      'панели.\n'
                                                                                                      '\n'
                                                                                                      'Набирайте буквы '
                                                                                                      'для быстрого '
                                                                                                      'перехода к '
                                                                                                      'файлам.',
        'Enter watermark text...': 'Введите текст водяного знака...',
        'Equal': 'Одинаковый',
        'Equal to Opposite Panel Path.\n\nShortcut: Ctrl+=': 'Уравнять путь с противоположной панелью.\n\nCtrl+=',
        'Error loading image': 'Ошибка при загрузке изображения',
        "Execute system commands directly.\n\nUse 'cd' to quickly change the panel's directory.\nUse UP/DOWN arrows for command history.": 'Прямое '
                                                                                                                                           'выполнение '
                                                                                                                                           'команд.\n'
                                                                                                                                           '\n'
                                                                                                                                           "'cd' "
                                                                                                                                           'для '
                                                                                                                                           'быстрой '
                                                                                                                                           'смены '
                                                                                                                                           'каталога.\n'
                                                                                                                                           'Стрелки '
                                                                                                                                           'вверх/вниз '
                                                                                                                                           'для '
                                                                                                                                           'истории.',
        'Existing:': 'Существующий:',
        'Export / Copy': 'Экспорт / Копирование',
        'Export Comparison to CSV': 'Экспорт сравнения в CSV',
        'Export to CSV...': 'Экспорт в CSV...',
        'Exported %d items successfully to:\n%s': 'Успешно экспортировано %d элементов в:\n%s',
        'FOR AUDIT ONLY / 仅供审核使用': 'FOR AUDIT ONLY / Только для аудита',
        'File Details': 'Свойства файла',
        'Files found: %d  (Equal: %d, → Right: %d, ← Left: %d, Delete Right: %d, Delete Left: %d, Delete Both: %d, Conflict/Skip: %d)': 'Найдено '
                                                                                                                                        'файлов: '
                                                                                                                                        '%d  '
                                                                                                                                        '(Одинаковые: '
                                                                                                                                        '%d, '
                                                                                                                                        '→ '
                                                                                                                                        'Вправо: '
                                                                                                                                        '%d, '
                                                                                                                                        '← '
                                                                                                                                        'Влево: '
                                                                                                                                        '%d, '
                                                                                                                                        'Удалить '
                                                                                                                                        'справа: '
                                                                                                                                        '%d, '
                                                                                                                                        'Удалить '
                                                                                                                                        'слева: '
                                                                                                                                        '%d, '
                                                                                                                                        'Удалить '
                                                                                                                                        'с '
                                                                                                                                        'обеих: '
                                                                                                                                        '%d, '
                                                                                                                                        'Конфликт/Пропуск: '
                                                                                                                                        '%d)',
        'Filter': 'Фильтр',
        'Filter failed: %s': 'Сбой применения фильтра: %s',
        'Filter:': 'Фильтр:',
        'Fit to Window': 'По размеру окна',
        'Flip H': 'Отразить по горизонтали',
        'Flip Horizontal': 'Отразить по горизонтали',
        'Flip V': 'Отразить по вертикали',
        'Flip Vertical': 'Отразить по вертикали',
        'Font:': 'Шрифт:',
        'Free Drag': 'Свободное перемещение',
        'Freeform': 'Произвольный размер',
        'Freehand': 'Кисть',
        'Full Disk Access Required': 'Требуется полный доступ к диску',
        'Full Disk Access is Required for System Cleaner': 'Для очистки системы требуется полный доступ к диску',
        'Go to Home Directory.': 'Перейти в домашний каталог.',
        "Go to Parent Directory.\n\nShortcut: Backspace\nOr double-click '..' at the top of the file list.": 'Перейти '
                                                                                                             'в '
                                                                                                             'родительский '
                                                                                                             'каталог.\n'
                                                                                                             '\n'
                                                                                                             'Backspace '
                                                                                                             'или '
                                                                                                             'двойной '
                                                                                                             'клик на '
                                                                                                             "'..' "
                                                                                                             'вверху '
                                                                                                             'списка.',
        'Go to Root Directory.\n\nShortcut: Ctrl+\\': 'Перейти в корневой каталог.\n\nCtrl+\\',
        'Grant Access in Settings…': 'Разрешить в Системных настройках…',
        'H:': 'В:',
        'Heal': 'Ретушь',
        'Ignore date': 'Игнорировать дату изменения',
        "Image '%s' has unsaved changes.\nDo you want to save before closing?": 'Изображение «%s» содержит '
                                                                                'несохранённые изменения.\n'
                                                                                'Сохранить перед закрытием?',
        'Image Editor': 'Редактор изображений',
        'Image Watermark': 'Графический знак',
        'Images (*.png *.jpg *.jpeg *.bmp *.svg)': 'Файлы изображений (*.png *.jpg *.jpeg *.bmp *.svg)',
        'Immediately cancel the ongoing directory comparison or file synchronization': 'Немедленно прервать текущее '
                                                                                       'сравнение каталогов или '
                                                                                       'процесс синхронизации',
        'In the Mac App Store edition, macOS App Sandbox prevents scanning user caches, logs, and trash without Full Disk Access.\n\nWould you like to open System Settings to grant access now?': 'В '
                                                                                                                                                                                                   'версии '
                                                                                                                                                                                                   'Mac '
                                                                                                                                                                                                   'App '
                                                                                                                                                                                                   'Store '
                                                                                                                                                                                                   'песочница '
                                                                                                                                                                                                   'macOS '
                                                                                                                                                                                                   'блокирует '
                                                                                                                                                                                                   'сканирование '
                                                                                                                                                                                                   'без '
                                                                                                                                                                                                   'полного '
                                                                                                                                                                                                   'доступа '
                                                                                                                                                                                                   'к '
                                                                                                                                                                                                   'диску.\n'
                                                                                                                                                                                                   '\n'
                                                                                                                                                                                                   'Открыть '
                                                                                                                                                                                                   'Системные '
                                                                                                                                                                                                   'настройки '
                                                                                                                                                                                                   'сейчас?',
        'Intensity:': 'Интенсивность:',
        'Invert Selection': 'Инвертировать выделение',
        'Left Date': 'Дата слева',
        'Left Size': 'Размер слева',
        'Left directory does not exist:\n%s': 'Левый каталог не существует:\n%s',
        'Left is newer': 'Слева новее',
        'Left missing': 'Отсутствует слева (только справа)',
        'Left:': 'Слева:',
        'Limit comparison only to the files and folders selected in the main panel': 'Сравнивать только файлы и папки, '
                                                                                     'выбранные в главной панели',
        'Limit comparison only to the files and folders selected in the main panel (disabled because no files were selected in the panel)': 'Сравнивать '
                                                                                                                                            'только '
                                                                                                                                            'файлы '
                                                                                                                                            'и '
                                                                                                                                            'папки, '
                                                                                                                                            'выбранные '
                                                                                                                                            'в '
                                                                                                                                            'главной '
                                                                                                                                            'панели '
                                                                                                                                            '(отключено, '
                                                                                                                                            'так '
                                                                                                                                            'как '
                                                                                                                                            'файлы '
                                                                                                                                            'не '
                                                                                                                                            'выбраны)',
        'Manual Brush': 'Ручная кисть',
        'More toolbar actions': 'Другие действия панели',
        'Mosaic': 'Мозаика',
        'New:': 'Новый:',
        'No operational directions were selected.': 'Направления синхронизации не выбраны.',
        'Nothing to Synchronize': 'Нет различий (синхронизация не требуется)',
        'One or more operations replace a directory with a file or a file with a directory.\nExisting target items will be replaced. Do you want to continue?': 'Одна '
                                                                                                                                                                'или '
                                                                                                                                                                'несколько '
                                                                                                                                                                'операций '
                                                                                                                                                                'заменяют '
                                                                                                                                                                'каталог '
                                                                                                                                                                'файлом '
                                                                                                                                                                'или '
                                                                                                                                                                'файл '
                                                                                                                                                                'каталогом.\n'
                                                                                                                                                                'Существующие '
                                                                                                                                                                'целевые '
                                                                                                                                                                'элементы '
                                                                                                                                                                'будут '
                                                                                                                                                                'заменены. '
                                                                                                                                                                'Продолжить?',
        'Only selected': 'Только выбранные',
        'Only selected (%d)': 'Только выбранные (%d)',
        'Opacity:': 'Непрозрачность:',
        'Open System Settings': 'Открыть Системные настройки',
        'Open macOS Activity Monitor for system process management': 'Открыть Мониторинг системы macOS для управления '
                                                                     'процессами',
        'Open pre-flight dialog to preview and execute the file copy and delete operations': 'Открыть окно '
                                                                                             'подтверждения для '
                                                                                             'проверки и выполнения '
                                                                                             'операций копирования и '
                                                                                             'удаления',
        'Operation stopped.': 'Операция остановлена.',
        'Overwrite': 'Перезаписать',
        'Paths': 'Пути',
        'Perform byte-by-byte content comparison; slower, but catches differing files even if dates match': 'Побайтовое '
                                                                                                            'сравнение '
                                                                                                            'содержимого; '
                                                                                                            'медленнее, '
                                                                                                            'но '
                                                                                                            'находит '
                                                                                                            'различия, '
                                                                                                            'даже если '
                                                                                                            'даты '
                                                                                                            'совпадают',
        'Permission Denied': 'Доступ запрещен',
        'Placement:': 'Расположение:',
        'Portrait Beautify': 'Ретушь портрета',
        'Presets:': 'Предустановки:',
        "Press '/' to activate command mode.": "Нажмите '/' для перехода в командную строку.",
        'Proportional': 'Пропорционально',
        'Re-check': 'Проверить снова',
        "Ready. Click 'Compare' to inspect directories.": 'Готово. Нажмите «Сравнить» для анализа каталогов.',
        'Rectangle': 'Прямоугольник',
        'Recursively dive into all subdirectories to compare files across every nested level': 'Рекурсивно сканировать '
                                                                                               'все подкаталоги и '
                                                                                               'сравнивать файлы на '
                                                                                               'всех уровнях '
                                                                                               'вложенности',
        'Redo': 'Повторить',
        'Removal Tools:': 'Инструменты удаления:',
        'Remove Watermark': 'Удалить водяной знак',
        'Reset': 'Сброс',
        'Resize Image': 'Изменить размер',
        'Reveal Left in Finder': 'Показать слева в Finder',
        'Reveal Right in Finder': 'Показать справа в Finder',
        'Reverse Directions': 'Инвертировать направления синхронизации',
        'Right Date': 'Дата справа',
        'Right Size': 'Размер справа',
        'Right directory does not exist:\n%s': 'Правый каталог не существует:\n%s',
        'Right is newer': 'Справа новее',
        'Right is newer (skipped in asymmetric)': 'Справа новее (пропущено в асимметричном режиме)',
        'Right missing': 'Отсутствует справа (только слева)',
        'Right:': 'Справа:',
        'Rotate Left': 'Повернуть влево',
        'Rotate Right': 'Повернуть вправо',
        'Run as Administrator': 'Запустить от имени администратора',
        'SAMPLE / 示例水印': 'SAMPLE / Образец',
        'Save As': 'Сохранить как',
        'Save Image As': 'Сохранить изображение как...',
        'SaveFilePosition': 'Сохранить позицию в файле',
        'Scale:': 'Масштаб:',
        'Scan Anyway': 'Всё равно сканировать',
        'Scan both directories and list all differences between them': 'Просканировать оба каталога и вывести список '
                                                                       'всех различий',
        'Select Area': 'Выбрать область',
        'Select Left Directory': 'Выбрать левый каталог',
        'Select Right Directory': 'Выбрать правый каталог',
        'Select the source directory on the left': 'Выбрать исходный каталог слева',
        'Select the target directory on the right': 'Выбрать целевой каталог справа',
        'Selection': 'Выделение',
        'SendByEmail': 'Отправить по электронной почте',
        'SetLocale': 'Установить язык интерфейса',
        'SetRelativePath': 'Установить относительный путь',
        'Show Left in File Manager': 'Показать слева в файловом менеджере',
        'Show Right in File Manager': 'Показать справа в файловом менеджере',
        'Show files marked for deletion on either or both sides': 'Показать файлы, помеченные для удаления на одной '
                                                                  'или обеих сторонах',
        'Show files that are completely identical on both sides': 'Показать файлы, которые полностью совпадают с обеих '
                                                                  'сторон',
        'Show files that exist on both sides, whether identical or different': 'Показать файлы, присутствующие с обеих '
                                                                               'сторон (независимо от различий)',
        'Show files that need to be copied or updated from Left to Right': 'Показать файлы, которые нужно скопировать '
                                                                           'или обновить слева направо',
        'Show files that need to be copied or updated from Right to Left': 'Показать файлы, которые нужно скопировать '
                                                                           'или обновить справа налево',
        'Show items with conflicts (like file vs directory) or manually skipped entries': 'Показать конфликтующие '
                                                                                          'элементы (например, файл и '
                                                                                          'папка) или пропущенные '
                                                                                          'вручную файлы',
        'Show orphan files that exist on one side only': 'Показать одиночные файлы, существующие только на одной '
                                                         'стороне',
        'Show:': 'Показать:',
        'ShowContextMenu': 'Показать контекстное меню',
        'Single Mark': 'Одиночный знак',
        'Singles': 'Только с одной стороны',
        'Size:': 'Размер:',
        'Skip / Do Nothing (--)': 'Пропустить / Ничего не делать (--)',
        'Skipped / Conflicts: %d items (will not be synchronized)': 'Пропущено / Конфликты: %d элементов (не будут '
                                                                    'синхронизированы)',
        'Smart Box': 'Умная рамка',
        'Soft Enhance': 'Мягкое улучшение',
        'Source:': 'Источник:',
        'Start Synchronization': 'Начать синхронизацию',
        'Straighten:': 'Выравнивание:',
        'Strict mirror from Left to Right: right-only files will be deleted, and newer right files will not overwrite left': 'Строгое '
                                                                                                                             'зеркалирование '
                                                                                                                             'слева '
                                                                                                                             'направо: '
                                                                                                                             'файлы '
                                                                                                                             'только '
                                                                                                                             'справа '
                                                                                                                             'будут '
                                                                                                                             'удалены, '
                                                                                                                             'а '
                                                                                                                             'более '
                                                                                                                             'новые '
                                                                                                                             'файлы '
                                                                                                                             'справа '
                                                                                                                             'не '
                                                                                                                             'перезапишут '
                                                                                                                             'левые',
        'Swap Left and Right directories and re-compare': 'Поменять местами каталоги и сразу повторить сравнение',
        'Synchronize Directories': 'Синхронизация каталогов',
        'Synchronized %d %s successfully.': 'Успешно синхронизировано %d %s.',
        'Synchronizing: %s': 'Синхронизация: %s',
        'System status monitor hidden. Re-enable via View menu or toolbar right-click.': 'Монитор системы скрыт. '
                                                                                         'Включите в меню «Вид» или по '
                                                                                         'правому клику.',
        "Tab '%s' is locked. Do you really want to close it?": "Вкладка '%s' заблокирована. Действительно закрыть её?",
        'Target file already exists. Overwrite?': 'Целевой файл уже существует. Перезаписать?',
        'Target:': 'Цель:',
        'Text': 'Текст',
        'Text Watermark': 'Текстовый знак',
        'Tiled': 'Плитка',
        'Tiled Anti-Copy': 'Защита от копирования (плиткой)',
        'Top Left': 'Сверху слева',
        'Touch-up / Healing': 'Ретушь и восстановление',
        'Type:': 'Тип:',
        'Undo': 'Отменить',
        'View Left File': 'Просмотреть левый файл',
        'View Right File': 'Просмотреть правый файл',
        'View in Activity Monitor…': 'Показать в Мониторинге системы…',
        'W:': 'Ш:',
        'Watermark': 'Водяной знак',
        'Width:': 'Толщина:',
        'Wildcard filter, e.g. *.py;*.txt or *.txt | temp*;*.bak': 'Маска фильтра, например *.py;*.txt или *.txt | '
                                                                   'temp*;*.bak',
        'Wildcard filter, e.g. *.py;*.txt to include, or *.txt | temp*;*.bak to exclude patterns': 'Маска файлов '
                                                                                                   '(*.py;*.txt); '
                                                                                                   "символ '|' "
                                                                                                   'позволяет '
                                                                                                   'исключать шаблоны '
                                                                                                   '(*.* | '
                                                                                                   '*.bak;*.tmp)',
        "Wildcard filter: patterns before '|' are included, and patterns after '|' are excluded from comparison. For example, '*.*|*.tmp;*.bak' compares all files while completely skipping any *.tmp and *.bak files.": 'Маска '
                                                                                                                                                                                                                          'фильтра: '
                                                                                                                                                                                                                          'шаблоны '
                                                                                                                                                                                                                          'до '
                                                                                                                                                                                                                          "'|' "
                                                                                                                                                                                                                          'включаются, '
                                                                                                                                                                                                                          'а '
                                                                                                                                                                                                                          'шаблоны '
                                                                                                                                                                                                                          'после '
                                                                                                                                                                                                                          "'|' "
                                                                                                                                                                                                                          'исключаются '
                                                                                                                                                                                                                          'из '
                                                                                                                                                                                                                          'сравнения. '
                                                                                                                                                                                                                          'Например, '
                                                                                                                                                                                                                          "'*.*|*.tmp;*.bak' "
                                                                                                                                                                                                                          'сравнивает '
                                                                                                                                                                                                                          'все '
                                                                                                                                                                                                                          'файлы, '
                                                                                                                                                                                                                          'полностью '
                                                                                                                                                                                                                          'исключая '
                                                                                                                                                                                                                          'из '
                                                                                                                                                                                                                          'проверки '
                                                                                                                                                                                                                          'любые '
                                                                                                                                                                                                                          'файлы '
                                                                                                                                                                                                                          '*.tmp '
                                                                                                                                                                                                                          'и '
                                                                                                                                                                                                                          '*.bak.',
        'Zoom In': 'Увеличить',
        'Zoom Out': 'Уменьшить',
        '[Selected: %d / %d items, Left: %s, Right: %s]': '[Выделено: %d / %d элементов, Слева: %s, Справа: %s]',
        '[Warning: %d paths permission denied]': '[Предупреждение: отказано в доступе к %d путям]',
        'file': 'файл(ов)',
        'item': 'элемент(ов)',
        'will be overwritten': 'будет перезаписан',
        '← Copy Left': '← Копировать влево',
        '→ Copy Right': '→ Копировать вправо',
        '≠ Conflict / Skip': '≠ Конфликт/Пропуск',
        '⚠ Full Disk Access not granted. Some folders may be inaccessible. Go to Tools → Grant Filesystem Access… to fix this.': '⚠ '
                                                                                                                                 'Полный '
                                                                                                                                 'доступ '
                                                                                                                                 'к '
                                                                                                                                 'диску '
                                                                                                                                 'не '
                                                                                                                                 'предоставлен. '
                                                                                                                                 'Перейдите '
                                                                                                                                 'в '
                                                                                                                                 'меню '
                                                                                                                                 '«Инструменты» '
                                                                                                                                 '→ '
                                                                                                                                 '«Предоставить '
                                                                                                                                 'доступ '
                                                                                                                                 'к '
                                                                                                                                 'файловой '
                                                                                                                                 'системе…».',
        '✕ Delete': '✕ Удалить'},
 'zh_CN': {'%d %s occurred.': '发生 %d 次%s。',
           '= Equal': '= 完全相同',
           'Activate Tab By Index 1': '切换到标签页 1',
           'Activate Tab By Index 2': '切换到标签页 2',
           'Activate Tab By Index 3': '切换到标签页 3',
           'Activate Tab By Index 4': '切换到标签页 4',
           'Activate Tab By Index 5': '切换到标签页 5',
           'Activate Tab By Index 6': '切换到标签页 6',
           'Activate Tab By Index 7': '切换到标签页 7',
           'Activate Tab By Index 8': '切换到标签页 8',
           'Activate Tab By Index 9': '切换到标签页 9',
           'Activity Monitor': '活动监视器',
           'Add Current Directory to Hotlist': '添加当前目录到路径收藏夹',
           'Add to Directory Hotlist': '添加到路径收藏夹',
           'All %d comparison items copied to clipboard.': '已将全部 %d 个比较项复制到剪贴板。',
           'App Sandbox Notice: In the App Store edition, Full Disk Access is recommended to discover and clean application caches and remnants in Library.': 'App '
                                                                                                                                                              'Sandbox '
                                                                                                                                                              '提示：在 '
                                                                                                                                                              'App '
                                                                                                                                                              'Store '
                                                                                                                                                              '版本中，建议开启完全磁盘访问权限以发现并清理“资源库”中的应用程序缓存及残留文件。',
           'App Sandbox Notice: In the App Store edition, Full Disk Access is required to discover and clean user caches, logs, and trash.': 'App '
                                                                                                                                             'Sandbox '
                                                                                                                                             '提示：在 '
                                                                                                                                             'App '
                                                                                                                                             'Store '
                                                                                                                                             '版本中，需要完全磁盘访问权限才能发现并清理用户缓存、日志与废纸篓。',
           'Apply shell command to file': '对文件执行 Shell 命令',
           'Asymmetric (Left -> Right Mirror)': '单向镜像 (左侧 -> 右侧)',
           'Bridge Unavailable': '特权服务桥接不可用',
           'Browse network shares': '浏览网络共享',
           'Buttons bar configuration': '按钮栏配置',
           'Calculate Space': '计算占用空间',
           'Classic': '经典风格',
           'Close Locked Tab': '关闭锁定的标签页',
           'Close the directory synchronization dialog': '关闭目录同步窗口',
           'Compare by Content (Diff Viewer)': '按内容对比差异 (文件对比器)',
           'Compare by content': '按文件内容比较',
           'Compare by file size only and ignore timestamps; ideal for FAT drives or files copied across timezones': '不看修改时间，两边文件大小一样就视为完全相同；适合跨时区拷贝或时间错乱的情况',
           'Compare subdirectories': '包含子目录',
           'Comparing: %s (%d items)': '正在比较: %s (%d 项)',
           'Config Directory Hot List': '配置常用路径收藏夹',
           'Configure AI Provider': '配置 AI 服务商',
           'Configure Directory Hotlist': '配置路径收藏夹',
           'Configure Toolbar...': '配置工具栏...',
           'Confirm overwrite of existing files': '覆盖现有文件前确认',
           'Confirm overwrite of existing files (%d will be overwritten)': '覆盖现有文件前确认 (将覆盖 %d 个文件)',
           'Conflict (same time, different content)': '冲突 (时间相同，内容不同)',
           'Connect to Google Drive': '连接至 Google 云端硬盘',
           'Connect without saving.\n\nEnter host details directly to establish a temporary connection.': '免保存快速连接。\n'
                                                                                                          '\n'
                                                                                                          '直接输入主机信息建立临时连接。',
           'Connection Manager.\n\nAdd, edit, delete and connect to saved FTP/SFTP/Samba connections.': '连接管理器。\n'
                                                                                                        '\n'
                                                                                                        '添加、编辑、删除并连接已保存的 '
                                                                                                        'FTP/SFTP/Samba '
                                                                                                        '连接。',
           'Context Menu': '右键上下文菜单',
           'Copy All to Clipboard': '复制全部到剪贴板',
           'Copy Left -> Right (%d %s)': '从左复制到右 (%d %s)',
           'Copy Left -> Right (->)': '从左复制到右 (->)',
           'Copy Left To Right': '从左侧复制到右侧',
           'Copy Right -> Left (%d %s)': '从右复制到左 (%d %s)',
           'Copy Right -> Left (<-)': '从右复制到左 (<-)',
           'Copy Right To Left': '从右侧复制到左侧',
           'Copy Same Panel': '在同侧面板内复制',
           'Copy Selected to Clipboard': '复制选中项到剪贴板',
           'Copy marked names': '复制已选中文件名称',
           'Count Directory Content': '统计目录内项目数量',
           'Custom columns configuration': '自定义列配置',
           'Dark': '深色模式',
           'Default Directions': '恢复默认同步方向',
           'Delete from Left (%d %s)': '从左侧删除 (%d %s)',
           'Delete from Right (%d %s)': '从右侧删除 (%d %s)',
           'Delete on Both': '两侧均删除',
           'Delete on Both (%d %s)': '两侧均删除 (%d %s)',
           'Delete on Both (X-X)': '两侧均删除 (X-X)',
           'Delete on Left (-X)': '仅删除左侧 (-X)',
           'Delete on Right (X-)': '仅删除右侧 (X-)',
           'Different (date ignored)': '内容不同 (已忽略时间)',
           'Dir/File Conflict Warning': '目录/文件冲突警告',
           'Direction': '同步方向',
           'Directory History.\n\nShortcut: Alt+Down': '目录历史记录。\n\n快捷键: Alt+Down',
           'Directory Hotlist': '路径收藏夹',
           'Directory Hotlist (reorder by drag & drop)': '路径收藏夹 (通过拖拽重新排序)',
           'Disconnect Google Drive': '断开 Google 云端硬盘连接',
           'Disconnect from Google Drive': '断开 Google 云端硬盘',
           'Do you really want to close all tabs?': '确定要关闭所有标签页吗？',
           'Double-click to change sync action': '双击改变同步行为',
           'Duplicates': '两侧共有',
           'Enter text to filter the current panel.\n\nType letters to quickly jump to matching files.': '输入文本以过滤当前面板。\n'
                                                                                                         '\n'
                                                                                                         '键入字符可快速跳转至匹配文件。',
           'Equal': '完全相同',
           'Equal to Opposite Panel Path.\n\nShortcut: Ctrl+=': '与对侧面板路径相同。\n\n快捷键: Ctrl+=',
           "Execute system commands directly.\n\nUse 'cd' to quickly change the panel's directory.\nUse UP/DOWN arrows for command history.": '直接执行系统命令。\n'
                                                                                                                                              '\n'
                                                                                                                                              '使用 '
                                                                                                                                              "'cd' "
                                                                                                                                              '可快速更改面板目录。\n'
                                                                                                                                              '按上下方向键浏览命令历史。',
           'Existing:': '已存在:',
           'Export / Copy': '导出 / 复制',
           'Export Comparison to CSV': '导出比较结果为 CSV',
           'Export to CSV...': '导出为 CSV...',
           'Exported %d items successfully to:\n%s': '已成功导出 %d 项至:\n%s',
           'File Details': '文件详情',
           'Files found: %d  (Equal: %d, → Right: %d, ← Left: %d, Delete Right: %d, Delete Left: %d, Delete Both: %d, Conflict/Skip: %d)': '找到文件: '
                                                                                                                                           '%d  '
                                                                                                                                           '(相同: '
                                                                                                                                           '%d, '
                                                                                                                                           '→ '
                                                                                                                                           '复制到右侧: '
                                                                                                                                           '%d, '
                                                                                                                                           '← '
                                                                                                                                           '复制到左侧: '
                                                                                                                                           '%d, '
                                                                                                                                           '删除右侧: '
                                                                                                                                           '%d, '
                                                                                                                                           '删除左侧: '
                                                                                                                                           '%d, '
                                                                                                                                           '两侧均删除: '
                                                                                                                                           '%d, '
                                                                                                                                           '冲突/跳过: '
                                                                                                                                           '%d)',
           'Filter': '筛选',
           'Filter:': '过滤:',
           'First Difference': '首处差异',
           'Full Disk Access Required': '需要完全磁盘访问权限',
           'Full Disk Access is Required for System Cleaner': '系统清理功能需要完全磁盘访问权限',
           'Go to Home Directory.': '转到主目录。',
           "Go to Parent Directory.\n\nShortcut: Backspace\nOr double-click '..' at the top of the file list.": '返回上级目录。\n'
                                                                                                                '\n'
                                                                                                                '快捷键: '
                                                                                                                'Backspace\n'
                                                                                                                '或双击文件列表顶部的 '
                                                                                                                "'..'。",
           'Go to Root Directory.\n\nShortcut: Ctrl+\\': '转到根目录。\n\n快捷键: Ctrl+\\',
           'GotoNextFile': '跳转至下一个文件',
           'GotoPrevFile': '跳转至上一个文件',
           'Grant Access in Settings…': '前往系统设置授权…',
           'Horizontal File Panels': '水平排列双面板',
           'Hotkey configuration': '快捷键配置',
           'Ignore date': '忽略修改时间',
           'Immediately cancel the ongoing directory comparison or file synchronization': '立刻叫停当前正在进行的对比扫描或同步传输',
           'In the Mac App Store edition, macOS App Sandbox prevents scanning user caches, logs, and trash without Full Disk Access.\n\nWould you like to open System Settings to grant access now?': '在 '
                                                                                                                                                                                                      'Mac '
                                                                                                                                                                                                      'App '
                                                                                                                                                                                                      'Store '
                                                                                                                                                                                                      '版本中，macOS '
                                                                                                                                                                                                      'App '
                                                                                                                                                                                                      'Sandbox '
                                                                                                                                                                                                      '在缺少完全磁盘访问权限时无法扫描用户缓存、日志与废纸篓。\n'
                                                                                                                                                                                                      '\n'
                                                                                                                                                                                                      '是否立即打开“系统设置”授予访问权限？',
           'InsertFileEntry': '插入新文件条目',
           'Install DSX Plugin': '安装 DSX 搜索插件',
           'Install DSX plugin': '安装 DSX 搜索插件',
           'InstallDSXPlugin': '安装 DSX 搜索插件',
           'Invert Selection': '反选',
           'Keyboard reference': '键盘快捷键速查表',
           'Keyboard shortcuts help': '键盘快捷键帮助',
           'Last Difference': '末处差异',
           'Left Date': '左侧时间',
           'Left Size': '左侧大小',
           'Left directory does not exist:\n%s': '左侧目录不存在:\n%s',
           'Left is newer': '左侧较新',
           'Left missing': '仅右侧存在',
           'Left:': '左侧:',
           'Light': '浅色模式',
           'Limit comparison only to the files and folders selected in the main panel': '只比对主面板中当前选中的文件和文件夹，不用扫整盘',
           'Limit comparison only to the files and folders selected in the main panel (disabled because no files were selected in the panel)': '只比对主面板中当前选中的文件和文件夹（当前面板未选中任何文件，已禁用）',
           'Load saved tab': '加载已保存标签页',
           'LoggingSetup': '日志记录设置',
           'Make Directory': '新建目录',
           'Mark Current Extension': '选中相同扩展名文件',
           'Mark all with same extension': '选中所有相同扩展名文件',
           'Mark all with same name': '选中所有同名文件',
           'MarkExtension check': '按扩展名勾选',
           'MarkExtension uncheck': '按扩展名取消勾选',
           'MarkMarkAll minus': '反向选择所有文件',
           'MarkMarkAll plus': '选择所有文件',
           'Mole Bridge Unavailable': '特权服务桥接不可用',
           'More toolbar actions': '更多工具栏操作',
           'New Search Clear Filters': '新搜索并清除筛选条件',
           'New:': '新文件:',
           'Next Difference': '下一处差异',
           'No operational directions were selected.': '未选择任何同步操作方向。',
           'No sorting': '不排序',
           'Nothing to Synchronize': '两边无差异，无需同步',
           'One or more operations replace a directory with a file or a file with a directory.\nExisting target items will be replaced. Do you want to continue?': '一项或多项操作将用文件替换目录或用目录替换文件。\n'
                                                                                                                                                                   '目标位置的现有项将被替换。是否继续？',
           'Only selected': '仅选定项',
           'Only selected (%d)': '仅选定项 (%d)',
           'Open System Settings': '打开系统设置',
           'Open macOS Activity Monitor for system process management': '打开 macOS 活动监视器进行系统进程管理',
           'Open pre-flight dialog to preview and execute the file copy and delete operations': '打开同步执行窗口，最后确认并执行选定的复制和删除操作',
           'Open with associated program': '使用系统关联程序打开',
           'Operation stopped.': '操作已停止。',
           'Pack files into archive': '将选定文件打包为压缩包',
           'Paths': '路径',
           'Perform byte-by-byte content comparison; slower, but catches differing files even if dates match': '逐字节比对文件内容；速度稍慢，但就算修改时间完全一样也能找出内容差异',
           "Press '/' to activate command mode.": "按 '/' 激活命令模式。",
           'Previous Difference': '上一处差异',
           'Re-check': '重新检查',
           "Ready. Click 'Compare' to inspect directories.": '就绪。点击“比较”开始比对两边目录。',
           'Recursively dive into all subdirectories to compare files across every nested level': '深入递归对比所有子目录，连同深层嵌套的文件一并检查',
           'Refresh network connections': '刷新网络连接',
           'Reveal Left in Finder': '在访达中显示左侧项',
           'Reveal Right in Finder': '在访达中显示右侧项',
           'Reverse Directions': '反转同步方向',
           'Right Date': '右侧时间',
           'Right Size': '右侧大小',
           'Right directory does not exist:\n%s': '右侧目录不存在:\n%s',
           'Right is newer': '右侧较新',
           'Right is newer (skipped in asymmetric)': '右侧较新 (单向镜像模式下跳过)',
           'Right missing': '仅左侧存在',
           'Right:': '右侧:',
           'SaveFilePosition': '保存光标位置',
           'Scan Anyway': '仍然扫描',
           'Scan both directories and list all differences between them': '开始全面扫描比对两边目录，找出所有差异文件',
           'Script manager': '脚本管理器',
           'Select Left Directory': '选择左侧目录',
           'Select Right Directory': '选择右侧目录',
           'Select the source directory on the left': '选择左侧目录作为比对源',
           'Select the target directory on the right': '选择右侧目录作为比对目标',
           'Selection': '选择',
           'Semantic Filter': '语义智能筛选',
           'SendByEmail': '通过电子邮件发送',
           'SetBookmarks': '设置书签',
           'SetLocale': '设置界面语言',
           'SetRelativePath': '设置相对路径',
           'Show As Binary': '以二进制模式显示',
           'Show As Book': '以电子书模式显示',
           'Show As Decimal': '以十进制模式显示',
           'Show As Hexadecimal': '以十六进制模式显示',
           'Show As Text': '以纯文本模式显示',
           'Show Caret': '显示光标',
           'Show Check Boxes': '显示复选框',
           'Show Code': '以代码高亮模式显示',
           'Show Context Menu': '显示右键上下文菜单',
           'Show Custom Fields Dialog': '显示自定义列对话框',
           'Show Differences': '显示差异',
           'Show Extended View': '显示扩展视图',
           'Show Graphics': '以图片/图形模式显示',
           'Show Left in File Manager': '在文件管理器中显示左侧项',
           'Show Message': '显示消息提示',
           'Show Mouse Message': '显示鼠标操作提示',
           'Show Office': '以 Office 文档模式显示',
           'Show Progress Bar': '显示进度条',
           'Show Right in File Manager': '在文件管理器中显示右侧项',
           'Show Tab Bar': '显示标签栏',
           'Show files marked for deletion on either or both sides': '显示两边待删除的孤立文件或标记清理项',
           'Show files that are completely identical on both sides': '显示两边完全一样、无需任何同步操作的文件',
           'Show files that exist on both sides, whether identical or different': '显示两边同时存在的文件（不管内容一不一样）',
           'Show files that need to be copied or updated from Left to Right': '显示需要从左边复制或覆盖到右边的文件',
           'Show files that need to be copied or updated from Right to Left': '显示需要从右边复制或覆盖到左边的文件',
           'Show items with conflicts (like file vs directory) or manually skipped entries': '显示有冲突的项（比如一边是文件一边是文件夹）或被手动跳过不处理的文件',
           'Show orphan files that exist on one side only': '显示孤立文件：那些只在左边或者只在右边单独存在的文件',
           'Show:': '显示:',
           'ShowCheckBoxes': '显示复选框',
           'ShowContextMenu': '显示右键上下文菜单',
           'ShowCustomFieldsDialog': '显示自定义列对话框',
           'ShowDifferences': '显示差异',
           'ShowExtendedView': '显示扩展视图',
           'ShowMessage': '显示消息提示',
           'ShowMouseMessage': '显示鼠标操作提示',
           'ShowProgressBar': '显示进度条',
           'ShowTabBar': '显示标签栏',
           'Singles': '单侧独有',
           'Skip / Do Nothing (--)': '跳过 / 不处理 (--)',
           'Skipped / Conflicts: %d items (will not be synchronized)': '跳过 / 冲突: %d 项 (将不会同步)',
           'Sort descending': '降序排序',
           'Source:': '源:',
           'Start Synchronization': '开始同步',
           'Stretch Image': '拉伸图像',
           'Stretch Only Large': '仅拉伸大图',
           'Strict mirror from Left to Right: right-only files will be deleted, and newer right files will not overwrite left': '以左边为准做单向镜像：右侧多出来的文件会被删掉，右侧较新的文件也不会倒灌回左侧',
           'Swap Left and Right directories and re-compare': '对调左右目录位置并立即重新比对',
           'Swap focus between panels (alias)': '在双面板间切换焦点 (别名)',
           'Synchronize Directories': '同步目录',
           'Synchronized %d %s successfully.': '已成功同步 %d 个%s。',
           'Synchronizing: %s': '正在同步: %s',
           'System status monitor hidden. Re-enable via View menu or toolbar right-click.': '系统状态监视器已隐藏。可通过“查看”菜单或工具栏右键重新启用。',
           "Tab '%s' is locked. Do you really want to close it?": "标签页 '%s' 已锁定。确定要关闭吗？",
           'Target file already exists. Overwrite?': '目标文件已存在。是否覆盖？',
           'Target:': '目标:',
           'Toggle Fullscreen Console': '切换全屏终端控制台',
           'Toggle Numlock': '切换数字锁定键 (NumLock)',
           'Toggle case-sensitive sort': '切换区分大小写排序',
           'Toggle full screen': '切换全屏显示',
           'Toggle menu bar': '显示/隐藏菜单栏',
           'Toggle status bar': '显示/隐藏状态栏',
           'Toggle tabs bar': '显示/隐藏标签栏',
           'ToolBar': '工具栏',
           'Toolbar customization': '工具栏自定义',
           'Transfer Left': '传输至左侧面板',
           'Transfer Right': '传输至右侧面板',
           'TreeList refresh': '刷新目录树列表',
           'UI SetFont': '设置界面字体',
           'UI SetFont defaults': '恢复默认界面字体',
           'Unmark Current Extension': '取消选中相同扩展名文件',
           'Unmark all with same extension': '取消选中所有相同扩展名文件',
           'Unmark all with same name': '取消选中所有同名文件',
           'View Left File': '查看左侧文件',
           'View Right File': '查看右侧文件',
           'View in Activity Monitor…': '在活动监视器中查看…',
           'Wildcard filter, e.g. *.py;*.txt or *.txt | temp*;*.bak': '通配符过滤器，例如 *.py;*.txt 或 *.txt | temp*;*.bak',
           'Wildcard filter, e.g. *.py;*.txt to include, or *.txt | temp*;*.bak to exclude patterns': '文件名通配符过滤，例如 '
                                                                                                      '*.py;*.txt；用管道符排除无用文件，例如 '
                                                                                                      '*.* | '
                                                                                                      '*.tmp;*.bak',
           "Wildcard filter: patterns before '|' are included, and patterns after '|' are excluded from comparison. For example, '*.*|*.tmp;*.bak' compares all files while completely skipping any *.tmp and *.bak files.": '文件名通配符过滤：竖线 '
                                                                                                                                                                                                                             "'|' "
                                                                                                                                                                                                                             '前为包含规则，竖线 '
                                                                                                                                                                                                                             "'|' "
                                                                                                                                                                                                                             '后为排除规则。例如 '
                                                                                                                                                                                                                             "'*.*|*.tmp;*.bak' "
                                                                                                                                                                                                                             '表示对比所有文件，但排除全部 '
                                                                                                                                                                                                                             '*.tmp '
                                                                                                                                                                                                                             '和 '
                                                                                                                                                                                                                             '*.bak '
                                                                                                                                                                                                                             '临时文件不参与比对。',
           'Wrap Text': '自动换行',
           '[Selected: %d / %d items, Left: %s, Right: %s]': '[选中: %d / %d 项, 左侧: %s, 右侧: %s]',
           '[Warning: %d paths permission denied]': '[警告: %d 个路径权限不足被拒绝]',
           'file': '个文件',
           'item': '个项目',
           'macOS Native (Stylish)': 'macOS 原生精致风格',
           'will be overwritten': '将被覆盖',
           '← Copy Left': '← 复制到左侧',
           '→ Copy Right': '→ 复制到右侧',
           '≠ Conflict / Skip': '≠ 冲突/跳过',
           '⚠ Full Disk Access not granted. Some folders may be inaccessible. Go to Tools → Grant Filesystem Access… to fix this.': '⚠ '
                                                                                                                                    '未授予完全磁盘访问权限，部分文件夹可能无法访问。请前往“工具”→“授予文件系统访问权限…”进行设置。',
           '✕ Delete': '✕ 两侧均删'},
 'zh_TW': {'%d %s occurred.': '發生 %d 次%s。',
           '&About Editor': '關於編輯器(&A)',
           '&Deep Scan': '深入掃描(&D)',
           '&Go to Line...': '移至行(&G)...',
           '&License & Registration...': '授權與註冊(&L)...',
           '&Line Numbers': '行號(&L)',
           '&Quick Search': '快速搜尋(&Q)',
           '&Reload / Revert': '重新載入 / 還原(&R)',
           '&Reset Zoom': '重設縮放(&R)',
           '2x HD Upscale': '2倍超高畫質放大',
           '= Equal': '= 完全相同',
           'Activate Tab By Index 1': '切換至分頁 1',
           'Activate Tab By Index 2': '切換至分頁 2',
           'Activate Tab By Index 3': '切換至分頁 3',
           'Activate Tab By Index 4': '切換至分頁 4',
           'Activate Tab By Index 5': '切換至分頁 5',
           'Activate Tab By Index 6': '切換至分頁 6',
           'Activate Tab By Index 7': '切換至分頁 7',
           'Activate Tab By Index 8': '切換至分頁 8',
           'Activate Tab By Index 9': '切換至分頁 9',
           'Activity Monitor': '活動監視器',
           'Actual Size': '實際大小',
           'Add Current Directory to Hotlist': '新增目前目錄至路徑收藏夾',
           'Add Watermark': '新增浮水印',
           'Add to Directory Hotlist': '新增至路徑收藏夾',
           'Administrator Privileges Required': '需要管理員權限',
           'All %d comparison items copied to clipboard.': '已將全部 %d 個比較項目複製到剪貼簿。',
           'Angle:': '角度:',
           'Annotate': '標註',
           'Annotations & Mosaic': '標註與馬賽克',
           'Annotations (%d)': '標註 (%d)',
           'App Sandbox Notice: In the App Store edition, Full Disk Access is recommended to discover and clean application caches and remnants in Library.': 'App '
                                                                                                                                                              'Sandbox '
                                                                                                                                                              '提示：在 '
                                                                                                                                                              'App '
                                                                                                                                                              'Store '
                                                                                                                                                              '版本中，建議開啟完整磁碟取用權限以搜尋並清理「資源庫」中的應用程式快取及殘留檔案。',
           'App Sandbox Notice: In the App Store edition, Full Disk Access is required to discover and clean user caches, logs, and trash.': 'App '
                                                                                                                                             'Sandbox '
                                                                                                                                             '提示：在 '
                                                                                                                                             'App '
                                                                                                                                             'Store '
                                                                                                                                             '版本中，需要完整磁碟取用權限才能搜尋並清理使用者快取、日誌與垃圾桶。',
           'Apply Crop': '套用裁剪',
           'Apply Resize': '套用調整',
           'Apply shell command to file': '對檔案執行 Shell 命令',
           'Arrow': '箭頭',
           'Aspect Ratio:': '長寬比:',
           'Asymmetric (Left -> Right Mirror)': '單向鏡像 (左側 -> 右側)',
           'Audit Banner': '審核橫幅',
           'B&W Document': '黑白文件',
           'Black & White Document': '黑白文件',
           'Bottom Right': '右下角',
           'Bridge Unavailable': '特權服務橋接不可用',
           'Browse network shares': '瀏覽網路共享',
           'Brush:': '畫筆:',
           'Buttons bar configuration': '按鈕列設定',
           'CONFIDENTIAL / 机密文件': 'CONFIDENTIAL / 機密文件',
           'Calculate Space': '計算佔用空間',
           'Center': '居中',
           'Choose Color': '選擇顏色',
           'Choose Image...': '選擇圖片...',
           'Classic': '經典風格',
           'Clear': '清除',
           'Close Locked Tab': '關閉鎖定的分頁',
           'Close the directory synchronization dialog': '關閉目錄同步視窗',
           'Color:': '顏色:',
           'Coming soon': '即將推出',
           'Compare by Content (Diff Viewer)': '按內容比對差異 (檔案比對器)',
           'Compare by content': '依檔案內容比較',
           'Compare by file size only and ignore timestamps; ideal for FAT drives or files copied across timezones': '不看修改時間，兩邊檔案大小一樣就視為完全相同；適合跨時區拷貝或時間錯亂的情況',
           'Compare subdirectories': '包含子目錄',
           'Comparing: %s (%d items)': '正在比較: %s (%d 項)',
           'Confidential Stamp': '機密印章',
           'Config Directory Hot List': '設定常用路徑收藏夾',
           'Configure AI Provider': '設定 AI 服務商',
           'Configure Directory Hotlist': '設定路徑收藏夾',
           'Configure Toolbar...': '設定工具列...',
           'Confirm overwrite of existing files': '覆蓋現有檔案前確認',
           'Confirm overwrite of existing files (%d will be overwritten)': '覆蓋現有檔案前確認 (將覆蓋 %d 個檔案)',
           'Conflict (same time, different content)': '衝突 (時間相同，內容不同)',
           'Connect to Google Drive': '連線至 Google 雲端硬碟',
           'Connect without saving.\n\nEnter host details directly to establish a temporary connection.': '免儲存快速連線。\n'
                                                                                                          '\n'
                                                                                                          '直接輸入主機詳細資訊建立臨時連線。',
           'Connection Manager.\n\nAdd, edit, delete and connect to saved FTP/SFTP/Samba connections.': '連線管理員。\n'
                                                                                                        '\n'
                                                                                                        '新增、編輯、刪除並連線已儲存的 '
                                                                                                        'FTP/SFTP/Samba '
                                                                                                        '連線。',
           'Context Menu': '右鍵快顯功能表',
           'Contrast Enhance': '對比度增強',
           'Copy All to Clipboard': '複製全部到剪貼簿',
           'Copy Left -> Right (%d %s)': '從左複製到右 (%d %s)',
           'Copy Left -> Right (->)': '從左複製到右 (->)',
           'Copy Left To Right': '從左側複製到右側',
           'Copy Right -> Left (%d %s)': '從右複製到左 (%d %s)',
           'Copy Right -> Left (<-)': '從右複製到左 (<-)',
           'Copy Right To Left': '從右側複製到左側',
           'Copy Same Panel': '在同側面板內複製',
           'Copy Selected to Clipboard': '複製選取項目到剪貼簿',
           'Copy marked names': '複製已選取檔案名稱',
           'Count Directory Content': '統計目錄內項目數量',
           'Crop': '裁剪',
           'Crop & Transform': '裁剪與變換',
           'Current color': '目前顏色',
           'Custom Size': '自訂尺寸',
           'Custom color': '自訂顏色',
           'Custom columns configuration': '自訂欄位設定',
           'DO NOT COPY / 严禁复制': 'DO NOT COPY / 嚴禁複製',
           'Dark': '深色模式',
           'Default Directions': '恢復預設同步方向',
           'Delete Selected': '刪除選取項目',
           'Delete from Left (%d %s)': '從左側刪除 (%d %s)',
           'Delete from Right (%d %s)': '從右側刪除 (%d %s)',
           'Delete on Both': '兩側均刪除',
           'Delete on Both (%d %s)': '兩側均刪除 (%d %s)',
           'Delete on Both (X-X)': '兩側均刪除 (X-X)',
           'Delete on Left (-X)': '僅刪除左側 (-X)',
           'Delete on Right (X-)': '僅刪除右側 (X-)',
           'Different (date ignored)': '內容不同 (已忽略時間)',
           'Dir/File Conflict Warning': '目錄/檔案衝突警告',
           'Direction': '同步方向',
           'Directory History.\n\nShortcut: Alt+Down': '目錄歷史記錄。\n\n快捷鍵: Alt+Down',
           'Directory Hotlist': '路徑收藏夾',
           'Directory Hotlist (reorder by drag & drop)': '路徑收藏夾 (支援拖曳調整順序)',
           'Disconnect Google Drive': '中斷 Google 雲端硬碟連線',
           'Disconnect from Google Drive': '中斷 Google 雲端硬碟',
           'Do you really want to close all tabs?': '確定要關閉所有分頁嗎？',
           'Double-click to change sync action': '按兩下改變同步行為',
           'Double-click to edit': '按兩下編輯文字',
           'Duplicates': '兩側共有',
           'Elevated Operation': '提升權限操作',
           'Enter text to filter the current panel.\n\nType letters to quickly jump to matching files.': '輸入文字以篩選目前面板。\n'
                                                                                                         '\n'
                                                                                                         '鍵入字元可快速跳至符合檔案。',
           'Enter watermark text...': '輸入浮水印文字...',
           'Equal': '完全相同',
           'Equal to Opposite Panel Path.\n\nShortcut: Ctrl+=': '與對側面板路徑相同。\n\n快捷鍵: Ctrl+=',
           'Error loading image': '載入圖片出錯',
           "Execute system commands directly.\n\nUse 'cd' to quickly change the panel's directory.\nUse UP/DOWN arrows for command history.": '直接執行系統指令。\n'
                                                                                                                                              '\n'
                                                                                                                                              '使用 '
                                                                                                                                              "'cd' "
                                                                                                                                              '可快速變更面板目錄。\n'
                                                                                                                                              '按上下方向鍵瀏覽指令歷史紀錄。',
           'Existing:': '已存在:',
           'Export / Copy': '匯出 / 複製',
           'Export Comparison to CSV': '匯出比較結果為 CSV',
           'Export to CSV...': '匯出為 CSV...',
           'Exported %d items successfully to:\n%s': '已成功匯出 %d 項至:\n%s',
           'FOR AUDIT ONLY / 仅供审核使用': 'FOR AUDIT ONLY / 僅供審核使用',
           'File Details': '檔案詳細資訊',
           'Files found: %d  (Equal: %d, → Right: %d, ← Left: %d, Delete Right: %d, Delete Left: %d, Delete Both: %d, Conflict/Skip: %d)': '找到檔案: '
                                                                                                                                           '%d  '
                                                                                                                                           '(相同: '
                                                                                                                                           '%d, '
                                                                                                                                           '→ '
                                                                                                                                           '複製到右側: '
                                                                                                                                           '%d, '
                                                                                                                                           '← '
                                                                                                                                           '複製到左側: '
                                                                                                                                           '%d, '
                                                                                                                                           '刪除右側: '
                                                                                                                                           '%d, '
                                                                                                                                           '刪除左側: '
                                                                                                                                           '%d, '
                                                                                                                                           '兩側均刪除: '
                                                                                                                                           '%d, '
                                                                                                                                           '衝突/略過: '
                                                                                                                                           '%d)',
           'Filter': '篩選',
           'Filter failed: %s': '濾鏡處理失敗: %s',
           'Filter:': '篩選:',
           'First Difference': '第一處差異',
           'Fit to Window': '符合視窗',
           'Flip H': '水平翻轉',
           'Flip Horizontal': '水平翻轉',
           'Flip V': '垂直翻轉',
           'Flip Vertical': '垂直翻轉',
           'Font:': '字型:',
           'Free Drag': '自由拖曳',
           'Freeform': '自由比例',
           'Freehand': '塗鴉',
           'Full Disk Access Required': '需要完整磁碟取用權限',
           'Full Disk Access is Required for System Cleaner': '系統清理功能需要完整磁碟取用權限',
           'Go to Home Directory.': '移至個人專屬目錄。',
           "Go to Parent Directory.\n\nShortcut: Backspace\nOr double-click '..' at the top of the file list.": '返回上層目錄。\n'
                                                                                                                '\n'
                                                                                                                '快捷鍵: '
                                                                                                                'Backspace\n'
                                                                                                                '或按兩下檔案清單頂部的 '
                                                                                                                "'..'。",
           'Go to Root Directory.\n\nShortcut: Ctrl+\\': '移至根目錄。\n\n快捷鍵: Ctrl+\\',
           'GotoNextFile': '跳轉至下一個檔案',
           'GotoPrevFile': '跳轉至上一個檔案',
           'Grant Access in Settings…': '前往系統設定授權…',
           'H:': '高:',
           'Heal': '修圖',
           'Horizontal File Panels': '水平排列雙面板',
           'Hotkey configuration': '快速鍵設定',
           'Ignore date': '忽略修改時間',
           "Image '%s' has unsaved changes.\nDo you want to save before closing?": "圖片 '%s' 存在未儲存的變更。\n是否在關閉前儲存？",
           'Image Editor': '圖片編輯器',
           'Image Watermark': '圖片浮水印',
           'Images (*.png *.jpg *.jpeg *.bmp *.svg)': '圖片檔案 (*.png *.jpg *.jpeg *.bmp *.svg)',
           'Immediately cancel the ongoing directory comparison or file synchronization': '立刻叫停目前正在進行的比對掃描或同步傳輸',
           'In the Mac App Store edition, macOS App Sandbox prevents scanning user caches, logs, and trash without Full Disk Access.\n\nWould you like to open System Settings to grant access now?': '在 '
                                                                                                                                                                                                      'Mac '
                                                                                                                                                                                                      'App '
                                                                                                                                                                                                      'Store '
                                                                                                                                                                                                      '版本中，macOS '
                                                                                                                                                                                                      'App '
                                                                                                                                                                                                      'Sandbox '
                                                                                                                                                                                                      '在缺少完整磁碟取用權限時無法掃描使用者快取、日誌與垃圾桶。\n'
                                                                                                                                                                                                      '\n'
                                                                                                                                                                                                      '是否立即開啟「系統設定」授權？',
           'InsertFileEntry': '插入新檔案項目',
           'Install DSX Plugin': '安裝 DSX 搜尋外掛程式',
           'Install DSX plugin': '安裝 DSX 搜尋外掛程式',
           'InstallDSXPlugin': '安裝 DSX 搜尋外掛程式',
           'Intensity:': '強度:',
           'Invert Selection': '反向選取',
           'Keyboard reference': '鍵盤快速鍵速查表',
           'Keyboard shortcuts help': '鍵盤快速鍵說明',
           'Last Difference': '最後一處差異',
           'Left Date': '左側時間',
           'Left Size': '左側大小',
           'Left directory does not exist:\n%s': '左側目錄不存在:\n%s',
           'Left is newer': '左側較新',
           'Left missing': '僅右側存在',
           'Left:': '左側:',
           'Light': '淺色模式',
           'Limit comparison only to the files and folders selected in the main panel': '只比對主面板中目前選取的檔案和資料夾，不用掃整盤',
           'Limit comparison only to the files and folders selected in the main panel (disabled because no files were selected in the panel)': '只比對主面板中目前選取的檔案與資料夾（目前面板未選取任何檔案，已停用）',
           'Load saved tab': '載入已儲存分頁',
           'LoggingSetup': '紀錄檔設定',
           'Make Directory': '建立目錄',
           'Manual Brush': '畫筆消除',
           'Mark Current Extension': '選取相同副檔名檔案',
           'Mark all with same extension': '選取所有相同副檔名檔案',
           'Mark all with same name': '選取所有同名檔案',
           'MarkExtension check': '按副檔名勾選',
           'MarkExtension uncheck': '按副檔名取消勾選',
           'MarkMarkAll minus': '反向選取所有檔案',
           'MarkMarkAll plus': '選取所有檔案',
           'Mole Bridge Unavailable': '特權服務橋接不可用',
           'More toolbar actions': '更多工具列動作',
           'Mosaic': '馬賽克',
           'New Search Clear Filters': '新搜尋並清除篩選條件',
           'New:': '新檔案:',
           'Next Difference': '下一處差異',
           'No operational directions were selected.': '未選擇任何同步方向。',
           'No sorting': '不排序',
           'Nothing to Synchronize': '兩邊無差異，無需同步',
           'One or more operations replace a directory with a file or a file with a directory.\nExisting target items will be replaced. Do you want to continue?': '一項或多項操作將以檔案取代目錄或以目錄取代檔案。\n'
                                                                                                                                                                   '目標位置的現有項目將被取代。是否繼續？',
           'Only selected': '僅選取項目',
           'Only selected (%d)': '僅選取項目 (%d)',
           'Opacity:': '不透明度:',
           'Open System Settings': '開啟系統設定',
           'Open macOS Activity Monitor for system process management': '開啟 macOS 活動監視器進行系統程序管理',
           'Open pre-flight dialog to preview and execute the file copy and delete operations': '打開同步執行視窗，最後確認並執行選定的複製和刪除操作',
           'Open with associated program': '使用系統關聯程式開啟',
           'Operation stopped.': '操作已停止。',
           'Overwrite': '覆蓋',
           'Pack files into archive': '將所選檔案打包為壓縮檔',
           'Paths': '路徑',
           'Perform byte-by-byte content comparison; slower, but catches differing files even if dates match': '逐位元組比對檔案內容；速度稍慢，但就算修改時間完全一樣也能找出內容差異',
           'Permission Denied': '存取遭拒',
           'Placement:': '位置:',
           'Portrait Beautify': '人像美化',
           'Presets:': '預設:',
           "Press '/' to activate command mode.": "按 '/' 啟用指令模式。",
           'Previous Difference': '上一處差異',
           'Proportional': '等比例',
           'Re-check': '重新檢查',
           "Ready. Click 'Compare' to inspect directories.": '就緒。點擊「比較」開始比對兩邊目錄。',
           'Rectangle': '矩形',
           'Recursively dive into all subdirectories to compare files across every nested level': '深入遞迴比對所有子目錄，連同深層巢狀檔案一併檢查',
           'Redo': '重做',
           'Refresh network connections': '重新整理網路連線',
           'Removal Tools:': '消除工具:',
           'Remove Watermark': '去除浮水印',
           'Reset': '重設',
           'Resize Image': '調整尺寸',
           'Reveal Left in Finder': '在 Finder 中顯示左側項目',
           'Reveal Right in Finder': '在 Finder 中顯示右側項目',
           'Reverse Directions': '反轉同步方向',
           'Right Date': '右側時間',
           'Right Size': '右側大小',
           'Right directory does not exist:\n%s': '右側目錄不存在:\n%s',
           'Right is newer': '右側較新',
           'Right is newer (skipped in asymmetric)': '右側較新 (單向鏡像模式下略過)',
           'Right missing': '僅左側存在',
           'Right:': '右側:',
           'Rotate Left': '向左旋轉',
           'Rotate Right': '向右旋轉',
           'Run as Administrator': '以管理員身分執行',
           'SAMPLE / 示例水印': 'SAMPLE / 範例浮水印',
           'Save As': '另存為',
           'Save Image As': '圖片另存為',
           'SaveFilePosition': '儲存游標位置',
           'Scale:': '縮放:',
           'Scan Anyway': '仍然掃描',
           'Scan both directories and list all differences between them': '開始全面掃描比對兩邊目錄，找出所有差異檔案',
           'Script manager': '指令稿管理員',
           'Select Area': '選擇區域',
           'Select Left Directory': '選擇左側目錄',
           'Select Right Directory': '選擇右側目錄',
           'Select the source directory on the left': '選擇左側目錄作為比對源',
           'Select the target directory on the right': '選擇右側目錄作為比對目標',
           'Selection': '選取',
           'Semantic Filter': '語意智慧篩選',
           'SendByEmail': '透過電子郵件傳送',
           'SetBookmarks': '設定書籤',
           'SetLocale': '設定介面語言',
           'SetRelativePath': '設定相對路徑',
           'Show As Binary': '以二進位模式顯示',
           'Show As Book': '以電子書模式顯示',
           'Show As Decimal': '以十進位模式顯示',
           'Show As Hexadecimal': '以十六進位模式顯示',
           'Show As Text': '以純文字模式顯示',
           'Show Caret': '顯示游標',
           'Show Check Boxes': '顯示核取方塊',
           'Show Code': '以程式碼高亮模式顯示',
           'Show Context Menu': '顯示右鍵快顯功能表',
           'Show Custom Fields Dialog': '顯示自訂欄位對話方塊',
           'Show Differences': '顯示差異',
           'Show Extended View': '顯示延伸檢視',
           'Show Graphics': '以圖片/圖形模式顯示',
           'Show Left in File Manager': '在檔案管理器中顯示左側項目',
           'Show Message': '顯示訊息提示',
           'Show Mouse Message': '顯示滑鼠操作提示',
           'Show Office': '以 Office 文件模式顯示',
           'Show Progress Bar': '顯示進度列',
           'Show Right in File Manager': '在檔案管理器中顯示右側項目',
           'Show Tab Bar': '顯示分頁列',
           'Show files marked for deletion on either or both sides': '顯示兩邊待刪除的孤立檔案或標記清理項',
           'Show files that are completely identical on both sides': '顯示兩邊完全一樣、無需任何同步操作的檔案',
           'Show files that exist on both sides, whether identical or different': '顯示兩邊同時存在的檔案（不管內容一不一樣）',
           'Show files that need to be copied or updated from Left to Right': '顯示需要從左邊複製或覆蓋到右邊的檔案',
           'Show files that need to be copied or updated from Right to Left': '顯示需要從右邊複製或覆蓋到左邊的檔案',
           'Show items with conflicts (like file vs directory) or manually skipped entries': '顯示有衝突的項（比如一邊是檔案一邊是資料夾）或被手動略過不處理的檔案',
           'Show orphan files that exist on one side only': '顯示孤立檔案：那些只在左邊或者只在右邊單獨存在的檔案',
           'Show:': '顯示:',
           'ShowCheckBoxes': '顯示核取方塊',
           'ShowContextMenu': '顯示右鍵快顯功能表',
           'ShowCustomFieldsDialog': '顯示自訂欄位對話方塊',
           'ShowDifferences': '顯示差異',
           'ShowExtendedView': '顯示延伸檢視',
           'ShowMessage': '顯示訊息提示',
           'ShowMouseMessage': '顯示滑鼠操作提示',
           'ShowProgressBar': '顯示進度列',
           'ShowTabBar': '顯示分頁列',
           'Single Mark': '單一浮水印',
           'Singles': '單側獨有',
           'Size:': '大小:',
           'Skip / Do Nothing (--)': '略過 / 不處理 (--)',
           'Skipped / Conflicts: %d items (will not be synchronized)': '略過 / 衝突: %d 項 (將不會同步)',
           'Smart Box': '智慧框選',
           'Soft Enhance': '柔和增強',
           'Sort descending': '降冪排序',
           'Source:': '來源:',
           'Start Synchronization': '開始同步',
           'Straighten:': '傾斜校正:',
           'Stretch Image': '拉伸影像',
           'Stretch Only Large': '僅拉伸大圖',
           'Strict mirror from Left to Right: right-only files will be deleted, and newer right files will not overwrite left': '以左邊為準做單向鏡像：右側多出來的檔案會被刪掉，右側較新的檔案也不會倒灌回左側',
           'Swap Left and Right directories and re-compare': '對調左右目錄位置並立即重新比對',
           'Swap focus between panels (alias)': '在雙面板間切換焦點 (別名)',
           'Synchronize Directories': '同步目錄',
           'Synchronized %d %s successfully.': '已成功同步 %d 個%s。',
           'Synchronizing: %s': '正在同步: %s',
           'System status monitor hidden. Re-enable via View menu or toolbar right-click.': '系統狀態監視器已隱藏。可透過「檢視」選單或工具列右鍵重新啟用。',
           "Tab '%s' is locked. Do you really want to close it?": "分頁 '%s' 已鎖定。確定要關閉嗎？",
           'Target file already exists. Overwrite?': '目標檔案已存在。是否覆蓋？',
           'Target:': '目標:',
           'Text': '文字',
           'Text Watermark': '文字浮水印',
           'Tiled': '平鋪',
           'Tiled Anti-Copy': '平鋪防盜',
           'Toggle Fullscreen Console': '切換全螢幕終端控制台',
           'Toggle Numlock': '切換數字鎖定鍵 (NumLock)',
           'Toggle case-sensitive sort': '切換區分大小寫排序',
           'Toggle full screen': '切換全螢幕顯示',
           'Toggle menu bar': '顯示/隱藏選單列',
           'Toggle status bar': '顯示/隱藏狀態列',
           'Toggle tabs bar': '顯示/隱藏分頁列',
           'ToolBar': '工具列',
           'Toolbar customization': '工具列自訂',
           'Top Left': '左上角',
           'Touch-up / Healing': '修圖 / 修復',
           'Transfer Left': '傳輸至左側面板',
           'Transfer Right': '傳輸至右側面板',
           'TreeList refresh': '重新整理目錄樹清單',
           'Type:': '類型:',
           'UI SetFont': '設定介面字型',
           'UI SetFont defaults': '重設預設介面字型',
           'Undo': '復原',
           'Unmark Current Extension': '取消選取相同副檔名檔案',
           'Unmark all with same extension': '取消選取所有相同副檔名檔案',
           'Unmark all with same name': '取消選取所有同名檔案',
           'View Left File': '檢視左側檔案',
           'View Right File': '檢視右側檔案',
           'View in Activity Monitor…': '在活動監視器中檢視…',
           'W:': '寬:',
           'Watermark': '浮水印',
           'Width:': '線寬:',
           'Wildcard filter, e.g. *.py;*.txt or *.txt | temp*;*.bak': '萬用字元篩選器，例如 *.py;*.txt 或 *.txt | temp*;*.bak',
           'Wildcard filter, e.g. *.py;*.txt to include, or *.txt | temp*;*.bak to exclude patterns': '檔名萬用字元篩選，例如 '
                                                                                                      '*.py;*.txt；用管道符排除無用檔案，例如 '
                                                                                                      '*.* | '
                                                                                                      '*.tmp;*.bak',
           "Wildcard filter: patterns before '|' are included, and patterns after '|' are excluded from comparison. For example, '*.*|*.tmp;*.bak' compares all files while completely skipping any *.tmp and *.bak files.": '檔名萬用字元篩選：豎線 '
                                                                                                                                                                                                                             "'|' "
                                                                                                                                                                                                                             '前為包含規則，豎線 '
                                                                                                                                                                                                                             "'|' "
                                                                                                                                                                                                                             '後為排除規則。例如 '
                                                                                                                                                                                                                             "'*.*|*.tmp;*.bak' "
                                                                                                                                                                                                                             '表示比對所有檔案，但排除全部 '
                                                                                                                                                                                                                             '*.tmp '
                                                                                                                                                                                                                             '與 '
                                                                                                                                                                                                                             '*.bak '
                                                                                                                                                                                                                             '暫存檔案不參與比對。',
           'Wrap Text': '自動換行',
           'Zoom In': '放大',
           'Zoom Out': '縮小',
           '[Selected: %d / %d items, Left: %s, Right: %s]': '[選取: %d / %d 項, 左側: %s, 右側: %s]',
           '[Warning: %d paths permission denied]': '[警告: %d 個路徑權限不足被拒絕]',
           'file': '個檔案',
           'item': '個項目',
           'macOS Native (Stylish)': 'macOS 原生精緻風格',
           'will be overwritten': '將被覆蓋',
           '← Copy Left': '← 複製到左側',
           '→ Copy Right': '→ 複製到右側',
           '≠ Conflict / Skip': '≠ 衝突/略過',
           '⚠ Full Disk Access not granted. Some folders may be inaccessible. Go to Tools → Grant Filesystem Access… to fix this.': '⚠ '
                                                                                                                                    '未授予完整磁碟取用權限，部分資料夾可能無法存取。請前往「工具」→「授予檔案系統存取權限…」進行設定。',
           '✕ Delete': '✕ 兩側均刪'}}
