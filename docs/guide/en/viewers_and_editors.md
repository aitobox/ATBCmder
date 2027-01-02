# Chapter 4: Universal Lister & Built-in Editors

In orthodox dual-panel file management, speed depends heavily on inspection velocity. Launching heavyweight integrated development environments (IDEs) or bloated desktop applications just to verify a checksum, check a configuration line, crop a screenshot, or inspect a PDF creates cognitive friction and window clutter.

ATBCmder solves this by providing a unified, multi-engine viewing and editing subsystem directly built into the application core. Whether you need a real-time inline preview while moving through folders, a deep byte-level forensic analysis in Hex mode, an audio player that continues playing in the background while you organize files, or an atomic, syntax-aware code editor, ATBCmder gives you instant keyboard control.

---

## 1. Visual Quickstart: Immediate File Inspection & Editing

ATBCmder divides file inspection and modification into two distinct paradigms:

1. **Opposing Panel Quick View (`Cmd+Q` / `Ctrl+Q`)**: Embeds a live, debounced preview directly inside the inactive panel without spawning any separate windows.
2. **Dedicated Universal Lister (`F3`) & Internal Editor (`F4`)**: Opens independent, non-modal windows supporting specialized format engines, full-text search, media playback, and syntax highlighting.

```
┌────────────────────────────────────────────────────────────────────────────────────────┐
│  ACTIVE PANEL (File Navigation)                     INACTIVE PANEL (Quick View)        │
│  /Users/brain/Projects/atbcmder/src                 [Quick View Preview: main.py]      │
├──────────────────────────────────────────────┬───┬─────────────────────────────────────┤
│  Name                         Size   Date    │   │ 0001: """                           │
│  ▸ [..]                              --:--   │ Q │ 0002: Main application entry point  │
│  ✔ main.py                    8.4 KB 15:10   │ U │ 0003: """                           │
│  ● config.xml                12.1 KB 14:20   │ I │ 0004: import sys                    │
│  ● hero_banner.png          248.5 KB 09:12   │ C │ 0005: from PySide6.QtWidgets import │
│  ● sample_invoice.pdf       512.0 KB 11:30   │ K │ 0006:     QApplication              │
│  ● release_theme.mp3          4.2 MB 16:45   │   │                                     │
│  ● firmware_dump.bin          1.0 MB 10:00   │ V │ [UTF-8] [Python] [LF] [Line 1/140]  │
├──────────────────────────────────────────────┴───┴─────────────────────────────────────┤
│   [Cmd+Q / Ctrl+Q] Toggle Quick View    [F3] Universal Lister    [F4] Internal Editor  │
└────────────────────────────────────────────────────────────────────────────────────────┘
```

### Dual-Matrix Inspection & Editing Cheat Sheet

| Action | macOS Shortcut | Classic Commander Key | Command ID | Description |
| :--- | :--- | :--- | :--- | :--- |
| **Toggle Quick View** | `Cmd+Q` / `⌘Q` | `Ctrl+Q` | `cm_QuickView` | Opens live preview in opposing panel. |
| **Universal Lister** | `F3` / `Fn+F3` | `F3` | `cm_View` | Opens selected item in Universal Lister. |
| **Internal Editor** | `F4` / `Fn+F4` | `F4` | `cm_Edit` | Opens Code Editor for text, Image Editor for graphics or Office Editor for Office files. |
| **Create & Edit New File** | `Shift+F4` / `⇧F4` | `Shift+F4` | `cm_EditNew` | Prompts for name and opens editor. |
| **Switch Panel Focus** | `Tab` / `⇥` | `Tab` | `cm_SwitchPanel` | Switches focus; flips Quick View symmetrically. |
| **Hex View Mode** | `2` | `2` | — *(Lister)* | Toggles byte-level hexadecimal inspection in Lister. |
| **Text View Mode** | `1` | `1` | — *(Lister)* | Returns Lister to formatted plain text mode. |
| **Word Wrap Toggle** | `Alt+W` / `⌥W` | `Alt+W` | — *(Lister/Editor)* | Toggles soft line wrapping in Lister and Editor. |
| **Line Numbers Toggle**| `Alt+L` / `⌥L` | `Alt+L` | — | Toggles left gutter line numbers. |
| **Live Log Tail Mode** | `F5` / `Fn+F5` | `F5` | — | Streams newly appended log entries in real time. |
| **Background Audio** | `Background` Button | — | — | Docks audio playback into panel status strip. |
| **Configure Associations**| Configuration Menu | — | `cm_FileAssoc` | Configures file extensions and helper tools. |

---

## 2. Quick View Panel (`Cmd+Q` / `Ctrl+Q` / `cm_QuickView`)

The **Quick View Panel** is one of the most powerful workflows in orthodox file managers. Rather than opening and closing floating windows as you inspect a folder containing hundreds of items, Quick View transforms the inactive panel into an embedded, contextual viewport.

![Quick View Panel](images/quick_view_panel.png)  
*Figure 4.1: Quick View embedded in the opposing panel displaying live syntax-highlighted code alongside directory navigation.*

### 2.1 The Dual-Panel Preview Advantage

To activate Quick View:

1. Navigate to any file or directory in the active panel.
2. Press **`Cmd+Q`** (`⌘Q`) on macOS or **`Ctrl+Q`** (`cm_QuickView`).
3. The opposing panel instantly switches from its normal directory listing to the **Quick View Container** (`QuickViewContainer`), rendering the contents of the item under your cursor.
4. Pressing `Cmd+Q` or `Ctrl+Q` again closes the preview and restores the opposing panel's previous tab and folder listing without losing your place.

### 2.2 100ms Debounced Real-Time Updating

When holding down the `Up` or `Down` arrow keys to rapidly scroll through a folder of thousands of files, standard file previewers often freeze the user interface or trigger intense disk thrashing.

ATBCmder solves this through an internal **100-millisecond single-shot debounce timer** (`_quick_view_timer`):

- As you navigate rapidly across rows, the active file path is staged in memory.
- The heavy file loading, syntax parsing, and thumbnail rendering only trigger once your cursor pauses on an item for at least 100ms.
- Scrolling remains perfectly smooth at 60+ frames per second, even when browsing multi-gigabyte media directories or raw disk dumps.

### 2.3 Symmetric Focus Flip on `Tab`

A common issue in dual-panel managers is losing your preview when switching panels. In ATBCmder, Quick View features **Symmetric Focus Flipping**:

- If Quick View is active on the Right Panel and you press **`Tab`** to switch active focus to the Right Panel:
  1. The Right Panel immediately restores its normal file table so you can interact with files.
  2. Quick View automatically and seamlessly flips to the Left Panel, displaying a live preview of whatever file is highlighted in the Right Panel.
- This maintains an uninterrupted navigation and inspection loop regardless of which panel you are working in.

### 2.4 Intelligent Content Routing

The Quick View Container dynamically detects file extensions, MIME signatures, and raw byte headers to select the optimal preview engine:

