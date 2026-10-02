"""
Curated terminology and polished native translations for ATBCmder.
"""
from __future__ import annotations

CURATED_TRANSLATIONS: dict[str, dict[str, str]] = {'de': {'&About Editor': '&Über den Editor',
        '&Deep Scan': '&Tiefenscan',
        '&Go to Line...': '&Gehe zu Zeile...',
        '&License & Registration...': '&Lizenz & Registrierung...',
        '&Line Numbers': '&Zeilennummern',
        '&Quick Search': '&Schnellsuche',
        '&Reload / Revert': '&Neu laden / Zurücksetzen',
        '&Reset Zoom': 'Zoom &zurücksetzen',
        '2x HD Upscale': '2x HD-Hochskalierung',
        'Activity Monitor': 'Aktivitätsanzeige',
        'Actual Size': 'Tatsächliche Größe',
        'Add Watermark': 'Wasserzeichen hinzufügen',
        'Administrator Privileges Required': 'Administratorrechte erforderlich',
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
        'CmdLineInPath': 'Befehlszeile im aktuellen Pfad',
        'Color:': 'Farbe:',
        'Coming soon': 'Demnächst verfügbar',
        'Confidential Stamp': 'Vertraulich-Stempel',
        'Configure Toolbar...': 'Symbolleiste anpassen...',
        'Confirm overwrite of existing files': 'Überschreiben vorhandener Dateien bestätigen',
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
        'Copy Left -> Right (%d %s)': 'Links -> Rechts kopieren (%d %s)',
        'Copy Right -> Left (%d %s)': 'Rechts -> Links kopieren (%d %s)',
        'Crop': 'Zuschneiden',
        'Crop & Transform': 'Zuschneiden & Transformieren',
        'Current color': 'Aktuelle Farbe',
        'Custom Size': 'Benutzerdefinierte Größe',
        'Custom color': 'Benutzerdefinierte Farbe',
        'DO NOT COPY / 严禁复制': 'DO NOT COPY / Nicht kopieren',
        'Default Directions': 'Standardrichtungen',
        'Delete Selected': 'Ausgewählte löschen',
        'Delete from Left (%d %s)': 'Von links löschen (%d %s)',
        'Delete from Right (%d %s)': 'Von rechts löschen (%d %s)',
        'Delete on Left (-X)': 'Links löschen (-X)',
        'Dir/File Conflict Warning': 'Ordner/Datei-Konfliktwarnung',
        'Directory History.\n\nShortcut: Alt+Down': 'Ordner-Historie.\n\nTastenkürzel: Alt+Ab',
        'Do you really want to close all tabs?': 'Möchten Sie wirklich alle Tabs schließen?',
        'Double-click to edit': 'Doppelklicken zum Bearbeiten',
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
        'FOR AUDIT ONLY / 仅供审核使用': 'FOR AUDIT ONLY / Nur zur Prüfung',
        'File Details': 'Dateidetails',
        'Filter': 'Filter',
        'Filter failed: %s': 'Filter fehlgeschlagen: %s',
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
        "Image '%s' has unsaved changes.\nDo you want to save before closing?": "Bild '%s' enthält ungespeicherte "
                                                                                'Änderungen.\n'
                                                                                'Vor dem Schließen speichern?',
        'Image Editor': 'Bildeditor',
        'Image Watermark': 'Bild-Wasserzeichen',
        'Images (*.png *.jpg *.jpeg *.bmp *.svg)': 'Bilddateien (*.png *.jpg *.jpeg *.bmp *.svg)',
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
        'Manual Brush': 'Manueller Pinsel',
        'More toolbar actions': 'Weitere Symbolleisten-Aktionen',
        'Mosaic': 'Mosaik',
        'New:': 'Neu:',
        'No operational directions were selected.': 'Es wurden keine Synchronisationsrichtungen ausgewählt.',
        'One or more operations replace a directory with a file or a file with a directory.\nExisting target items will be replaced. Do you want to continue?': 'Eine '
                                                                                                                                                                'oder '
                                                                                                                                                                'mehrere '
                                                                                                                                                                'Operationen '
                                                                                                                                                                'ersetzen '
                                                                                                                                                                'einen '
                                                                                                                                                                'Ordner '
                                                                                                                                                                'durch '
                                                                                                                                                                'eine '
                                                                                                                                                                'Datei '
                                                                                                                                                                'oder '
                                                                                                                                                                'umgekehrt.\n'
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
        'Overwrite': 'Überschreiben',
        'Paths': 'Pfade',
        'Permission Denied': 'Zugriff verweigert',
        'Placement:': 'Platzierung:',
        'Portrait Beautify': 'Porträt verschönern',
        'Presets:': 'Vorlagen:',
        "Press '/' to activate command mode.": "'/' drücken, um den Befehlsmodus zu aktivieren.",
        'Proportional': 'Proportional',
        'Re-check': 'Erneut prüfen',
        'Rectangle': 'Rechteck',
        'Redo': 'Wiederholen',
        'Removal Tools:': 'Entfernungswerkzeuge:',
        'Remove Watermark': 'Wasserzeichen entfernen',
        'Reset': 'Zurücksetzen',
        'Resize Image': 'Größe ändern',
        'Reverse Directions': 'Richtungen umkehren',
        'Rotate Left': 'Nach links drehen',
        'Rotate Right': 'Nach rechts drehen',
        'Run as Administrator': 'Als Administrator ausführen',
        'SAMPLE / 示例水印': 'SAMPLE / Muster',
        'Save As': 'Speichern unter',
        'Save Image As': 'Bild speichern unter...',
        'SaveFilePosition': 'Dateiposition speichern',
        'Scale:': 'Skalierung:',
        'Scan Anyway': 'Trotzdem scannen',
        'Select Area': 'Bereich auswählen',
        'SendByEmail': 'Per E-Mail senden',
        'SetLocale': 'Sprache/Region festlegen',
        'SetRelativePath': 'Relativen Pfad festlegen',
        'ShowContextMenu': 'Kontextmenü anzeigen',
        'Single Mark': 'Einzelmarke',
        'Size:': 'Größe:',
        'Smart Box': 'Intelligenter Rahmen',
        'Soft Enhance': 'Sanfte Optimierung',
        'Source:': 'Quelle:',
        'Start Synchronization': 'Synchronisation starten',
        'Straighten:': 'Begradigen:',
        'Synchronize Directories': 'Verzeichnisse synchronisieren',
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
        'View in Activity Monitor…': 'In Aktivitätsanzeige anzeigen…',
        'W:': 'B:',
        'Watermark': 'Wasserzeichen',
        'Width:': 'Linienstärke:',
        'Zoom In': 'Vergrößern',
        'Zoom Out': 'Verkleinern',
        '[Warning: %d paths permission denied]': '[Warnung: Zugriff für %d Pfade verweigert]',
        'file': 'Datei(en)',
        'item': 'Element(e)',
        'will be overwritten': 'wird überschrieben',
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
                                                                                                                                 'beheben.'},
 'es': {'&About Editor': '&Acerca del editor',
        '&Deep Scan': '&Escaneo profundo',
        '&Go to Line...': '&Ir a la línea...',
        '&License & Registration...': '&Licencia y registro...',
        '&Line Numbers': '&Números de línea',
        '&Quick Search': '&Búsqueda rápida',
        '&Reload / Revert': '&Recargar / Revertir',
        '&Reset Zoom': '&Restablecer zoom',
        '2x HD Upscale': 'Ampliación HD 2x',
        'Activity Monitor': 'Monitor de actividad',
        'Actual Size': 'Tamaño real',
        'Add Watermark': 'Añadir marca de agua',
        'Administrator Privileges Required': 'Se requieren privilegios de administrador',
        'Angle:': 'Ángulo:',
        'Annotate': 'Anotar',
        'Annotations & Mosaic': 'Anotaciones y mosaico',
        'Annotations (%d)': 'Anotaciones (%d)',
        'Apply Crop': 'Aplicar recorte',
        'Apply Resize': 'Aplicar tamaño',
        'ApplyFileAttr': 'Aplicar atributos de archivo',
        'Arrow': 'Flecha',
        'Aspect Ratio:': 'Relación de aspecto:',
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
        'CmdLineInPath': 'Línea de comandos en la ruta actual',
        'Color:': 'Color:',
        'Coming soon': 'Próximamente',
        'Confidential Stamp': 'Sello confidencial',
        'Contrast Enhance': 'Mejorar contraste',
        'Crop': 'Recortar',
        'Crop & Transform': 'Recortar y transformar',
        'Current color': 'Color actual',
        'Custom Size': 'Tamaño personalizado',
        'Custom color': 'Color personalizado',
        'DO NOT COPY / 严禁复制': 'DO NOT COPY / Prohibida la copia',
        'Delete Selected': 'Eliminar selección',
        'Double-click to edit': 'Doble clic para editar',
        'Elevated Operation': 'Operación con privilegios elevados',
        'Enter watermark text...': 'Introducir texto de la marca...',
        'Error loading image': 'Error al cargar la imagen',
        'FOR AUDIT ONLY / 仅供审核使用': 'FOR AUDIT ONLY / Solo para auditoría',
        'Filter': 'Filtrar',
        'Filter failed: %s': 'Fallo en el filtro: %s',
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
        "Image '%s' has unsaved changes.\nDo you want to save before closing?": "La imagen '%s' tiene cambios sin "
                                                                                'guardar.\n'
                                                                                '¿Desea guardar antes de cerrar?',
        'Image Editor': 'Editor de imágenes',
        'Image Watermark': 'Marca de imagen',
        'Images (*.png *.jpg *.jpeg *.bmp *.svg)': 'Archivos de imagen (*.png *.jpg *.jpeg *.bmp *.svg)',
        'Intensity:': 'Intensidad:',
        'Manual Brush': 'Pincel manual',
        'Mosaic': 'Mosaico',
        'Opacity:': 'Opacidad:',
        'Overwrite': 'Sobrescribir',
        'Permission Denied': 'Permiso denegado',
        'Placement:': 'Ubicación:',
        'Portrait Beautify': 'Embellecimiento de retrato',
        'Presets:': 'Plantillas:',
        'Proportional': 'Proporcional',
        'Rectangle': 'Rectángulo',
        'Redo': 'Rehacer',
        'Removal Tools:': 'Herramientas de eliminación:',
        'Remove Watermark': 'Quitar marca de agua',
        'Reset': 'Restablecer',
        'Resize Image': 'Cambiar tamaño de imagen',
        'Rotate Left': 'Girar a la izquierda',
        'Rotate Right': 'Girar a la derecha',
        'Run as Administrator': 'Ejecutar como administrador',
        'SAMPLE / 示例水印': 'SAMPLE / Muestra',
        'Save As': 'Guardar como',
        'Save Image As': 'Guardar imagen como...',
        'SaveFilePosition': 'Guardar posición del archivo',
        'Scale:': 'Escala:',
        'Select Area': 'Seleccionar área',
        'SendByEmail': 'Enviar por correo electrónico',
        'SetLocale': 'Establecer idioma',
        'SetRelativePath': 'Establecer ruta relativa',
        'ShowContextMenu': 'Mostrar menú contextual',
        'Single Mark': 'Marca única',
        'Size:': 'Tamaño:',
        'Smart Box': 'Recuadro inteligente',
        'Soft Enhance': 'Mejora suave',
        'Start Synchronization': 'Iniciar sincronización',
        'Straighten:': 'Enderezar:',
        'Synchronize Directories': 'Sincronizar directorios',
        'Text': 'Texto',
        'Text Watermark': 'Marca de texto',
        'Tiled': 'En mosaico',
        'Tiled Anti-Copy': 'Protección anticopia en mosaico',
        'Top Left': 'Superior izquierda',
        'Touch-up / Healing': 'Retoque y corrección',
        'Type:': 'Tipo:',
        'Undo': 'Deshacer',
        'W:': 'An:',
        'Watermark': 'Marca de agua',
        'Width:': 'Grosor:',
        'Zoom In': 'Acercar',
        'Zoom Out': 'Alejar'},
 'fr': {'&About Editor': "À &propos de l'éditeur",
        '&Deep Scan': '&Analyse approfondie',
        '&Go to Line...': '&Atteindre la ligne...',
        '&License & Registration...': '&Licence & Enregistrement...',
        '&Line Numbers': '&Numéros de ligne',
        '&Quick Search': 'Recherche &rapide',
        '&Reload / Revert': '&Recharger / Rétablir',
        '&Reset Zoom': '&Réinitialiser le zoom',
        '2x HD Upscale': 'Agrandissement HD 2x',
        'Activity Monitor': "Moniteur d'activité",
        'Actual Size': 'Taille réelle',
        'Add Watermark': 'Ajouter un filigrane',
        'Administrator Privileges Required': "Privilèges d'administrateur requis",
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
        'CmdLineInPath': 'Ligne de commande dans le chemin actif',
        'Color:': 'Couleur :',
        'Coming soon': 'Bientôt disponible',
        'Confidential Stamp': 'Tampon confidentiel',
        'Configure Toolbar...': "Configurer la barre d'outils...",
        'Confirm overwrite of existing files': "Confirmer l'écrasement des fichiers existants",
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
        'Copy Left -> Right (%d %s)': 'Copier Gauche -> Droite (%d %s)',
        'Copy Right -> Left (%d %s)': 'Copier Droite -> Gauche (%d %s)',
        'Crop': 'Recadrer',
        'Crop & Transform': 'Recadrer et transformer',
        'Current color': 'Couleur actuelle',
        'Custom Size': 'Taille personnalisée',
        'Custom color': 'Couleur personnalisée',
        'DO NOT COPY / 严禁复制': 'DO NOT COPY / Ne pas copier',
        'Default Directions': 'Directions par défaut',
        'Delete Selected': 'Supprimer la sélection',
        'Delete from Left (%d %s)': 'Supprimer à gauche (%d %s)',
        'Delete from Right (%d %s)': 'Supprimer à droite (%d %s)',
        'Delete on Left (-X)': 'Supprimer à gauche (-X)',
        'Dir/File Conflict Warning': 'Avertissement de conflit dossier/fichier',
        'Directory History.\n\nShortcut: Alt+Down': 'Historique des dossiers.\n\nRaccourci : Alt+Bas',
        'Do you really want to close all tabs?': 'Voulez-vous vraiment fermer tous les onglets ?',
        'Double-click to edit': 'Double-cliquez pour modifier',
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
        'FOR AUDIT ONLY / 仅供审核使用': 'FOR AUDIT ONLY / Pour audit uniquement',
        'File Details': 'Détails du fichier',
        'Filter': 'Filtrer',
        'Filter failed: %s': 'Échec du filtre : %s',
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
        "Image '%s' has unsaved changes.\nDo you want to save before closing?": "L'image '%s' contient des "
                                                                                'modifications non enregistrées.\n'
                                                                                'Voulez-vous enregistrer avant de '
                                                                                'fermer ?',
        'Image Editor': "Éditeur d'images",
        'Image Watermark': 'Filigrane image',
        'Images (*.png *.jpg *.jpeg *.bmp *.svg)': 'Fichiers image (*.png *.jpg *.jpeg *.bmp *.svg)',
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
        'Manual Brush': 'Pinceau manuel',
        'More toolbar actions': "Plus d'actions de barre d'outils",
        'Mosaic': 'Mosaïque',
        'New:': 'Nouveau :',
        'No operational directions were selected.': 'Aucune direction de synchronisation sélectionnée.',
        'One or more operations replace a directory with a file or a file with a directory.\nExisting target items will be replaced. Do you want to continue?': 'Une '
                                                                                                                                                                'ou '
                                                                                                                                                                'plusieurs '
                                                                                                                                                                'opérations '
                                                                                                                                                                'remplacent '
                                                                                                                                                                'un '
                                                                                                                                                                'dossier '
                                                                                                                                                                'par '
                                                                                                                                                                'un '
                                                                                                                                                                'fichier '
                                                                                                                                                                'ou '
                                                                                                                                                                'inversement.\n'
                                                                                                                                                                'Les '
                                                                                                                                                                'éléments '
                                                                                                                                                                'cibles '
                                                                                                                                                                'seront '
                                                                                                                                                                'remplacés. '
                                                                                                                                                                'Continuer '
                                                                                                                                                                '?',
        'Only selected': 'Sélection uniquement',
        'Only selected (%d)': 'Sélection uniquement (%d)',
        'Opacity:': 'Opacité :',
        'Open System Settings': 'Ouvrir Réglages Système',
        'Open macOS Activity Monitor for system process management': "Ouvrir le Moniteur d'activité macOS pour la "
                                                                     'gestion des processus',
        'Overwrite': 'Écraser',
        'Paths': 'Chemins',
        'Permission Denied': 'Accès refusé',
        'Placement:': 'Emplacement :',
        'Portrait Beautify': 'Embellissement de portrait',
        'Presets:': 'Préréglages :',
        "Press '/' to activate command mode.": "Appuyez sur '/' pour activer le mode commande.",
        'Proportional': 'Proportionnel',
        'Re-check': 'Revérifier',
        'Rectangle': 'Rectangle',
        'Redo': 'Rétablir',
        'Removal Tools:': 'Outils de suppression :',
        'Remove Watermark': 'Supprimer le filigrane',
        'Reset': 'Réinitialiser',
        'Resize Image': "Redimensionner l'image",
        'Reverse Directions': 'Inverser les directions',
        'Rotate Left': 'Tourner à gauche',
        'Rotate Right': 'Tourner à droite',
        'Run as Administrator': "Exécuter en tant qu'administrateur",
        'SAMPLE / 示例水印': 'SAMPLE / Échantillon',
        'Save As': 'Enregistrer sous',
        'Save Image As': "Enregistrer l'image sous...",
        'SaveFilePosition': 'Enregistrer la position du fichier',
        'Scale:': 'Échelle :',
        'Scan Anyway': 'Analyser quand même',
        'Select Area': 'Sélectionner la zone',
        'SendByEmail': 'Envoyer par e-mail',
        'SetLocale': 'Définir la langue',
        'SetRelativePath': 'Définir le chemin relatif',
        'ShowContextMenu': 'Afficher le menu contextuel',
        'Single Mark': 'Marque unique',
        'Size:': 'Taille :',
        'Smart Box': 'Cadre intelligent',
        'Soft Enhance': 'Amélioration douce',
        'Source:': 'Source :',
        'Start Synchronization': 'Démarrer la synchronisation',
        'Straighten:': 'Redresser :',
        'Synchronize Directories': 'Synchroniser les dossiers',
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
        'View in Activity Monitor…': "Afficher dans le Moniteur d'activité…",
        'W:': 'L :',
        'Watermark': 'Filigrane',
        'Width:': 'Épaisseur :',
        'Zoom In': 'Zoom avant',
        'Zoom Out': 'Zoom arrière',
        '[Warning: %d paths permission denied]': '[Avertissement : %d chemins avec accès refusé]',
        'file': 'fichier(s)',
        'item': 'élément(s)',
        'will be overwritten': 'sera écrasé',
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
                                                                                                                                 'cela.'},
 'ja': {'&About Editor': 'エディターについて(&A)',
        '&Deep Scan': 'ディープスキャン(&D)',
        '&Go to Line...': '指定行へ移動(&G)...',
        '&License & Registration...': 'ライセンスと製品登録(&L)...',
        '&Line Numbers': '行番号(&L)',
        '&Quick Search': 'クイック検索(&Q)',
        '&Reload / Revert': '再読み込み・元に戻す(&R)',
        '&Reset Zoom': '拡大率をリセット(&R)',
        '2x HD Upscale': '2倍超解像拡大',
        'Activity Monitor': 'アクティビティモニタ',
        'Actual Size': '実際のサイズ',
        'Add Watermark': '透かしを追加',
        'Administrator Privileges Required': '管理者権限が必要です',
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
        'CmdLineInPath': '現在のパスでコマンドラインを開く',
        'Color:': 'カラー:',
        'Coming soon': '近日公開',
        'Confidential Stamp': '社外秘スタンプ',
        'Configure Toolbar...': 'ツールバーの設定...',
        'Confirm overwrite of existing files': '既存ファイルの上書きを確認する',
        'Connect without saving.\n\nEnter host details directly to establish a temporary connection.': '保存せずにクイック接続します。\n'
                                                                                                       '\n'
                                                                                                       'ホスト情報を直接入力して一時接続を確立します。',
        'Connection Manager.\n\nAdd, edit, delete and connect to saved FTP/SFTP/Samba connections.': '接続マネージャー。\n'
                                                                                                     '\n'
                                                                                                     '保存された '
                                                                                                     'FTP/SFTP/Samba '
                                                                                                     '接続の追加・編集・削除・接続を行います。',
        'Contrast Enhance': 'コントラスト強調',
        'Copy Left -> Right (%d %s)': '左から右へコピー (%d %s)',
        'Copy Right -> Left (%d %s)': '右から左へコピー (%d %s)',
        'Crop': 'トリミング',
        'Crop & Transform': 'トリミングと変形',
        'Current color': '現在のカラー',
        'Custom Size': 'カスタムサイズ',
        'Custom color': 'カスタムカラー',
        'DO NOT COPY / 严禁复制': 'DO NOT COPY / 複製禁止',
        'Default Directions': 'デフォルトの方向',
        'Delete Selected': '選択項目を削除',
        'Delete from Left (%d %s)': '左側から削除 (%d %s)',
        'Delete from Right (%d %s)': '右側から削除 (%d %s)',
        'Delete on Left (-X)': '左側で削除 (-X)',
        'Dir/File Conflict Warning': 'ディレクトリ/ファイルの競合警告',
        'Directory History.\n\nShortcut: Alt+Down': 'ディレクトリ履歴。\n\nショートカット: Alt+Down',
        'Do you really want to close all tabs?': 'すべてのタブを本当に閉じますか？',
        'Double-click to edit': 'ダブルクリックで編集',
        'Elevated Operation': '昇格操作',
        'Enter text to filter the current panel.\n\nType letters to quickly jump to matching files.': '現在のパネルを絞り込むテキストを入力します。\n'
                                                                                                      '\n'
                                                                                                      '文字を入力すると一致するファイルへ素早くジャンプします。',
        'Enter watermark text...': '透かしテキストを入力...',
        'Equal to Opposite Panel Path.\n\nShortcut: Ctrl+=': '反対側パネルと同じパスに移動します。\n\nショートカット: Ctrl+=',
        'Error loading image': '画像の読み込みエラー',
        "Execute system commands directly.\n\nUse 'cd' to quickly change the panel's directory.\nUse UP/DOWN arrows for command history.": 'システムコマンドを直接実行します。\n'
                                                                                                                                           '\n'
                                                                                                                                           "'cd' "
                                                                                                                                           'でパネルのディレクトリを素早く変更できます。\n'
                                                                                                                                           '上下矢印キーでコマンド履歴を参照できます。',
        'Existing:': '既存:',
        'FOR AUDIT ONLY / 仅供审核使用': 'FOR AUDIT ONLY / 監査専用',
        'File Details': 'ファイル詳細',
        'Filter': 'フィルター',
        'Filter failed: %s': 'フィルター処理に失敗しました: %s',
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
        "Image '%s' has unsaved changes.\nDo you want to save before closing?": "画像 '%s' に未保存の変更があります。\n閉じる前に保存しますか？",
        'Image Editor': '画像エディター',
        'Image Watermark': '画像透かし',
        'Images (*.png *.jpg *.jpeg *.bmp *.svg)': '画像ファイル (*.png *.jpg *.jpeg *.bmp *.svg)',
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
        'Manual Brush': 'ブラシ除去',
        'More toolbar actions': 'その他のツールバー操作',
        'Mosaic': 'モザイク',
        'New:': '新規:',
        'No operational directions were selected.': '同期の方向が選択されていません。',
        'One or more operations replace a directory with a file or a file with a directory.\nExisting target items will be replaced. Do you want to continue?': '1つ以上の操作で、ディレクトリがファイルで置換されるか、ファイルがディレクトリで置換されます。\n'
                                                                                                                                                                '既存の対象項目は置き換えられます。続行しますか？',
        'Only selected': '選択項目のみ',
        'Only selected (%d)': '選択項目のみ (%d)',
        'Opacity:': '不透明度:',
        'Open System Settings': 'システム設定を開く',
        'Open macOS Activity Monitor for system process management': 'macOS アクティビティモニタを開いてシステムプロセスを管理',
        'Overwrite': '上書き保存',
        'Paths': 'パス',
        'Permission Denied': 'アクセスが拒否されました',
        'Placement:': '配置:',
        'Portrait Beautify': '美肌補正',
        'Presets:': 'プリセット:',
        "Press '/' to activate command mode.": "'/' キーを押してコマンドモードをアクティブにします。",
        'Proportional': '縦横比を固定',
        'Re-check': '再確認',
        'Rectangle': '矩形',
        'Redo': 'やり直し',
        'Removal Tools:': '除去ツール:',
        'Remove Watermark': '透かしを除去',
        'Reset': 'リセット',
        'Resize Image': 'サイズ変更',
        'Reverse Directions': '方向を反転',
        'Rotate Left': '左に90°回転',
        'Rotate Right': '右に90°回転',
        'Run as Administrator': '管理者として実行',
        'SAMPLE / 示例水印': 'SAMPLE / サンプル透かし',
        'Save As': '別名保存',
        'Save Image As': '画像を別名で保存',
        'SaveFilePosition': 'カーソル位置を保存',
        'Scale:': '縮小・拡大:',
        'Scan Anyway': 'そのままスキャン',
        'Select Area': '範囲選択',
        'SendByEmail': 'メールで送信',
        'SetLocale': '表示言語を設定',
        'SetRelativePath': '相対パスを設定',
        'ShowContextMenu': 'コンテキストメニューを表示',
        'Single Mark': '単一マーク',
        'Size:': 'サイズ:',
        'Smart Box': 'スマート矩形選択',
        'Soft Enhance': 'ソフト補正',
        'Source:': 'コピー元:',
        'Start Synchronization': '同期を開始',
        'Straighten:': '傾き補正:',
        'Synchronize Directories': 'ディレクトリの同期',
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
        'View in Activity Monitor…': 'アクティビティモニタで表示…',
        'W:': '幅:',
        'Watermark': '透かし',
        'Width:': '線幅:',
        'Zoom In': '拡大',
        'Zoom Out': '縮小',
        '[Warning: %d paths permission denied]': '[警告: %d 個のパスでアクセス拒否]',
        'file': 'ファイル',
        'item': '個',
        'will be overwritten': 'が上書きされます',
        '⚠ Full Disk Access not granted. Some folders may be inaccessible. Go to Tools → Grant Filesystem Access… to fix this.': '⚠ '
                                                                                                                                 'フルディスクアクセスが許可されていません。一部のフォルダにアクセスできない場合があります。[ツール] '
                                                                                                                                 '→ '
                                                                                                                                 '[ファイルシステムアクセスを許可…] '
                                                                                                                                 'から設定してください。'},
 'ko': {'&About Editor': '편집기 정보(&A)',
        '&Deep Scan': '정밀 검사(&D)',
        '&Go to Line...': '줄로 이동(&G)...',
        '&License & Registration...': '라이선스 및 등록(&L)...',
        '&Line Numbers': '줄 번호(&L)',
        '&Quick Search': '빠른 검색(&Q)',
        '&Reload / Revert': '다시 불러오기 / 되돌리기(&R)',
        '&Reset Zoom': '확대/축소 초기화(&R)',
        '2x HD Upscale': '2배 초고해상도 확대',
        'Activity Monitor': '활성 상태 보기',
        'Actual Size': '실제 크기',
        'Add Watermark': '워터마크 추가',
        'Administrator Privileges Required': '관리자 권한이 필요합니다',
        'Angle:': '각도:',
        'Annotate': '주석',
        'Annotations & Mosaic': '주석 및 모자이크',
        'Annotations (%d)': '주석 (%d)',
        'Apply Crop': '자르기 적용',
        'Apply Resize': '크기 적용',
        'ApplyFileAttr': '파일 속성 적용',
        'Arrow': '화살표',
        'Aspect Ratio:': '가로세로 비율:',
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
        'CmdLineInPath': '현재 경로에서 명령줄 실행',
        'Color:': '색상:',
        'Coming soon': '출시 예정',
        'Confidential Stamp': '기밀 문서 스탬프',
        'Contrast Enhance': '대비 향상',
        'Crop': '자르기',
        'Crop & Transform': '자르기 및 변형',
        'Current color': '현재 색상',
        'Custom Size': '사용자 지정 크기',
        'Custom color': '사용자 지정 색상',
        'DO NOT COPY / 严禁复制': 'DO NOT COPY / 무단 복제 금지',
        'Delete Selected': '선택 항목 삭제',
        'Double-click to edit': '더블클릭하여 편집',
        'Elevated Operation': '권한 상승 작업',
        'Enter watermark text...': '워터마크 텍스트 입력...',
        'Error loading image': '이미지 불러오기 오류',
        'FOR AUDIT ONLY / 仅供审核使用': 'FOR AUDIT ONLY / 감사 전용',
        'Filter': '필터',
        'Filter failed: %s': '필터 적용 실패: %s',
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
        "Image '%s' has unsaved changes.\nDo you want to save before closing?": "이미지 '%s'에 저장되지 않은 변경 사항이 있습니다.\n"
                                                                                '닫기 전에 저장하시겠습니까?',
        'Image Editor': '이미지 편집기',
        'Image Watermark': '이미지 워터마크',
        'Images (*.png *.jpg *.jpeg *.bmp *.svg)': '이미지 파일 (*.png *.jpg *.jpeg *.bmp *.svg)',
        'Intensity:': '강도:',
        'Manual Brush': '브러시 제거',
        'Mosaic': '모자이크',
        'Opacity:': '불투명도:',
        'Overwrite': '덮어쓰기',
        'Permission Denied': '접근 권한이 없습니다',
        'Placement:': '배치:',
        'Portrait Beautify': '인물 보정',
        'Presets:': '프리셋:',
        'Proportional': '비율 유지',
        'Rectangle': '직사각형',
        'Redo': '다시 실행',
        'Removal Tools:': '제거 도구:',
        'Remove Watermark': '워터마크 제거',
        'Reset': '초기화',
        'Resize Image': '크기 조정',
        'Rotate Left': '왼쪽으로 90° 회전',
        'Rotate Right': '오른쪽으로 90° 회전',
        'Run as Administrator': '관리자 권한으로 실행',
        'SAMPLE / 示例水印': 'SAMPLE / 샘플 워터마크',
        'Save As': '다른 이름으로 저장',
        'Save Image As': '다른 이름으로 이미지 저장',
        'SaveFilePosition': '파일 내 위치 저장',
        'Scale:': '비율:',
        'Select Area': '영역 선택',
        'SendByEmail': '이메일로 보내기',
        'SetLocale': '언어 설정',
        'SetRelativePath': '상대 경로 설정',
        'ShowContextMenu': '컨텍스트 메뉴 표시',
        'Single Mark': '단일 마크',
        'Size:': '크기:',
        'Smart Box': '스마트 영역 선택',
        'Soft Enhance': '부드러운 보정',
        'Start Synchronization': '동기화 시작',
        'Straighten:': '기울기 보정:',
        'Synchronize Directories': '디렉터리 동기화',
        'Text': '텍스트',
        'Text Watermark': '텍스트 워터마크',
        'Tiled': '바둑판식',
        'Tiled Anti-Copy': '복제 방지(전체 바둑판식)',
        'Top Left': '왼쪽 위',
        'Touch-up / Healing': '보정 및 복원',
        'Type:': '종류:',
        'Undo': '실행 취소',
        'W:': '너비:',
        'Watermark': '워터마크',
        'Width:': '선 굵기:',
        'Zoom In': '확대',
        'Zoom Out': '축소'},
 'ru': {'&About Editor': '&О редакторе',
        '&Deep Scan': '&Глубокое сканирование',
        '&Go to Line...': '&Перейти к строке...',
        '&License & Registration...': '&Лицензия и регистрация...',
        '&Line Numbers': '&Номера строк',
        '&Quick Search': '&Быстрый поиск',
        '&Reload / Revert': '&Перезагрузить / Откатить',
        '&Reset Zoom': '&Сбросить масштаб',
        '2x HD Upscale': '2x HD масштабирование',
        'Activity Monitor': 'Мониторинг активности',
        'Actual Size': 'Реальный размер',
        'Add Watermark': 'Добавить водяной знак',
        'Administrator Privileges Required': 'Требуются права администратора',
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
        'CmdLineInPath': 'Командная строка в текущем пути',
        'Color:': 'Цвет:',
        'Coming soon': 'Скоро появится',
        'Confidential Stamp': 'Штамп «Конфиденциально»',
        'Configure Toolbar...': 'Настроить панель инструментов...',
        'Confirm overwrite of existing files': 'Подтверждать перезапись существующих файлов',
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
        'Copy Left -> Right (%d %s)': 'Копировать слева направо (%d %s)',
        'Copy Right -> Left (%d %s)': 'Копировать справа налево (%d %s)',
        'Crop': 'Кадрировать',
        'Crop & Transform': 'Кадрирование и трансформация',
        'Current color': 'Текущий цвет',
        'Custom Size': 'Свой размер',
        'Custom color': 'Выбрать цвет',
        'DO NOT COPY / 严禁复制': 'DO NOT COPY / Копирование запрещено',
        'Default Directions': 'Направления по умолчанию',
        'Delete Selected': 'Удалить выбранное',
        'Delete from Left (%d %s)': 'Удалить слева (%d %s)',
        'Delete from Right (%d %s)': 'Удалить справа (%d %s)',
        'Delete on Left (-X)': 'Удалить слева (-X)',
        'Dir/File Conflict Warning': 'Конфликт папки и файла',
        'Directory History.\n\nShortcut: Alt+Down': 'История каталогов.\n\nAlt+Вниз',
        'Do you really want to close all tabs?': 'Действительно закрыть все вкладки?',
        'Double-click to edit': 'Дважды щелкните для редактирования',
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
        'FOR AUDIT ONLY / 仅供审核使用': 'FOR AUDIT ONLY / Только для аудита',
        'File Details': 'Свойства файла',
        'Filter': 'Фильтр',
        'Filter failed: %s': 'Сбой применения фильтра: %s',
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
        "Image '%s' has unsaved changes.\nDo you want to save before closing?": 'Изображение «%s» содержит '
                                                                                'несохранённые изменения.\n'
                                                                                'Сохранить перед закрытием?',
        'Image Editor': 'Редактор изображений',
        'Image Watermark': 'Графический знак',
        'Images (*.png *.jpg *.jpeg *.bmp *.svg)': 'Файлы изображений (*.png *.jpg *.jpeg *.bmp *.svg)',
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
        'Manual Brush': 'Ручная кисть',
        'More toolbar actions': 'Другие действия панели',
        'Mosaic': 'Мозаика',
        'New:': 'Новый:',
        'No operational directions were selected.': 'Направления синхронизации не выбраны.',
        'One or more operations replace a directory with a file or a file with a directory.\nExisting target items will be replaced. Do you want to continue?': 'Одна '
                                                                                                                                                                'или '
                                                                                                                                                                'несколько '
                                                                                                                                                                'операций '
                                                                                                                                                                'заменяют '
                                                                                                                                                                'папку '
                                                                                                                                                                'файлом '
                                                                                                                                                                'или '
                                                                                                                                                                'наоборот.\n'
                                                                                                                                                                'Существующие '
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
        'Overwrite': 'Перезаписать',
        'Paths': 'Пути',
        'Permission Denied': 'Доступ запрещен',
        'Placement:': 'Расположение:',
        'Portrait Beautify': 'Ретушь портрета',
        'Presets:': 'Предустановки:',
        "Press '/' to activate command mode.": "Нажмите '/' для перехода в командную строку.",
        'Proportional': 'Пропорционально',
        'Re-check': 'Проверить снова',
        'Rectangle': 'Прямоугольник',
        'Redo': 'Повторить',
        'Removal Tools:': 'Инструменты удаления:',
        'Remove Watermark': 'Удалить водяной знак',
        'Reset': 'Сброс',
        'Resize Image': 'Изменить размер',
        'Reverse Directions': 'Обратить направления',
        'Rotate Left': 'Повернуть влево',
        'Rotate Right': 'Повернуть вправо',
        'Run as Administrator': 'Запустить от имени администратора',
        'SAMPLE / 示例水印': 'SAMPLE / Образец',
        'Save As': 'Сохранить как',
        'Save Image As': 'Сохранить изображение как...',
        'SaveFilePosition': 'Сохранить позицию в файле',
        'Scale:': 'Масштаб:',
        'Scan Anyway': 'Всё равно сканировать',
        'Select Area': 'Выбрать область',
        'SendByEmail': 'Отправить по электронной почте',
        'SetLocale': 'Установить язык интерфейса',
        'SetRelativePath': 'Установить относительный путь',
        'ShowContextMenu': 'Показать контекстное меню',
        'Single Mark': 'Одиночный знак',
        'Size:': 'Размер:',
        'Smart Box': 'Умная рамка',
        'Soft Enhance': 'Мягкое улучшение',
        'Source:': 'Источник:',
        'Start Synchronization': 'Начать синхронизацию',
        'Straighten:': 'Выравнивание:',
        'Synchronize Directories': 'Синхронизация каталогов',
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
        'View in Activity Monitor…': 'Показать в Мониторинге системы…',
        'W:': 'Ш:',
        'Watermark': 'Водяной знак',
        'Width:': 'Толщина:',
        'Zoom In': 'Увеличить',
        'Zoom Out': 'Уменьшить',
        '[Warning: %d paths permission denied]': '[Предупреждение: доступ запрещен для %d путей]',
        'file': 'файл(ов)',
        'item': 'элемент(ов)',
        'will be overwritten': 'будет перезаписан',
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
                                                                                                                                 'системе…».'},
 'zh_CN': {'Activate Tab By Index 1': '切换到标签页 1',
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
           'Bridge Unavailable': '特权服务桥接不可用',
           'Browse network shares': '浏览网络共享',
           'Buttons bar configuration': '按钮栏配置',
           'Calculate Space': '计算占用空间',
           'Classic': '经典风格',
           'Close Locked Tab': '关闭锁定的标签页',
           'Config Directory Hot List': '配置常用路径收藏夹',
           'Configure AI Provider': '配置 AI 服务商',
           'Configure Directory Hotlist': '配置路径收藏夹',
           'Configure Toolbar...': '配置工具栏...',
           'Confirm overwrite of existing files': '确认覆盖已存在的文件',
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
           'Copy Left -> Right (%d %s)': '从左复制到右 (%d %s)',
           'Copy Left To Right': '从左侧复制到右侧',
           'Copy Right -> Left (%d %s)': '从右复制到左 (%d %s)',
           'Copy Right To Left': '从右侧复制到左侧',
           'Copy Same Panel': '在同侧面板内复制',
           'Copy marked names': '复制已选中文件名称',
           'Count Directory Content': '统计目录内项目数量',
           'Custom columns configuration': '自定义列配置',
           'Dark': '深色模式',
           'Default Directions': '默认方向',
           'Delete from Left (%d %s)': '从左侧删除 (%d %s)',
           'Delete from Right (%d %s)': '从右侧删除 (%d %s)',
           'Delete on Left (-X)': '在左侧删除 (-X)',
           'Dir/File Conflict Warning': '目录/文件冲突警告',
           'Directory History.\n\nShortcut: Alt+Down': '目录历史记录。\n\n快捷键: Alt+Down',
           'Directory Hotlist': '路径收藏夹',
           'Directory Hotlist (reorder by drag & drop)': '路径收藏夹 (通过拖拽重新排序)',
           'Disconnect Google Drive': '断开 Google 云端硬盘连接',
           'Disconnect from Google Drive': '断开 Google 云端硬盘',
           'Do you really want to close all tabs?': '确定要关闭所有标签页吗？',
           'Enter text to filter the current panel.\n\nType letters to quickly jump to matching files.': '输入文本以过滤当前面板。\n'
                                                                                                         '\n'
                                                                                                         '键入字符可快速跳转至匹配文件。',
           'Equal to Opposite Panel Path.\n\nShortcut: Ctrl+=': '与对侧面板路径相同。\n\n快捷键: Ctrl+=',
           "Execute system commands directly.\n\nUse 'cd' to quickly change the panel's directory.\nUse UP/DOWN arrows for command history.": '直接执行系统命令。\n'
                                                                                                                                              '\n'
                                                                                                                                              '使用 '
                                                                                                                                              "'cd' "
                                                                                                                                              '可快速更改面板目录。\n'
                                                                                                                                              '按上下方向键浏览命令历史。',
           'Existing:': '已存在:',
           'File Details': '文件详情',
           'Filter': '筛选',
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
           'Keyboard reference': '键盘快捷键速查表',
           'Keyboard shortcuts help': '键盘快捷键帮助',
           'Last Difference': '末处差异',
           'Light': '浅色模式',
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
           'One or more operations replace a directory with a file or a file with a directory.\nExisting target items will be replaced. Do you want to continue?': '有一项或多项操作将用文件替换目录或用目录替换文件。\n'
                                                                                                                                                                   '现有目标项目将被替换。是否继续？',
           'Only selected': '仅同步选中项',
           'Only selected (%d)': '仅同步选中项 (%d)',
           'Open System Settings': '打开系统设置',
           'Open macOS Activity Monitor for system process management': '打开 macOS 活动监视器进行系统进程管理',
           'Open with associated program': '使用系统关联程序打开',
           'Pack files into archive': '将选定文件打包为压缩包',
           'Paths': '路径',
           "Press '/' to activate command mode.": "按 '/' 激活命令模式。",
           'Previous Difference': '上一处差异',
           'Re-check': '重新检查',
           'Refresh network connections': '刷新网络连接',
           'Reverse Directions': '反转方向',
           'SaveFilePosition': '保存光标位置',
           'Scan Anyway': '仍然扫描',
           'Script manager': '脚本管理器',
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
           'Show Message': '显示消息提示',
           'Show Mouse Message': '显示鼠标操作提示',
           'Show Office': '以 Office 文档模式显示',
           'Show Progress Bar': '显示进度条',
           'Show Tab Bar': '显示标签栏',
           'ShowCheckBoxes': '显示复选框',
           'ShowContextMenu': '显示右键上下文菜单',
           'ShowCustomFieldsDialog': '显示自定义列对话框',
           'ShowDifferences': '显示差异',
           'ShowExtendedView': '显示扩展视图',
           'ShowMessage': '显示消息提示',
           'ShowMouseMessage': '显示鼠标操作提示',
           'ShowProgressBar': '显示进度条',
           'ShowTabBar': '显示标签栏',
           'Sort descending': '降序排序',
           'Source:': '源:',
           'Start Synchronization': '开始同步',
           'Stretch Image': '拉伸图像',
           'Stretch Only Large': '仅拉伸大图',
           'Swap focus between panels (alias)': '在双面板间切换焦点 (别名)',
           'Synchronize Directories': '同步目录',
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
           'View in Activity Monitor…': '在活动监视器中查看…',
           'Wrap Text': '自动换行',
           '[Warning: %d paths permission denied]': '[警告: %d 个路径权限不足]',
           'file': '个文件',
           'item': '个项目',
           'macOS Native (Stylish)': 'macOS 原生精致风格',
           'will be overwritten': '将被覆盖',
           '⚠ Full Disk Access not granted. Some folders may be inaccessible. Go to Tools → Grant Filesystem Access… to fix this.': '⚠ '
                                                                                                                                    '未授予完全磁盘访问权限，部分文件夹可能无法访问。请前往“工具”→“授予文件系统访问权限…”进行设置。'},
 'zh_TW': {'&About Editor': '關於編輯器(&A)',
           '&Deep Scan': '深入掃描(&D)',
           '&Go to Line...': '移至行(&G)...',
           '&License & Registration...': '授權與註冊(&L)...',
           '&Line Numbers': '行號(&L)',
           '&Quick Search': '快速搜尋(&Q)',
           '&Reload / Revert': '重新載入 / 還原(&R)',
           '&Reset Zoom': '重設縮放(&R)',
           '2x HD Upscale': '2倍超高畫質放大',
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
           'Color:': '顏色:',
           'Coming soon': '即將推出',
           'Confidential Stamp': '機密印章',
           'Config Directory Hot List': '設定常用路徑收藏夾',
           'Configure AI Provider': '設定 AI 服務商',
           'Configure Directory Hotlist': '設定路徑收藏夾',
           'Configure Toolbar...': '設定工具列...',
           'Confirm overwrite of existing files': '確認覆蓋現有檔案',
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
           'Copy Left -> Right (%d %s)': '從左複製到右 (%d %s)',
           'Copy Left To Right': '從左側複製到右側',
           'Copy Right -> Left (%d %s)': '從右複製到左 (%d %s)',
           'Copy Right To Left': '從右側複製到左側',
           'Copy Same Panel': '在同側面板內複製',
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
           'Default Directions': '預設方向',
           'Delete Selected': '刪除選取項目',
           'Delete from Left (%d %s)': '從左側刪除 (%d %s)',
           'Delete from Right (%d %s)': '從右側刪除 (%d %s)',
           'Delete on Left (-X)': '在左側刪除 (-X)',
           'Dir/File Conflict Warning': '資料夾/檔案衝突警告',
           'Directory History.\n\nShortcut: Alt+Down': '目錄歷史記錄。\n\n快捷鍵: Alt+Down',
           'Directory Hotlist': '路徑收藏夾',
           'Directory Hotlist (reorder by drag & drop)': '路徑收藏夾 (支援拖曳調整順序)',
           'Disconnect Google Drive': '中斷 Google 雲端硬碟連線',
           'Disconnect from Google Drive': '中斷 Google 雲端硬碟',
           'Do you really want to close all tabs?': '確定要關閉所有分頁嗎？',
           'Double-click to edit': '按兩下編輯文字',
           'Elevated Operation': '提升權限操作',
           'Enter text to filter the current panel.\n\nType letters to quickly jump to matching files.': '輸入文字以篩選目前面板。\n'
                                                                                                         '\n'
                                                                                                         '鍵入字元可快速跳至符合檔案。',
           'Enter watermark text...': '輸入浮水印文字...',
           'Equal to Opposite Panel Path.\n\nShortcut: Ctrl+=': '與對側面板路徑相同。\n\n快捷鍵: Ctrl+=',
           'Error loading image': '載入圖片出錯',
           "Execute system commands directly.\n\nUse 'cd' to quickly change the panel's directory.\nUse UP/DOWN arrows for command history.": '直接執行系統指令。\n'
                                                                                                                                              '\n'
                                                                                                                                              '使用 '
                                                                                                                                              "'cd' "
                                                                                                                                              '可快速變更面板目錄。\n'
                                                                                                                                              '按上下方向鍵瀏覽指令歷史紀錄。',
           'Existing:': '已存在:',
           'FOR AUDIT ONLY / 仅供审核使用': 'FOR AUDIT ONLY / 僅供審核使用',
           'File Details': '檔案詳細資訊',
           'Filter': '篩選',
           'Filter failed: %s': '濾鏡處理失敗: %s',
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
           "Image '%s' has unsaved changes.\nDo you want to save before closing?": "圖片 '%s' 存在未儲存的變更。\n是否在關閉前儲存？",
           'Image Editor': '圖片編輯器',
           'Image Watermark': '圖片浮水印',
           'Images (*.png *.jpg *.jpeg *.bmp *.svg)': '圖片檔案 (*.png *.jpg *.jpeg *.bmp *.svg)',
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
           'Keyboard reference': '鍵盤快速鍵速查表',
           'Keyboard shortcuts help': '鍵盤快速鍵說明',
           'Last Difference': '最後一處差異',
           'Light': '淺色模式',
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
           'One or more operations replace a directory with a file or a file with a directory.\nExisting target items will be replaced. Do you want to continue?': '有一項或多項操作將以檔案取代資料夾或以資料夾取代檔案。\n'
                                                                                                                                                                   '現有目標項目將被取代。是否繼續？',
           'Only selected': '僅同步選取項目',
           'Only selected (%d)': '僅同步選取項目 (%d)',
           'Opacity:': '不透明度:',
           'Open System Settings': '開啟系統設定',
           'Open macOS Activity Monitor for system process management': '開啟 macOS 活動監視器進行系統程序管理',
           'Open with associated program': '使用系統關聯程式開啟',
           'Overwrite': '覆蓋',
           'Pack files into archive': '將所選檔案打包為壓縮檔',
           'Paths': '路徑',
           'Permission Denied': '存取遭拒',
           'Placement:': '位置:',
           'Portrait Beautify': '人像美化',
           'Presets:': '預設:',
           "Press '/' to activate command mode.": "按 '/' 啟用指令模式。",
           'Previous Difference': '上一處差異',
           'Proportional': '等比例',
           'Re-check': '重新檢查',
           'Rectangle': '矩形',
           'Redo': '重做',
           'Refresh network connections': '重新整理網路連線',
           'Removal Tools:': '消除工具:',
           'Remove Watermark': '去除浮水印',
           'Reset': '重設',
           'Resize Image': '調整尺寸',
           'Reverse Directions': '反轉方向',
           'Rotate Left': '向左旋轉',
           'Rotate Right': '向右旋轉',
           'Run as Administrator': '以管理員身分執行',
           'SAMPLE / 示例水印': 'SAMPLE / 範例浮水印',
           'Save As': '另存為',
           'Save Image As': '圖片另存為',
           'SaveFilePosition': '儲存游標位置',
           'Scale:': '縮放:',
           'Scan Anyway': '仍然掃描',
           'Script manager': '指令稿管理員',
           'Select Area': '選擇區域',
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
           'Show Message': '顯示訊息提示',
           'Show Mouse Message': '顯示滑鼠操作提示',
           'Show Office': '以 Office 文件模式顯示',
           'Show Progress Bar': '顯示進度列',
           'Show Tab Bar': '顯示分頁列',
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
           'Size:': '大小:',
           'Smart Box': '智慧框選',
           'Soft Enhance': '柔和增強',
           'Sort descending': '降冪排序',
           'Source:': '來源:',
           'Start Synchronization': '開始同步',
           'Straighten:': '傾斜校正:',
           'Stretch Image': '拉伸影像',
           'Stretch Only Large': '僅拉伸大圖',
           'Swap focus between panels (alias)': '在雙面板間切換焦點 (別名)',
           'Synchronize Directories': '同步目錄',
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
           'View in Activity Monitor…': '在活動監視器中檢視…',
           'W:': '寬:',
           'Watermark': '浮水印',
           'Width:': '線寬:',
           'Wrap Text': '自動換行',
           'Zoom In': '放大',
           'Zoom Out': '縮小',
           '[Warning: %d paths permission denied]': '[警告: %d 個路徑權限不足]',
           'file': '個檔案',
           'item': '個項目',
           'macOS Native (Stylish)': 'macOS 原生精緻風格',
           'will be overwritten': '將被覆蓋',
           '⚠ Full Disk Access not granted. Some folders may be inaccessible. Go to Tools → Grant Filesystem Access… to fix this.': '⚠ '
                                                                                                                                    '未授予完整磁碟取用權限，部分資料夾可能無法存取。請前往「工具」→「授予檔案系統存取權限…」進行設定。'}}