| Content Type | Extensions / Signatures | Embedded Preview Engine |
| :--- | :--- | :--- |
| **Source Code & Text** | `.py`, `.rs`, `.cpp`, `.c`, `.h`, `.js`, `.ts`, `.html`, `.css`, `.json`, `.xml`, `.yaml`, `.md`, plain text heuristics | `TextPanel` with Pygments syntax highlighting and line numbers. |
| **Raster & Vector Images**| `.png`, `.jpg`, `.jpeg`, `.webp`, `.svg`, `.bmp`, `.gif`, `.ico`, `.tiff`, `.avif`, `.heic`, `.psd`, `.psb` | `ImagePanel` with smooth downsampling and aspect ratio preservation. |
| **PDF Documents** | `.pdf` | `PdfPanel` with native `PySide6.QtPdf` page rendering (Fit to Width). |
| **Audio & Video Media** | `.mp3`, `.wav`, `.flac`, `.aac`, `.m4a`, `.ogg`, `.mp4`, `.mkv`, `.mov`, `.avi`, `.webm` | `MediaPanel` with muted audio preview and playback controls. |
| **Tabular Data** | `.csv`, `.tsv`, `.xlsx`, `.xlsm`, `.xlsb`, `.xls`, `.ods` | `SpreadsheetPanel` with read-only table grid and column auto-sizing. |
| **Documents & E-Books** | `.docx`, `.odt`, `.rtf`, `.epub`, `.fb2` | `DocumentPanel` / `EpubPanel` rich-text document renderer. |
| **Database Files** | `.sqlite`, `.sqlite3`, `.db` | `SqlitePanel` with schema browser and table data viewer. |
| **Certificates** | `.pem`, `.crt`, `.cer`, `.der`, `.csr`, `.p12`, `.pfx` | `CertificatePanel` with validity, names, fingerprints and the issuer chain. |
| **Patches** | `.diff`, `.patch` | `DiffPanel` with a file list and coloured changes. |
| **HTTP Archives** | `.har` | `HarPanel` with a request table, waterfall and message details. |
| **Torrents** | `.torrent` | `TorrentPanel` with metadata, trackers and the file tree. |
| **Numeric Arrays** | `.npy`, `.npz` | `ArrayPanel` with statistics and a paged value table. |
| **AI Model Weights** | `.safetensors`, `.gguf` | `ModelHeaderPanel` with parameters, tensors and metadata. |
| **Python Bytecode & Pickles** | `.pyc`, `.pkl`, `.pickle` | `BytecodePanel` with a static instruction listing. |
| **Maps & GPS Tracks** | `.geojson`, `.gpx`, `.kml` | `GeoPanel` with an offline drawing, distance and elevation. |
| **Structured & Binary Data** | `.jsonl`, `.toml`, `.plist`, `.msgpack`, `.cbor`, `.bson` | `DataPanel` with a tree, a table and a filter. |
| **Calendars & Contacts** | `.ics`, `.vcf` | `CalendarPanel` and `ContactPanel` with a list and a card. |
| **Subtitles** | `.srt`, `.vtt`, `.ass`, `.ssa` | `SubtitlePanel` with times, speakers and text. |
| **reStructuredText** | `.rst` | `MarkdownPanel` with outline, zoom and search. |
| **Programs & Libraries** | ELF, Mach-O, PE (`.exe`, `.dll`) and WebAssembly files, recognized by content | `ExecutablePanel` with architecture, sections, libraries, imports and exports. |
| **Data Files** | `.parquet`, `.arrow`, `.feather`, `.duckdb`, `.h5`, `.hdf5` | `DatasetPanel` with tables, columns and one page of rows at a time. Needs an optional package. |
| **3D Models** | `.stl`, `.obj`, `.ply`, `.glb`, `.gltf` | `MeshPanel` with measurements and a wireframe. Needs an optional package. |
| **Archives** | `.zip`, `.tar`, `.gz`, `.bz2`, `.xz`, `.zst`, `.lz4`, `.7z`, `.rar`, `.deb`, `.rpm` | `ArchiveInspectorPanel` displaying uncompressed member hierarchies. |
| **Comic Books** | `.cbz`, `.cbr`, `.cb7`, `.cbt` | `ComicPanel` with one or two pages and keyboard paging. |
| **Email & Mailboxes** | `.eml`, `.emlx`, `.msg`, `.mbox` | `EmailPanel`, and `MailboxPanel` with a message list. |

### 2.5 Metadata Property Fallback (`QuickViewPropertiesWidget`)

When you highlight a directory or a file format that cannot be rendered as text or media, ATBCmder automatically switches to the **Properties Fallback View** (`QuickViewPropertiesWidget`):

```
┌────────────────────────────────────────────────────────┐
│  📁 release_builds                                     │
│  /Volumes/ExternalSSD/Projects/release_builds          │
├────────────────────────────────────────────────────────┤
│  Metadata                                              │
│    Full Path:      /Volumes/ExternalSSD/...            │
│    Size:           Directory (or 148,290,112 bytes)    │
│    Last Modified:  2026-09-06 14:10:22                 │
│    Last Accessed:  2026-09-06 15:02:18                 │
├────────────────────────────────────────────────────────┤
│  Permissions (UNIX)                                    │
│    Octal Mode: 0755                                    │
│    Owner:  [✔] Read  [✔] Write  [✔] Execute            │
│    Group:  [✔] Read  [ ] Write  [✔] Execute            │
│    Others: [✔] Read  [ ] Write  [✔] Execute            │
├────────────────────────────────────────────────────────┤
│  Checksums / Stats                                     │
│    Contents: 42 files, 8 folders                       │
│    MD5:      Calculating... ➔ 8f14e45fceea167a...      │
│    SHA256:   Calculating... ➔ 3a491d90bc1f4201...      │
└────────────────────────────────────────────────────────┘
```

- **Header Card**: Displays the high-resolution system icon, file name, and parent path.
- **File Metadata**: Shows exact byte size, human-readable size (`KB`, `MB`, `GB`, `TB`), modification timestamp (`mtime`), and access timestamp (`atime`).
- **UNIX Permission Matrix**: Displays the 4-digit octal permission mode (e.g. `0755`, `0644`) alongside a read-only 3x3 checkbox matrix for Owner, Group, and Others (`rwx`).
- **Asynchronous Background Hashes**: For files, an asynchronous background thread (`HashWorker`) computes MD5 and SHA-256 cryptographic hashes without blocking the interface. For directories, it scans and reports the aggregate count of nested files and subfolders.

### 2.6 Files on Servers and in Cloud Storage

Quick View also shows files on FTP, SFTP, WebDAV and SMB servers, in cloud storage, and inside archives.

- The download starts once the cursor rests on a file, and shows its progress with a **Cancel** button. It does not hold up the folder listing or other previews.
- Files over 16 MB wait for a click on **Download File**. Set `remote_preview_mb` in the `viewer` section of the configuration to change the limit.
- `F3` asks before it downloads more than 100 MB (`remote_confirm_mb`).
- If the connection fails, the preview says why and offers **Retry**.
- The temporary copy is deleted when you move on.

---

## 3. Universal Lister (`F3` / `Fn+F3` / `cm_View`)

While Quick View is optimized for fast previews within the dual-panel window, the **Universal Lister** (`F3` / `Fn+F3` / `cm_View`) opens a dedicated, top-level non-modal window (`UniversalViewerDialog`). Multiple Universal Lister windows can be open simultaneously, allowing you to compare documents side-by-side or keep logs streaming on secondary displays.

### Top Quick-Action Toolbar

The Lister features an integrated quick-action toolbar providing rapid access to view modes, navigation, and display settings:

```
[Text (1)] [Hex (2)] [Wrap (Alt+W)] [Line Numbers (Alt+L)] [Tail (F5)] | [◀ Prev (P)] [Next ▶ (N)] | [🔍 Search (Ctrl+F)] [Go to Line (Ctrl+G)] | [Open in System (Ctrl+O)] [Fullscreen (F11)]
```

- **Text Mode (`1`) / Hex Mode (`2`)**: Instantly toggle between decoded character display and raw byte inspection.
- **Word Wrap (`Alt+W` / `⌥W`)**: Toggles soft word wrapping for long lines.
- **Line Numbers (`Alt+L` / `⌥L`)**: Toggles the line numbering gutter.
- **Tail Mode (`F5`)**: Automatically scrolls and captures newly written log data in real time.
- **Previous File (`P`) / Next File (`N`)**: Navigates to the adjacent file in the parent folder's file table without closing the viewer window.
- **Find (`Ctrl+F` / `Cmd+F`)**: Opens the docked bottom search bar.
- **Go to Line (`Ctrl+G` / `Cmd+G`)**: Prompts for a line number to jump directly to target code.
- **Open in System (`Ctrl+O` / `Cmd+O`)**: Hands the file off to the macOS system default application (e.g. Preview, Safari, or Xcode).
- **Fullscreen (`F11` / `Alt+Enter`)**: Maximizes the Lister window to fill the display.
- **Copy**: The Copy button and the **File** menu copy the full path (`Shift+Cmd+C` / `Ctrl+Shift+C`), the name (`Option+Cmd+C` / `Ctrl+Alt+C`), all text (`Shift+Cmd+T` / `Ctrl+Shift+T`) or the file details (`Shift+Cmd+I` / `Ctrl+Shift+I`). The details hold size and dates plus what the panel found out, for example the camera data of a photo or the author of a book. For a remote file, the address is copied, not the path of the temporary copy.
- **Compare with Opposite Panel (`Shift+Cmd+D` / `Ctrl+Shift+D`)**: Shows the differences between the viewed file and the file under the cursor of the other panel. The tooltip says why when there is nothing to compare with.

### Same Keys in Every Panel

Find, Find Next, zoom, copy, full screen, `N` / `P`, `1` / `2` / `3`, `F4` and `Esc` work the same in all panels. The copy, find and zoom keys also work in Quick View after a click into the preview. See [Keyboard Shortcuts](keyboard_shortcuts.md) for the full list.

| Panel | Find | Zoom | Edit (`F4`) |
|---|:---:|:---:|:---:|
| Text and hex, data (JSON, YAML, TOML, XML), Markdown, reStructuredText, notebooks, patches | ✓ | ✓ | ✓ |
| Documents, spreadsheets, e-mail | ✓ | ✓ | ✓ |
| PDF, presentations, books (EPUB, Kindle), mailboxes, compiled Python | ✓ | ✓ | |
| Images | | ✓ | ✓ |
| Fonts, comics, 3D models | | ✓ | |
| Maps, HTTP archives, calendars, contacts, subtitles | ✓ | | ✓ |
| Databases, archives, model files, programs, data files | ✓ | | |
| Certificates | | | ✓ |
| Audio and video, arrays, torrents | | | |

---

### 3.1 Domain 1: Documents & Structured Books

ATBCmder embeds specialized layout engines for structured documents, slide decks, electronic books, and formatted text, eliminating the need to wait for external office suites to launch.

#### Microsoft Office Files (`OfficeViewerPanel`)
Pressing `F3` on a Word, Excel, PowerPoint or RTF file shows it with the embedded ATBOffice engine, laid out as it prints:

- **Formats**: `.docx`, `.docm`, `.dotx`, `.dotm`, `.rtf`, `.xlsx`, `.xlsm`, `.xltx`, `.xltm`, `.xls`, `.xlt`, `.pptx`, `.pptm`, `.ppsx`, `.ppsm`, `.potx` and `.potm`.
- **Search, Zoom & Copy**: The search bar steps through the matches of the whole document, workbook or deck.
- **Protected Files**: ATBCmder asks for the password. If you cancel, **Unlock…** asks again. Passwords are never stored.
- **Edit**: Press `F4` to open the file in the [Office Editor](#43-basic-office-editor-officeeditordialog).

Quick View, OpenDocument and Apple iWork files, older binary `.doc` and `.ppt` files, and very large files (over 50 MB, or 30 MB for workbooks) use the lightweight panels described below.

#### 3.1.1 Word & Rich Text Documents (`DocumentPanel`)
When pressing `F3` on Microsoft Word (`.docx`, `.doc`), Rich Text (`.rtf`), or OpenDocument (`.odt`) files, ATBCmder engages `DocumentPanel`:

![Word Document Viewer](images/word_document_viewer.png)  
*Figure 4.2: Built-in Word and rich text document viewer with multi-page navigation and zoom.*

- **Document Page Cards**: Renders structured pages on centered paper cards (`.doc-page`) with crisp typography and margins matching modern word processor layouts.
- **Formatting Preservation**: Preserves paragraph hierarchies, bold/italic/underline styles, font color variations, unordered and numbered lists, and inline hyperlinks.
- **Complex Table & Embedded Image Rendering**: Parses complex multi-column table grids with bordered cell spacing and renders embedded inline raster illustrations.
- **OpenDocument Text**: `.odt` files are read directly on every platform, with headings, lists, tables, pictures, foot notes, alignment, and colors that suit the current theme.
- **Apple Pages**: `.pages` files show the preview that Pages stores in them, on macOS and Linux. Numbers and Keynote files work the same way.
- **Page Zoom & Search**: Granular page zoom controls (`Ctrl++` / `Ctrl+-` or zoom spin box) and integrated in-document search bar (`ViewerSearchBar`).

#### 3.1.2 Presentation Slide Decks (`PresentationPanel`)
For Microsoft PowerPoint presentations (`.pptx`, `.ppt`), ATBCmder launches `PresentationPanel`:

- **Slide Card Reader**: Each slide is extracted and formatted as a distinct, shadowed presentation card (`.slide-card`), letting you review content sequentially.
- **Slide Selector Strip**: A visual navigation drawer lists all slides with thumbnail indices, allowing you to jump instantly to any slide in a 100-slide deck.
- **OpenDocument Slides**: `.odp` decks keep lists, tables, and pictures, and text boxes that stand side by side stay side by side.
- **Slide Search**: Press `Cmd+F` to search slide titles, bullet points, speaker notes, and callout text blocks across the entire deck.

#### 3.1.3 PDF Document Viewer (`PdfPanel`)
Powered natively by `PySide6.QtPdf` and `QPdfView`, ATBCmder embeds an enterprise-grade PDF reader:

![PDF Viewer](images/pdf_viewer.png)  
*Figure 4.3: Integrated PDF Viewer featuring bookmarks outline, page thumbnail strip, in-document search, and reading themes.*

- **Continuous Multi-Page Scrolling**: Seamlessly scroll across hundreds of pages in multi-page mode (`QPdfView.PageMode.MultiPage`), or switch to single-page and two-page book spread views.
- **Document Sidebar**:
  - *Outline / Bookmarks Tree*: Click any chapter or section heading in the PDF table of contents (`QPdfBookmarkModel`) to jump directly to that section.
  - *Page Thumbnails Strip*: Visually scan layout and graphic elements via the vertical thumbnail list (`PdfThumbnailList`).
  - *Search*: Lists every match with its page and the words around it. Click a line to go there.
  - *Details*: Lists attachments, annotations, and form fields with their values. Click an annotation to go to its page, or select an attachment and press **Extract** to save it. This page needs the optional Python package `pypdf` (`pip install "atbcmder[pdf-search]"`).
- **Books and Manga**: With **Dual View** on, **Cover Offset** shows the first page alone, as in a printed book. **Right to Left** swaps the two pages and the arrow keys. Both are remembered for each file.
- **Text Selection**: Drag to select text, also across pages; double-click selects a word. `Cmd+C` / `Ctrl+C` copies.
- **In-Document Search & Highlighting**: Press `Cmd+F` to search text across the document. Matches are highlighted on-screen with real-time occurrence indexing (`Match 3 of 28`). Jump between occurrences with `Enter` or `Shift+Enter`.
- **Reading Themes**:
  - *Normal*: Standard document paper rendering.
  - *Inverted Night Mode*: Inverts RGB pixel luminance (`InvertColorEffect`) for comfortable reading in dark environments without eye strain.
  - *Sepia Warmth*: Soft warm tone reducing blue light emission during extended document review.
- **Security & Encryption**: Seamlessly prompts for passwords on encrypted PDF files via `PdfPasswordDialog` and inspects creator/producer metadata via `PdfPropertiesDialog`.

#### 3.1.4 EPUB eBooks (`EpubPanel`)
Managing technical documentation, manuals, or digital books in EPUB format (`.epub`) is native to ATBCmder:

![EPUB eBook Reader](images/epub_ebook_reader.png)  
*Figure 4.4: Built-in EPUB eBook reader with chapter navigation and adjustable typography.*

- **Dual-Engine Architecture**: Employs a high-fidelity WebEngine renderer (`QWebEngineView` with `EpubUrlSchemeHandler` for rich CSS styling and SVG vector illustrations) with an automatic fallback to `QTextBrowser` on minimal environments.
- **Table of Contents Sidebar**: Displays nested chapter trees (`QTreeView`), allowing one-click jumping between book chapters and appendices.
- **Typography & Font Scaling**: Dynamically scale reading text size via the bottom toolbar font slider.
- **Reading Comfort Themes**: Instant toggling between Light, Dark, and Sepia color palettes.
- **No Waiting Between Chapters**: The next chapter is prepared in the background while you read.
- **Bookmarks**: Press `Alt+B` / `⌥B` or use the bookmark button to mark the current place; its menu lists all bookmarks of the book. Bookmarks and the last reading position are remembered for each book.
- **Built In**: EPUB and FictionBook (`.fb2`) files open without any additional package. Kindle books (`.mobi`, `.azw3`) need an [optional package](#3514-formats-that-need-an-optional-package). Copy-protected (DRM) books cannot be shown.

#### 3.1.5 Markdown Documents (`MarkdownPanel`)
For README files, technical notes, and developer documentation (`.md`, `.markdown`):

![Markdown Viewer with TOC Outline](images/markdown_viewer_toc.png)  
*Figure 4.5: Markdown reader displaying rendered content alongside interactive Outline Table of Contents.*

- **GitHub-Flavored Markdown (GFM)**: Renders headers, blockquotes, horizontal rules, task lists (`- [x]`), and multi-column tables.
- **Code Block Syntax Styling**: Automatically formats fenced code blocks (```python, ```bash, ```json) with distinct background shading, monospaced typography, and syntax coloring.
- **Callouts**: Quotes that start with `[!NOTE]`, `[!TIP]`, `[!IMPORTANT]`, `[!WARNING]` or `[!CAUTION]` appear as colored boxes.
- **Formulas and Diagrams**: LaTeX math between `$…$` or `$$…$$` appears as readable text with Greek letters, superscripts and symbols. It is an approximation, not full typesetting. Mermaid, PlantUML and Graphviz blocks show their source with a caption.
- **Local Pictures**: Relative images load in the background. Only pictures inside the surrounding Git project, or else inside the folder of the document, are read; nothing is loaded from the internet.
- **Following Outline**: The outline marks the heading you are reading.
- **Long Documents**: The beginning appears while the rest is still loading. Files larger than about 1 MB are shown in parts, with **Previous Part** and **Next Part** below the text. The outline, links, search and export always cover the whole document.
- **Export**: Save the document as HTML or PDF. A PDF is written in the background, and **Cancel** stops it.
- **reStructuredText**: `.rst` files open the same way. Directives that read other files or insert raw HTML are switched off. Markup that only documentation generators understand, such as `toctree`, is shown as text.

---

### 3.2 Domain 2: Data, Tables & Developer Runtimes

For technical users, data analysts, and software engineers, ATBCmder provides instant, offline data inspection tools that eliminate the overhead of external database clients or spreadsheet applications.

#### 3.2.1 High-Performance Spreadsheets (`SpreadsheetPanel`)
Opening large CSV files or multi-sheet Excel workbooks in heavy office suites can take 10–20 seconds. ATBCmder’s `SpreadsheetPanel` renders them instantly:

![Excel Spreadsheet and Data Preview](images/xls_viewer.png)  
*Figure 4.6: High-performance Excel spreadsheet preview in Universal Lister with multi-sheet tabs and frozen coordinates.*

- **Format Support**: Microsoft Excel (`.xlsx`, `.xlsm`, `.xlsb`, `.xls`), OpenDocument (`.ods`), Comma-Separated Values (`.csv`), and Tab-Separated Values (`.tsv`).
- **Multi-Sheet Tabs**: Workbooks with multiple sheets feature a bottom tab bar (`QTabBar`), enabling rapid switching between data sheets.
- **CSV and TSV Files of Any Size**: Files over 5 MB stay on disk. The first rows appear at once while an index of the row positions is built in the background, and rows are read as you scroll.
- **Filters**: **Filter rows…** looks in all cells. **Column Filters** adds conditions for single columns: *contains*, *equals*, *is empty*, and *is not empty*. All of them have to be met. **Reset All** shows every row in file order again.
- **Sorting**: Sort with the buttons, or right-click a column header. The same order a second time restores the file order. The first row always stays on top, and row numbers still tell a row's place in the file. CSV files with more than 3 million rows cannot be sorted.
- **Selection Statistics**: The status bar shows count, non-empty cells, sum, average, minimum, and maximum of the selected cells, also for whole columns of a large file.
- **Export**: Save the rows on show as CSV, JSON, or Markdown. A large file is written in the background; closing the file or **Cancel** stops the export and removes the unfinished file.
- **Frozen Column & Row Headers**: Standard spreadsheet coordinates (`A, B, C...` and `1, 2, 3...`) remain pinned during scrolling for clear orientation.
- **Clipboard TSV Export**: Select any cell range and press **`Cmd+C`** (`⌘C`) to copy data formatted as clean Tab-Separated Values ready for pasting into code, Slack, or terminal pipes.
- **Fast Search**: Press `Cmd+F` to search cell contents across all columns with real-time cell focus.

#### 3.2.2 SQLite Database Browser (`SqlitePanel`)
Inspect SQLite databases (`.sqlite`, `.sqlite3`, `.db`) directly without external GUI clients:

![SQLite Database Viewer](images/sqlite_database_viewer.png)  
*Figure 4.7: SQLite database inspector browsing table schema, row records, and indices.*

- **Object Tree & Overview**: The left sidebar lists tables, views, indexes, and triggers with row counts; expand a table to see its columns and keys. **Database Overview** shows file facts, ranks tables by row count, and runs an integrity check on demand. Large tables first show an estimate such as `~2,500,000`, which the exact number replaces once they are counted.
- **Filtering & Sorting**: Combine visual conditions, or switch to **WHERE** and type a SQL expression. Click a header to sort, and `Shift`-click further headers to sort by several columns. **Columns** hides the ones you do not need.
- **Search**: `Cmd+F` / `Ctrl+F` finds rows in the current table. `Cmd+Shift+F` / `Ctrl+Shift+F` searches every table; double-click a match to open its row.
- **Foreign Keys**: `Cmd`-click or `Ctrl`-click a linked value to open the referenced row, then use the back button to return.
- **Inspector**: **Details** opens a side panel with the current row as a form, the cell as text, JSON, image, or hex, and statistics for its column.
- **SQL Console**: Strictly read-only, with completion, formatting, `EXPLAIN QUERY PLAN`, history, and pinned favorites. Press `Cmd+Return` / `Ctrl+Return` to run.
- **Export Data**: Save the filtered table, the selected rows, or query results as CSV, JSON, SQL, or Markdown, or copy cells as tab-separated text. Tables are written in the background, and **Cancel** removes the unfinished file.

**Editing cells.** Databases open read-only. In the F3 viewer (not in Quick View), click **Read-Only** to unlock editing for tables whose rows can be identified. Changes stay pending, and can be previewed as SQL or undone, until you choose **Save Changes**. They are then written in a single transaction; if another program changed one of those cells meanwhile, nothing is written. Primary keys and generated columns stay locked, and rows cannot be added or deleted.

#### 3.2.3 Jupyter Notebooks (`NotebookPanel`)
Review data science experiments, machine learning runs, and Python analysis notebooks (`.ipynb`):

- **Zero-Server Native Rendering**: Parses JSON notebook structures completely offline without requiring an active Jupyter or JupyterLab server daemon.
- **Folding**: Click the arrow above a cell to fold it to one line. Outputs of more than 40 lines are cut after 20 lines, with a link to show the rest. The context menu folds or unfolds everything, and a search unfolds all text first.
- **Python Scripts with Cells**: A `.py` file divided by `# %%` comments (VS Code, Spyder, PyCharm, Jupytext) opens as a notebook. Press `1` for the plain source text.
- **Interactive Outputs**: Plotly, Bokeh, Vega and ipywidgets need a running browser. The viewer shows their saved picture, or their text with a note.
- **Card-Based Cell Layout**:
  - *Markdown Cells*: Rendered into clean typography with headings, bold text, and lists.
  - *Code Cells*: Formatted with syntax-highlighted Python code, line numbers, and cell execution badges (e.g. `[1]`, `[14]`).
  - *Output Blocks*: Displays console output streams, error tracebacks, and inline base64-encoded charts and graphs (PNG/SVG).

#### 3.2.4 Code & Plain Text Viewing (`TextPanel`)
The primary text inspection engine is optimized for high-speed browsing and huge data dumps:

![Text File Viewer](images/text_file_viewer.png)  
*Figure 4.8: High-performance plain text and source code viewer with syntax highlighting.*

- **Chunked 64 KB Loader (`FileLoaderWorker`)**: Reads large files in 64 KB blocks with automatic newline boundary snapping, preventing thread freezing and UTF-8 multibyte character corruption.
- **Pygments Syntax Highlighting**: Over 150 programming and configuration languages supported with dynamic Light/Dark mode adaptation.
- **Dynamic Encoding Switcher**: Statistical charset detection (`chardet`) with status bar manual switching between UTF-8, GB18030, Big5, Shift-JIS, Windows-1252, and ISO-8859-1.
- **Live Tail Mode (`F5`)**: Engage `FileTailWatcher` to stream appending log lines in real time, matching UNIX `tail -f`. Press `F5` again to pause.
- **Log Filters**: Logs are recognised by their content: time stamps with a severity, syslog lines, or one JSON object per line. Lines are coloured by severity, and the buttons above the text show how many errors, warnings, info and debug lines there are. Click a button to hide or show its lines. A stack trace stays with the message above it.
- **White Space, Bookmarks and Sections**: These are in the context menu of the text, and on keys:

| Keys | Action |
|---|---|
| `Alt+I` / `⌥I` | Show or hide marks for spaces, tabs and line ends |
| `Alt+B` / `⌥B` | Toggle a bookmark on the current line |
| `Alt+N`, `Alt+P` / `⌥N`, `⌥P` | Go to the next or previous bookmark |
| `Alt+J`, `Alt+K` / `⌥J`, `⌥K` | Go to the next or previous heading or definition; in logs, the next or previous problem |

#### 3.2.5 Raw Hex Byte Inspection (`2` / Hex Mode)
When inspecting binaries, firmware dumps, compiled libraries, or corrupted files:

- **Files of Any Size**: Only the rows on screen are read from the file, so a disk image of many gigabytes opens at once and uses at most 4 MB of memory for its content.
- **Search**: `⌘F` / `Ctrl+F` searches the whole file for text, or for bytes written as `4D 5A` or `0x4D5A`.
- **Selection**: Drag, or hold `Shift` with the arrow keys. `⌘C` / `Ctrl+C` copies the bytes as hex; the context menu also copies them as text.
- **16-Byte Hex Grid**: Displays 8, 12 or 16-digit hex offset addresses, depending on the file size, 16 hexadecimal bytes split into two 8-byte visual columns, and printable ASCII text on the right (`.` for control bytes).
- **Auto-Hex Detection**: If null bytes (`\x00`) are detected within the first 1 KB of a file, ATBCmder automatically switches to Hex mode to prevent terminal garble.

#### 3.2.6 Structured Data (`DataPanel`)
JSON, JSONL/NDJSON, YAML, TOML, XML and property lists open as a tree of keys and values.

- **Binary Data**: MessagePack (`.msgpack`), CBOR (`.cbor`) and BSON (`.bson`) files open in the same views. Several documents in one file become a list. Bytes are shown as hexadecimal digits with their number, dates in ISO format. These files are read-only.
- **Table**: When the file or the selected node is a list of objects, **Table** shows it with one column per key. Click a column header to sort up, down, or not at all. Double-click a row to see that record as a tree.
- **Large JSONL Files**: Files over 5 MB open directly as a table. Records are read from the file as you scroll, so there is no size limit.
- **Filter**: Type words to find them in keys and values, or an expression in the style of JSONPath or jq. A mistake in an expression is reported with its position.

| Expression | Result |
|---|---|
| `$.items[*].name` | The name of each item |
| `$..price` | Every price, at any depth |
| `$.items[?(@.price < 10)]` | Items that cost less than 10 |
| `.level == "error" and .ms > 500` | Records of a list or JSONL file for which this is true |
| `.items[] \| select(.name =~ "^a") \| .price` | Prices of the items whose name starts with "a" |

- **Syntax Errors**: If a file cannot be parsed, the message names the line and column, and **Go to Line** marks the place in the source.
- **Source and Copying**: **Raw Source** shows the formatted file, and **Minify** removes its white space (up to 500,000 characters). The context menu copies a node's value, path, or whole subtree as JSON or YAML.

---

### 3.3 Domain 3: Media & System Assets

ATBCmder includes hardware-accelerated media players, graphics viewers, and typography inspectors built directly into the core.

#### 3.3.1 Image Viewer (`ImagePanel`)
Press `F3` on any supported image format (`.png`, `.jpg`, `.webp`, `.svg`, `.gif`, `.bmp`, `.ico`, `.tiff`, `.avif`, `.heic`, `.psd`, `.psb`):

![Image Viewer](images/image_viewer_window.png)  
*Figure 4.9: Integrated Image Viewer with interactive canvas zoom, rotation, and EXIF metadata extraction.*

- **Interactive Canvas**: Smooth mouse wheel zooming anchored to cursor position (`SmoothPixmapTransform`), 1:1 pixel inspection, Fit to Window, and hand drag panning. From 800 % on, a grid separates the pixels.
- **RAW Photos**: Files such as `.cr2`, `.nef`, `.arw`, `.dng`, `.raf`, `.orf`, and `.rw2` show the camera's own preview at once. Press **RAW** to develop the sensor data instead, where the system can do it or the optional Python package `rawpy` is installed.
- **HEIC on Linux**: needs the optional Python package `pillow-heif`. The viewer names the package if it is missing. macOS needs no extra package.
- **Photoshop Files**: `.psd` and `.psb` files show the flattened picture stored in them. Press **Layers** for the layer tree with visibility, opacity, blend mode and size.
- **True Colors**: Embedded ICC profiles such as Adobe RGB, Display P3, and CMYK are converted for the screen.
- **Compare**: Shows another picture of the folder beside the current one, or both under a slider (**Split**). Zooming and panning move both. Press `Esc` to leave.
- **Print**: `Cmd+P` / `Ctrl+P` prints the picture, fitted to the page.
- **EXIF Telemetry Inspector**: Clicking **EXIF Info** extracts camera metadata: make, model, lens focal length, exposure time, aperture, ISO, and GPS coordinates.
- **Checkerboard Transparency Scene (`CheckerboardScene`)**: Transparent alpha channels in PNG, WebP, and SVG images are rendered over an industry-standard gray-and-white checkerboard grid.

#### 3.3.2 Audio Player & Background Playback Mode (`AudioPlayerDialog`)
Play podcasts, sound effects, or music collections while you work:

![Audio Player](images/audio_player.png)  
*Figure 4.10: Integrated Audio Player featuring ID3 tag parsing, album artwork, and drag-and-drop playlist management.*

- **Supported Formats**: MP3, FLAC, WAV, AAC, M4A, OGG, and AIFF with mutagen ID3 tag and cover artwork extraction.
- **Background Playback Mode**: Click the **Background** button in the player. The player window docks into a compact **mini-player controller** in the Right Panel's background operations bar (`bg_ops_container`):
  - Displays currently playing track title and artist.
  - Interactive playback buttons: Previous (`⏮`), Play/Pause (`▶` / `⏸`), and Next (`⏭`).
  - Music plays uninterrupted while you browse files, run batch renames, or sync folders.
  - Pressing `F3` on additional audio files in the file panel automatically appends them to the running playlist!

![Music Player in Panel](images/music_player_window.png)  
*Figure 4.11: Background mini-player embedded directly in the panel operations bar.*

#### 3.3.3 Hardware-Accelerated Video Player (`MediaPanel`)
For video files (`.mp4`, `.mkv`, `.mov`, `.avi`, `.webm`):

![Video Player](images/video_player_window.png)  
*Figure 4.12: Hardware-accelerated Video Player with floating on-screen display (OSD) controls.*

- **Zero-Overhead Decoding**: Powered by `QtMultimedia` utilizing macOS VideoToolbox and Apple Silicon GPU acceleration.
- **Auto-Fading OSD Controls**: Floating timeline scrubber, volume slider, and playback controls fade out during playback.
- **Subtitle & Track Switching**: Switch between embedded audio streams and external subtitle files (`.srt`, `.vtt`).
- **Chapters**: The chapters of MP4, MOV, M4A, MKV, and WebM files are marked on the timeline. The chapter button lists them with their times; click one to jump there.
- **Timeline Preview**: Point at the timeline of a video to see a small picture of that moment.
- **Lyrics**: If an `.lrc` file with the same name lies beside a song, or the song contains lyrics, they appear next to the cover. The current line is highlighted; click a line to jump to it.
- **Waveform**: Songs show their loudness over time. Click or drag in it to seek. It is calculated after the music has started.
- **Codec Line**: In a wide window, the controls show the codecs, the bit rate, and the active tracks. `HW` means that the graphics hardware decodes the video, `SW` that the processor does. Press `I` for all details.
- **Fullscreen Mode**: Press **`F11`** or double-click to enter fullscreen; press `Esc` to return.

#### 3.3.4 Font Typography Inspector (`FontPanel`)
Preview system and design fonts (`.ttf`, `.otf`, `.woff`, `.woff2`, `.ttc`):

- **Waterfall Size Previews**: Renders preview text across standard design point sizes: 12, 16, 20, 24, 32, 48, and 64 pt.
- **Custom Test String**: Enter custom strings to test specific character kerning and punctuation.
- **Sample Texts**: Choose ready-made texts in 17 languages, or letter pairs that reveal the kerning. Languages that the font has no letters for are disabled.
- **Glyph Grid**: Filter by character, code point or name, or jump straight to a Unicode block.
- **Compare**: The Compare tab shows the same text in this font and in an installed font or a second font file, with their proportions. Two versions of the same font can be compared too.
- **WOFF2**: macOS unpacks `.woff2` fonts itself. Elsewhere the packages `fonttools` and `brotli` are needed (`pip install fonttools brotli`).
- **Bilingual Pangrams**: Default preview displays complete bilingual pangrams: *"The quick brown fox jumps over the lazy dog 1234567890 敏捷的棕狐跃过懒狗"*.

---

### 3.4 Domain 4: System Archives & Communications

#### 3.4.1 In-Lister Archive Inspector (`ArchivePanel`)
While pressing `Enter` opens archives directly in the file panel via Archive VFS, pressing **`F3`** on an archive (`.zip`, `.tar`, `.7z`, `.tar.gz`, `.tar.bz2`, `.tar.xz`, `.tar.zst`, `.tar.lz4`) opens the **Archive Inspector**:

- Inspect internal directory hierarchies, member counts, uncompressed byte sizes, compressed byte sizes, and compression ratios in a fast, read-only tree view.
- **What Is Inside**: A bar shows which kinds of files take up the space. The buttons below it, and the minimum size next to them, filter the list.
- **Archives Inside Archives**: Double-click a `.tar.gz`, `.whl` or other archive in the list to open it in the same window. The row at the top leads back. At most 5 levels and 512 MB in total are unpacked, to a temporary folder that is removed afterwards.

#### 3.4.2 Email Archive Viewer (`EmailPanel`)
For saved email communications and message archives (`.eml`, Apple Mail `.emlx`, Outlook `.msg`):

- **RFC 2047 MIME Header Decoding**: Accurately decodes international sender names, dates, CC recipients, and email subjects.
- **Visual Header Card**: Formats email headers into a clean metadata card.
- **Rich Body Toggle**: Switch between formatted HTML email bodies and raw plain text.
- **Sender Checks**: Badges show the results of `SPF`, `DKIM` and `DMARC` that the receiving mail server wrote into the message. Only the topmost entry counts, because a sender can forge those below it. A message file can still be edited afterwards, so the badges are a hint and not proof.
- **Real Link Destinations**: Hovering over a link names the site it really leads to, and warns when the link text shows another address.
- **Export to PDF**: Saves the message with its header as a PDF file.
- **Attachment Extraction**: Lists all embedded attachments with file sizes and provides a **"Save Attachment As..."** button to extract files directly to disk.

#### 3.4.3 Mailboxes (`MailboxPanel`)

- Lists sender, subject and date of every message in an `.mbox` file; the list can be sorted and filtered. Only the selected message is read, so large mailboxes stay light on memory.

#### 3.4.4 Linux Packages

- `.deb` and `.rpm` files open in the archive inspector with the files they install. A card above shows version, architecture, maintainer, requirements and description.

#### 3.4.5 Comic Books (`ComicPanel`)

- `Left` and `Right` turn the page, `Space` and `Page Down` scroll first, `Home` and `End` jump to the ends. **Fit Width** and **Dual View** change the layout. Pages are read from the archive one at a time, and right-to-left books are recognised from `ComicInfo.xml`.

### 3.5 Domain 5: Security, Network & Development Files

All of these viewers only read: nothing is downloaded, unpacked or executed. Press `1`, `2` or `3` to switch between the preview, plain text and hex.

#### 3.5.1 Certificates (`CertificatePanel`)

- Shows subject, issuer, validity, alternative names, key, signature algorithm, serial number, and SHA-256 and SHA-1 fingerprints. Badges mark certificates that have expired or expire within 30 days.
- A PEM bundle is arranged as a chain, each certificate below its issuer.
- Encrypted `.p12` and `.pfx` containers ask for their password after you click **Unlock…**. The password is not stored, and private keys are never shown.

#### 3.5.2 Patches (`DiffPanel`)

- Lists every changed file with its added and removed lines; click one to jump to it. `]` and `[` move to the next and previous change.
- Recognizes renames, copies, binary files and merge diffs. Press `F4` to edit the patch.

#### 3.5.3 HTTP Archives (`HarPanel`)

- Requests can be sorted and filtered, and a waterfall shows when each one ran. Select a request for its headers, cookies, query, timings and bodies. JSON bodies are formatted.

#### 3.5.4 Torrents (`TorrentPanel`)

- Shows the InfoHash, size, pieces, trackers and the folders and files of the content.

#### 3.5.5 Numeric Arrays (`ArrayPanel`)

- Shows shape, type and statistics, and any two-dimensional slice of the values. Arrays are mapped from disk, so size hardly matters. Statistics of arrays with more than a million values come from an evenly spread sample.
- Arrays with pickled Python objects are refused, because loading them could run code.

#### 3.5.6 AI Model Weights (`ModelHeaderPanel`)

- Reads only the header of `.safetensors` and `.gguf` files: architecture, parameter count, data types, every tensor, and the metadata.

#### 3.5.7 Python Bytecode and Pickles (`BytecodePanel`)

- Lists instructions without importing, unpickling or running anything. For pickles it also names the functions and classes that loading would import.
- `.pyc` files of other Python versions show their header only.

#### 3.5.8 Maps and GPS Tracks (`GeoPanel`)

- Draws tracks, routes, areas and waypoints from the file alone, without map tiles or network access. Shows distance, elevation range and gain, and the coordinates of the selected feature.

#### 3.5.9 Calendars and Contacts (`CalendarPanel`, `ContactPanel`)

- `.ics` files list their events and tasks in order of time. The card below shows start and end in your own time zone, the original zone when it differs, how the event repeats, place, organizer, attendees and description.
- `.vcf` files list their contacts. The card shows the photo stored in the file, phone numbers, e-mail and postal addresses, organization, birthday and notes. Photos that are only linked are not loaded from the internet.

#### 3.5.10 Subtitles (`SubtitlePanel`)

- `.srt`, `.vtt`, `.ass` and `.ssa` files appear as a table with start, end, duration, speaker or style, and text. Type in the filter to find a line. **Show Formatting Tags** shows the text with its formatting codes.

#### 3.5.11 Programs and Libraries (`ExecutablePanel`)

- `F3` on a Linux, macOS or Windows program, a library (`.so`, `.dylib`, `.dll`) or a WebAssembly module shows its format, architecture, entry point and protections such as PIE, NX or ASLR. The type is recognized by content, so files without an extension work too.
- The other tabs list sections, needed libraries, imports and exports. Type in the filter to find a symbol. macOS files for several processors have a list to choose the architecture.
- Signer, identifier, entitlements and version details are shown where the file has them. The signature itself is **not verified**.
- The file is only read, never started. Press `2` for the raw bytes. `Enter` works as before.

#### 3.5.12 Data Files (`DatasetPanel`)

- Parquet, Arrow, Feather, DuckDB and HDF5 files open read-only. Only the rows of the current page are read, so files of many gigabytes open at once.
- **Columns** lists types, and for Parquet also compression, sizes, empty values, minimum and maximum. **Overview** has the number of rows and what the file says about itself.
- HDF5 files list all arrays with their path. Links to other files are not followed.

#### 3.5.13 3D Models (`MeshPanel`)

- `.stl`, `.obj`, `.ply`, `.glb` and `.gltf` files show a wireframe with the number of vertices and faces, size, surface area, volume, materials and nodes.
- Drag to turn the model, `Shift`+drag to move it, use the wheel to zoom, or press the arrow keys. **Front**, **Side**, **Top** and **3D** choose a view.
- Models with very many edges are drawn simplified; the numbers are exact.

#### 3.5.14 Formats that Need an Optional Package

These packages are not part of the application. If one is missing, the viewer names it; press `2` for the raw bytes. They can be added to an installation from source:

| Files | Extra | Packages |
|---|---|---|
| `.parquet`, `.arrow`, `.feather`, `.duckdb`, `.h5`, `.hdf5` | `viewer-data` | `pyarrow`, `duckdb`, `h5py` |
| `.iso` | `viewer-iso` | `pycdlib` |
| `.stl`, `.obj`, `.ply`, `.glb`, `.gltf` | `viewer-3d` | `trimesh` |
| `.mobi`, `.azw3` | `viewer-mobi` | `mobi` |
| `.heic` on Linux | `heif` | `pillow-heif` |
| RAW photos on Linux | `raw` | `rawpy` |

```bash
pip install -e ".[viewer-data,viewer-iso,viewer-3d]"
```

- `F3` lists the files of a disc image (`.iso`) like an archive. `Enter` opens the image with the system, as before.
- Kindle books with copy protection cannot be shown.
- DjVu files (`.djvu`) are not supported. Their usual decoder is licensed under the GPL, so support would have to be an optional package as well.

---

## 4. Internal Editors: Dual-Mode Architecture (`F4` / `Fn+F4` / `cm_Edit`)

ATBCmder features an intelligent **Editor Dispatch Engine**:

- **When cursor is on text, code, or configuration files**: Pressing `F4` opens the **Internal Code Editor** (`EditorWindow`).
- **When cursor is on image files (`.png`, `.jpg`, `.webp`, `.bmp`, `.svg`)**: Pressing `F4` automatically launches the **Dedicated Image Editor** (`ImageEditorDialog`)!
- **When cursor is on a Microsoft Office file**: Pressing `F4` opens the **Basic Office Editor** (`OfficeEditorDialog`).

To create and edit a brand-new file from scratch in the active folder, press **`Shift+F4`** (`cm_EditNew`). ATBCmder prompts you for a file name (e.g. `deploy.sh` or `docker-compose.yml`), initializes the file, and immediately opens it in the editor.

---

### 4.1 Internal Code Editor (`EditorWindow`)

```
┌────────────────────────────────────────────────────────────────────────────────────────┐
│  Edit: /Users/brainzhang/Projects/atbcmder/scripts/deploy.sh [*]                       │
├────────────────────────────────────────────────────────────────────────────────────────┤
│  [💾] [📄] [🔄] │ [↩] [↪] │ [🔍] [📝] │ [↩ Wrap] [123 Lines] │ [🔍+] [🔍-] [1:1]       │
├──────┬─────────────────────────────────────────────────────────────────────────────────┤
│ 0001 │ #!/usr/bin/env bash                                                             │
│ 0002 │ set -euo pipefail                                                               │
│ 0003 │                                                                                 │
│ 0004 │ echo "Deploying ATBCmder release bundle..."                                     │
│ 0005 │ TARGET_DIR="/opt/atbcmder"                                                      │
│ 0006 │ if [ ! -d "$TARGET_DIR" ]; then                                                 │
│ 0007 │     mkdir -p "$TARGET_DIR"                                                      │
│ 0008 │ fi                                                                              │
├──────┴─────────────────────────────────────────────────────────────────────────────────┤
│  Find: [deploy                  ]  Replace: [release                  ] [Match 1 of 3] │
│  [Aa] Match Case   [\b] Whole Word   [.*] RegEx   [Find Next] [Replace] [Replace All]  │
├────────────────────────────────────────────────────────────────────────────────────────┤
│  Line 5, Col 12 | 8 lines | UTF-8 | LF (UNIX) | Bash Shell | [Modified *]              │
└────────────────────────────────────────────────────────────────────────────────────────┘
```

![Code and Text File Editor](images/text_file_editor.png)  
*Figure 4.13: Dedicated internal text editor featuring search/replace bar and line numbering.*

![Markdown Source Editor](images/markdown_source_editor.png)  
*Figure 4.14: Internal editor editing Markdown files with live syntax highlighting and quick tools.*

#### Modern Vector Action Toolbar

The editor header features a sleek vector action toolbar with high-DPI squircle icons and dual-shortcut tooltips:

| Action | Icon | macOS Shortcut | Classic Key | Tooltip & Function |
| :--- | :--- | :--- | :--- | :--- |
| **Save** | `💾` | `Cmd+S` / `⌘S` | `Ctrl+S` | Saves modifications atomically to disk (`.tmp` staging). |
| **Save As** | `📄` | `Shift+Cmd+S` / `⇧⌘S` | `Ctrl+Shift+S` | Prompts for target directory and new file name. |
| **Reload** | `🔄` | `Cmd+R` / `⌘R` | `Ctrl+R` | Discards unsaved changes and reloads file from disk. |
| **Undo** | `↩` | `Cmd+Z` / `⌘Z` | `Ctrl+Z` | Reverts the most recent text modification. |
| **Redo** | `↪` | `Shift+Cmd+Z` / `⇧⌘Z` | `Ctrl+Y` | Re-applies the previously undone modification. |
| **Find** | `🔍` | `Cmd+F` / `⌘F` | `Ctrl+F` | Docks the incremental search bar at the bottom. |
| **Replace** | `📝` | `Option+Cmd+F` / `⌥⌘F`| `Ctrl+H` | Docks the search and replace bar. |
| **Word Wrap** | `↩ Wrap` | `Option+W` / `⌥W` | `Alt+W` | Toggles soft text wrapping at window edge. |
| **Line Numbers**| `123 Lines`| `Option+L` / `⌥L` | `Alt+L` | Toggles left-gutter line numbering. |
| **Zoom In** | `🔍+` | `Cmd++` / `⌘+` | `Ctrl++` | Increases editor font size. |
| **Zoom Out** | `🔍-` | `Cmd+-` / `⌘-` | `Ctrl+-` | Decreases editor font size. |
| **Reset Zoom** | `1:1` | `Cmd+0` / `⌘0` | `Ctrl+0` | Resets font scaling back to default 100%. |

#### Core Code Editor Capabilities
- **Pygments Syntax Highlighting**: Recognizes over 150 programming, scripting, and configuration formats with automatic language detection from file extensions and shebang lines.
- **Dynamic Line Number Gutter**: Left margin dynamically expands to accommodate line numbers with visual alignment.
- **Smart Auto-Indentation & Block Indent**: Pressing `Enter` carries forward indentation whitespace; select blocks and press `Tab` to indent or `Shift+Tab` to unindent.
- **Soft Word Wrap (`Alt+W` / `⌥W`)**: Wraps long lines at window boundaries without inserting hard newline breaks.
- **Zoom Controls**: Scale typography effortlessly using `Cmd++` (`⌘+`), `Cmd+-` (`⌘-`), or reset with `Cmd+0` (`⌘0`).

#### Interactive Find & Replace Bar (`EditorReplaceBar`)
Pressing **`Cmd+F`** (`⌘F`) or **`Cmd+Option+F`** (`⌥⌘F`) docks the Find & Replace bar at the bottom:

- Real-time incremental search with occurrence indexing (`Match 4 of 19`).
- Search flags: Case Sensitive (`[Aa]`), Whole Word (`[\b]`), and Python Regular Expressions (`[.*]`).
- Batch actions: **Replace** (current occurrence) and **Replace All** (entire document).

#### Status Bar & Atomic Save Protection
- **Telemetry**: Displays line, column, total line count, encoding selector (`UTF-8`, `GBK`, `ISO-8859-1`, etc.), and newline convention (`LF` vs `CRLF`).
- **Dirty State Badge**: A prominent `*` indicator appears in the title bar and status bar whenever unsaved edits exist.
- **Atomic Save Protection**: When pressing `Cmd+S`, ATBCmder stages writes to a temporary file (`.tmp.atbcmder_*`) on the same volume, syncs disk buffers, and executes an atomic POSIX replace (`os.replace`). This guarantees the target file is never left half-written or corrupted if power is interrupted, a network drive hiccups, or storage exhausts mid-save.
- **Symlink Preservation**: If the file being edited is a symbolic link, ATBCmder writes directly to the resolved target destination rather than replacing the symlink with a regular file, keeping link structures intact across project builds and system configurations.

---

### 4.2 Dedicated Image Editor (`ImageEditorDialog`)

When you press **`F4`** on any graphic or screenshot, ATBCmder opens the comprehensive **Image Editor**:

![Dedicated Image Editor](images/image_editor.png)  
*Figure 4.15: Built-in Image Editor with crop aspect ratios, canvas rotation, and transformation controls.*

#### Interactive Canvas & Transforms
- **Checkerboard Background (`CheckerboardScene`)**: Transparent graphics are rendered over a clean gray-and-white grid, ensuring alpha borders are clearly visible.
- **Rotation & Flipping**: Rotate 90° clockwise/counter-clockwise, fine-tune arbitrary leveling angles, or mirror horizontally and vertically.
- **Zoom & Panning**: Smooth zooming with cursor tracking and hand drag navigation.

#### Cropping with Aspect Ratio Presets
- Drag canvas handles to define crop boundaries.
- Switch between **Freeform**, **1:1 Square** (avatars/app icons), **4:3 Classic**, and **16:9 Cinema** aspect ratios. Press `Enter` to apply.

#### Vector Annotations
- **Rectangles & Circles**: Highlight interface elements with custom border widths and palette colors.
- **Directional Arrows**: Draw sharp vector callout arrows.
- **Freehand Pen**: Sketch freehand corrections or signatures directly onto the canvas.
- **Text Stamps**: Add typography with customizable fonts, sizes, colors, and subtle drop shadows.

#### Privacy Redaction (Mosaic / Blur)
Need to share a screenshot containing confidential tokens, customer names, or phone numbers?

- Select the **Mosaic / Blur** tool.
- Drag a selection box over the sensitive information.
- ATBCmder applies variable-radius pixelation or Gaussian blur, securely redacting sensitive data before export.

#### Watermark Module
Apply professional ownership branding using 4 preset placements:

- **Tiled (`tiled`)**: Angled, repeating watermark pattern covering the entire canvas (ideal for confidential drafts).
- **Stamp (`stamp`)**: Distinct authentication stamp placed in the lower-right corner.
- **Banner (`banner`)**: Horizontal semi-transparent branding banner running across the canvas.
- **Single Logo (`single`)**: Freely positionable single logo or text watermark with opacity slider.

---

### 4.3 Basic Office Editor (`OfficeEditorDialog`)

Press **`F4`** on a Word, Excel, PowerPoint or RTF file to change it without leaving ATBCmder:

- **Editing**: Undo and redo, cut, copy and paste, bold, italic, underline, alignment and zoom. Documents and presentations also have font and size boxes; workbooks have the formula bar and sheet tabs.
- **Saving**: `Cmd+S` / `Ctrl+S` saves in place and keeps the password of a protected file. `Cmd+Shift+S` / `Ctrl+Shift+S` saves under a new name.
- **Older Workbooks**: `.xls` files open for editing but are saved as an `.xlsx` copy.
- **Full ATBOffice**: The bar above the document links to [office.aitobox.com](https://office.aitobox.com). When ATBOffice is installed, **Open in ATBOffice** opens the file there.

An external editor you set for a file type still takes precedence.

---

### 4.4 Seamless Round-Trip VFS Editing (Remote & Archives)

The most powerful aspect of ATBCmder's editor subsystem is its **Universal VFS Integration**:

- Whether you press `F4` on a shell script stored on a remote SFTP server, a configuration file inside an AWS Nextcloud WebDAV mount, or a screenshot inside a nested `.zip` archive (`vfs://`):
  1. ATBCmder downloads the file asynchronously to a secure temporary sandbox.
  2. The file opens in `EditorWindow`, `ImageEditorDialog` or `OfficeEditorDialog`.
  3. When you press `Cmd+S`, ATBCmder intercepts the save event, synchronizes the modified file, and automatically streams the updated data back over SFTP/SMB or engages `RepackWorker` to repack the archive!
  4. Upon closing the editor, temporary cache files are scrubbed cleanly. You never have to manually unpack, edit, and re-upload files.

---

## 5. ⚡ Pro Tips & Deep Dive

Master these advanced features to maximize your inspection and editing efficiency.

### Pro Tip 1: Dynamic Audio Queue Ingest with `F3`

When you have the Audio Player running in **Background Playback Mode** while browsing your music collection, you do not need to reopen the dialog to queue more music:

1. Highlight one or more audio files in either file panel.
2. Press **`F3`** (or `Fn+F3`).
3. ATBCmder detects that an audio player instance is already active and automatically **appends the selected tracks** to the running playlist (`append_tracks`) without interrupting the currently playing track.

### Pro Tip 2: Custom File Associations (`cm_FileAssoc`)

By default, pressing `F3` opens the Universal Lister and `F4` opens the internal Code Editor. However, you can map specific file extensions to external desktop applications or custom shell commands using the **File Associations Manager** (`cm_FileAssoc`):

Navigate to **Configuration ➔ Configuration of File Associations**:

- You can map extensions (e.g. `*.rs`, `*.py`, `*.psd`) to custom actions.
- **Internal Commands**: Bind to internal commander actions (e.g. `cm_View`, `cm_Edit`).
- **External Shell Commands with Token Substitution**:
  - `%f` ➔ Replaced by the absolute file path (e.g. `/Users/brain/main.rs`).
  - `%d` ➔ Replaced by the parent directory path (e.g. `/Users/brain`).
  - `%n` ➔ Replaced by the file name without extension (e.g. `main`).
  - `%e` ➔ Replaced by the file extension without dot (e.g. `rs`).

*Example external association for Rust files:*
```bash
code --goto %f
```

### Pro Tip 3: Live Tail Mode (`F5`) for DevOps Logs

When debugging local server daemons, Docker containers, or build scripts, open the log file in Universal Lister (`F3`) and press **`F5`**:

- Engages the `FileTailWatcher` daemon.
- Lister automatically scrolls to the bottom and streams newly appended lines to the screen in real time, matching the behavior of UNIX `tail -f`.
- You can keep search filters active while tailing to highlight errors as they occur.

### Pro Tip 4: Arbitrary Offset Streaming for Multi-Gigabyte Files

If you need to inspect a 20 GB database dump or disk image, do not attempt to open it in a standard editor. In ATBCmder’s Universal Lister:

- Use **Go to Line (`Ctrl+G`)** or jump slider controls.
- The underlying `FileLoaderWorker` uses direct binary file pointer seeks (`fh.seek(offset)`), reading only the exact 64 KB block required to render the view.
- You can inspect arbitrary sectors of a multi-terabyte volume instantaneously with zero memory overhead.

---

## 6. Step-by-Step Practical Recipes

### Recipe 1: Inspecting & Redacting a Sensitive Screenshot

**Goal**: You captured a screenshot containing confidential API tokens or customer information and need to redact it before uploading it to a public issue tracker.

```
Step 1: Highlight screenshot.png in the active panel and press F3 (Universal Lister).
Step 2: On the top toolbar, click "Edit Image" to launch the Image Editor.
Step 3: Select the "Mosaic / Blur" tool from the tool palette.
Step 4: Click and drag a selection rectangle over the API token to pixelate the text.
Step 5: Select the "Crop" tool, frame the relevant portion of the window, and press Enter.
Step 6: Click "Save" (Cmd+S) to overwrite, or "Save As" to create screenshot_redacted.png.
Step 7: Press Esc to close the editor; your clean image is ready in the file panel.
```

---

### Recipe 2: Live Log Monitoring & Hex Forensic Inspection

**Goal**: A background process is failing with an encoding error. You need to watch the log live and inspect raw bytes around a malformed sequence.

```
Step 1: Highlight server.log in the active panel and press F3.
Step 2: Press F5 to activate Tail Mode. Watch incoming live log entries stream past.
Step 3: When the error appears, press F5 again to pause tailing.
Step 4: Press Ctrl+F and search for the error code (e.g. "0xEF").
Step 5: Press 2 on your keyboard to switch into Hex Mode.
Step 6: Inspect the exact 16-byte hexadecimal dump to examine unprintable control characters.
Step 7: Press 1 to return to formatted text mode, or Esc to close.
```

---

### Recipe 3: Rapid Source Code Creation & Git Staging

**Goal**: Create a new shell script in your current project repository, set up standard bash headers, and prepare it for execution without leaving ATBCmder.

```
Step 1: In the active directory, press Shift+F4 (cm_EditNew).
Step 2: In the dialog prompt, type "build_release.sh" and press Enter.
Step 3: The Internal Code Editor opens immediately with an empty buffer.
Step 4: Type your script. Notice that auto-indent automatically indents loops and if-blocks:
        #!/usr/bin/env bash
        set -euo pipefail
        echo "Building binaries..."
Step 5: Press Cmd+S (⌘S) to save the file atomically to disk.
Step 6: Press Cmd+W (⌘W) to close the editor.
Step 7: With build_release.sh highlighted in the panel, press Alt+Enter (cm_SetFileProperties).
Step 8: Check the "Execute" permission for Owner (chmod +x) and press Enter.
```

---

## 7. Safety & System Alerts

> [!WARNING]
> **External Modification Watchers**  
> If an open file is modified or truncated by an external application while you are working in the Internal Editor (`F4`), ATBCmder displays an external change conflict warning before saving. Always choose **Reload** to inspect the latest disk version, or **Save As** to preserve your local modifications in a separate file.

> [!IMPORTANT]
> **Binary File Safety: Text vs. Hex Mode**  
> Opening an unknown binary file in Text Mode and saving it back to disk can permanently corrupt the file due to UTF-8 decoding replacements (`\ufffd`). ATBCmder’s Universal Lister is read-only by default, ensuring your binary files are never accidentally overwritten during inspection.

> [!CAUTION]
> **Quick View Performance on Remote Network Shares**  
> When browsing high-latency remote servers (FTP, SFTP, or WebDAV) with Quick View (`Cmd+Q`) active, previewing massive remote video or archive files will trigger remote streaming. If network bandwidth is limited, toggle Quick View off (`Cmd+Q`) to browse directory trees at full speed.

> [!TIP]
> **macOS Function Key Accessibility**  
> On modern Apple MacBooks and Magic Keyboards, function keys (`F1`-`F12`) are mapped by default to hardware controls (brightness, media playback). To trigger `F3` or `F4`, hold the **`Fn`** key (e.g. `Fn+F3`, `Fn+F4`). Alternatively, enable **"Use F1, F2, etc. keys as standard function keys"** in macOS *System Settings ➔ Keyboard ➔ Keyboard Shortcuts ➔ Function Keys*.

---

## 8. Dual-Matrix Keyboard Reference Table

| Functional Area | Action Description | macOS Shortcut | Classic Commander Key | Command ID |
| :--- | :--- | :--- | :--- | :--- |
| **Quick View** | Toggle Opposing Panel Preview | `Cmd+Q` / `⌘Q` | `Ctrl+Q` | `cm_QuickView` |
| **Quick View** | Switch Panel & Flip Preview | `Tab` / `⇥` | `Tab` | `cm_SwitchPanel` |
| **Lister** | Open File in Universal Lister | `F3` / `Fn+F3` | `F3` | `cm_View` |
| **Lister** | Plain Text View Mode | `1` | `1` | — *(Lister)* |
| **Lister** | Raw Hexadecimal View Mode | `2` | `2` | — *(Lister)* |
| **Lister** | Toggle Word Wrap | `Alt+W` / `⌥W` | `Alt+W` | — *(Lister/Editor)* |
| **Lister** | Toggle Line Numbers | `Alt+L` / `⌥L` | `Alt+L` | — *(Lister/Editor)* |
| **Lister** | Toggle Live Log Tail Mode | `F5` / `Fn+F5` | `F5` | — *(Lister)* |
| **Lister** | Previous File in Directory | `P` | `P` | — *(Lister)* |
| **Lister** | Next File in Directory | `N` | `N` | — *(Lister)* |
| **Lister** | Find Text | `Cmd+F` / `⌘F` | `Ctrl+F` | — *(Lister/Editor)* |
| **Lister** | Go to Line Number | `Cmd+G` / `⌘G` | `Ctrl+G` | — *(Lister/Editor)* |
| **Lister** | Open in System Default App | `Cmd+O` / `⌘O` | `Ctrl+O` | — *(Lister)* |
| **Lister** | Fullscreen Toggle | `F11` / `Fn+F11` | `F11` | `cm_FullScreen` |
| **Editor** | Edit Selected File (Code / Image) | `F4` / `Fn+F4` | `F4` | `cm_Edit` |
| **Editor** | Create and Edit New File | `Shift+F4` / `⇧F4` | `Shift+F4` | `cm_EditNew` |
| **Editor** | Save File (Atomic) | `Cmd+S` / `⌘S` | `Ctrl+S` | — |
| **Editor** | Save File As | `Shift+Cmd+S` / `⇧⌘S` | `F12` | — |
| **Editor** | Reload / Revert File | `Cmd+R` / `⌘R` | `Ctrl+R` | — |
| **Editor** | Close Editor Window | `Cmd+W` / `⌘W` | `Esc` | — |
| **Editor** | Find in Document | `Cmd+F` / `⌘F` | `Ctrl+F` | — |
| **Editor** | Find and Replace | `Cmd+Option+F` / `⌥⌘F` | `Ctrl+H` | — |
| **Editor** | Indent Selected Block | `Tab` / `⇥` | `Tab` | — |
| **Editor** | Unindent Selected Block | `Shift+Tab` / `⇧⇥` | `Shift+Tab` | — |
| **Editor** | Zoom In / Out / Reset | `⌘+` / `⌘-` / `⌘0` | `Ctrl++` / `Ctrl+-` / `Ctrl+0` | — |
| **Media** | Background Audio Playback | Click `Background` | — | — |
| **Media** | Append Audio to Playlist | `F3` (when playing) | `F3` | `cm_View` |
| **Config** | File Associations Manager | Configuration Menu | — | `cm_FileAssoc` |

---

<div align="center">
  <p>Ready to automate complex workflows and batch processing?</p>
  <p><strong><a href="power_tools.md">Proceed to Chapter 5: Power Tools & Automation &rarr;</a></strong></p>
</div>
