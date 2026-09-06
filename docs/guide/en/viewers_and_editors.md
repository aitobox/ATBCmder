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
| **Internal Editor** | `F4` / `Fn+F4` | `F4` | `cm_Edit` | Opens selected file in Code Editor. |
| **Create & Edit New File** | `Shift+F4` / `⇧F4` | `Shift+F4` | `cm_EditNew` | Prompts for name and opens editor. |
| **Switch Panel Focus** | `Tab` / `⇥` | `Tab` | `cm_SwitchPanel` | Switches focus; flips Quick View symmetrically. |
| **Hex View Mode** | `2` | `2` | `cm_ViewHex` | Toggles byte-level hexadecimal inspection in Lister. |
| **Text View Mode** | `1` | `1` | — | Returns Lister to formatted plain text mode. |
| **Word Wrap Toggle** | `Alt+W` / `⌥W` | `Alt+W` | `cm_ViewWrap` | Toggles soft line wrapping in Lister and Editor. |
| **Line Numbers Toggle**| `Alt+L` / `⌥L` | `Alt+L` | — | Toggles left gutter line numbers. |
| **Live Log Tail Mode** | `F5` / `Fn+F5` | `F5` | — | Streams newly appended log entries in real time. |
| **Background Audio** | `Background` Button | — | — | Docks audio playback into panel status strip. |
| **Configure Associations**| Configuration Menu | — | `cm_FileAssoc` | Configures file extensions and helper tools. |

---

## 2. Quick View Panel (`Cmd+Q` / `Ctrl+Q` / `cm_QuickView`)

The **Quick View Panel** is one of the most powerful workflows in orthodox file managers. Rather than opening and closing floating windows as you inspect a folder containing hundreds of items, Quick View transforms the inactive panel into an embedded, contextual viewport.

![Quick View Panel](images/快速查看Panel.png)  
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
| **Raster & Vector Images**| `.png`, `.jpg`, `.jpeg`, `.webp`, `.svg`, `.bmp`, `.gif`, `.ico`, `.tiff` | `ImagePanel` with smooth downsampling and aspect ratio preservation. |
| **PDF Documents** | `.pdf` | `PdfPanel` with native `PySide6.QtPdf` page rendering (Fit to Width). |
| **Audio & Video Media** | `.mp3`, `.wav`, `.flac`, `.aac`, `.m4a`, `.ogg`, `.mp4`, `.mkv`, `.mov`, `.avi`, `.webm` | `MediaPanel` with muted audio preview and playback controls. |
| **Tabular Data** | `.csv`, `.tsv`, `.xlsx`, `.xls`, `.ods` | `SpreadsheetPanel` with read-only table grid and column auto-sizing. |
| **Documents & E-Books** | `.docx`, `.odt`, `.rtf`, `.epub` | `DocumentPanel` / `EpubPanel` rich-text document renderer. |
| **Database Files** | `.sqlite`, `.sqlite3`, `.db` | `SqlitePanel` with schema browser and table data viewer. |
| **Archives** | `.zip`, `.tar`, `.gz`, `.bz2`, `.xz`, `.7z` | `ArchiveInspectorPanel` displaying uncompressed member hierarchies. |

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
│    MD5:      Calculating... ➔ 8f14e45fceea167a...     │
│    SHA256:   Calculating... ➔ 3a491d90bc1f4201...     │
└────────────────────────────────────────────────────────┘
```

- **Header Card**: Displays the high-resolution system icon, file name, and parent path.
- **File Metadata**: Shows exact byte size, human-readable size (`KB`, `MB`, `GB`, `TB`), modification timestamp (`mtime`), and access timestamp (`atime`).
- **UNIX Permission Matrix**: Displays the 4-digit octal permission mode (e.g. `0755`, `0644`) alongside a read-only 3x3 checkbox matrix for Owner, Group, and Others (`rwx`).
- **Asynchronous Background Hashes**: For files, an asynchronous background thread (`HashWorker`) computes MD5 and SHA-256 cryptographic hashes without blocking the interface. For directories, it scans and reports the aggregate count of nested files and subfolders.

---

## 3. Universal Lister (`F3` / `Fn+F3` / `cm_View`)

While Quick View is optimized for fast previews within the dual-panel window, the **Universal Lister** (`F3` / `Fn+F3` / `cm_View`) opens a dedicated, top-level non-modal window (`UniversalViewerDialog`). Multiple Universal Lister windows can be open simultaneously, allowing you to compare documents or keep logs open on secondary displays.

### Top Quick-Action Toolbar

The Lister features a top toolbar providing rapid access to view modes, navigation, and display settings:

```
[Text (1)] [Hex (2)] [Wrap (Alt+W)] [Line Numbers (Alt+L)] [Tail (F5)] | [◀ Prev (P)] [Next ▶ (N)] | [🔍 Search (Ctrl+F)] [Go to Line (Ctrl+G)] | [Open in System (Ctrl+O)] [Fullscreen (F11)]
```

- **Text Mode (`1`) / Hex Mode (`2`)**: Instantly toggle between decoded character display and raw byte inspection.
- **Word Wrap (`Alt+W` / `⌥W`)**: Toggles soft word wrapping for long lines.
- **Line Numbers (`Alt+L` / `⌥L`)**: Toggles the line numbering gutter.
- **Tail Mode (`F5`)**: Automatically scrolls and captures newly written log data.
- **Previous File (`P`) / Next File (`N`)**: Navigates to the adjacent file in the parent folder's file table without closing the viewer window.
- **Find (`Ctrl+F` / `Cmd+F`)**: Opens the bottom search bar.
- **Go to Line (`Ctrl+G` / `Cmd+G`)**: Prompts for a line number to jump directly to target code.
- **Open in System (`Ctrl+O` / `Cmd+O`)**: Hands the file off to the macOS system default application (e.g. Preview, Safari, or Xcode).
- **Fullscreen (`F11` / `Alt+Enter`)**: Maximizes the Lister window to fill the display.

---

### 3.1 Code & Plain Text Viewing

The text viewer engine (`TextPanel`) is engineered for speed, syntax clarity, and handling large data files.

#### High-Performance Chunked Streaming
Opening massive log files or data dumps (greater than 1 MB) in standard text editors can easily exhaust memory or freeze the main thread. ATBCmder employs a background multi-threaded loader (`FileLoaderWorker`):
- Reads data in optimized 64 KB binary chunks.
- Automatically snaps chunk boundaries to the nearest newline character (`\n`) to prevent splitting lines or corrupting multi-byte UTF-8 character sequences.
- Supports arbitrary offset jumping and virtual pagination navigation for multi-gigabyte log archives.

#### Pygments Syntax Highlighting
Text files are automatically parsed by the built-in Pygments highlighting engine (`PygmentsHighlighter`):
- Recognizes over 150 programming languages, scripting languages, configuration formats, and markup types (Python, Rust, C/C++, Swift, Go, JavaScript, TypeScript, JSON, XML, YAML, TOML, Markdown, INI, Shell, SQL, and Dockerfile).
- Adapts dynamically to system Light or Dark mode, rendering crisp typography with distinct keyword, comment, string, and type coloring.

#### Dynamic Encoding Switcher
Files encoded in legacy or international character sets are decoded automatically using statistical charset detection (`chardet`). You can also manually switch the active encoding on-the-fly via the status bar dropdown:
- **Unicode**: `UTF-8`, `UTF-8 with BOM`, `UTF-16 LE`, `UTF-16 BE`
- **East Asian**: `GB18030`, `GBK`, `Big5`, `Shift-JIS`, `EUC-JP`, `EUC-KR`
- **Western & Legacy**: `Windows-1252`, `ISO-8859-1` (Latin-1), `ASCII`

---

### 3.2 Raw Hex View (`cm_ViewHex` / `2`)

When inspecting compiled binaries, corrupted archives, firmware images, or unknown file formats, press **`2`** (or click **Hex (2)** on the toolbar) to engage **Hex Mode**:

```
00000000  7f 45 4c 46 02 01 01 00  00 00 00 00 00 00 00 00  |.ELF............|
00000010  03 00 3e 00 01 00 00 00  90 58 01 00 00 00 00 00  |..>......X......|
00000020  40 00 00 00 00 00 00 00  28 9f 05 00 00 00 00 00  |@.......(.......|
00000030  00 00 00 00 40 00 38 00  09 00 40 00 1f 00 1e 00  |....@.8...@.....|
```

- **Offset Column**: 8-digit hexadecimal offset address tracking byte position from the beginning of the file.
- **Hexadecimal Body**: 16 bytes per row formatted as two 8-byte groups separated by whitespace for rapid visual parsing.
- **ASCII Representation**: Printable ASCII characters (`0x20` through `0x7E`) rendered verbatim; non-printable control characters and binary bytes are displayed as dots (`.`).
- **Binary Detection**: If ATBCmder detects null bytes (`\x00`) in the leading 1 KB of a file upon opening, it automatically engages Hex Mode to protect you from binary garble.

---

### 3.3 Image Viewer & Built-in Editor

When you press `F3` on any supported image format (`.png`, `.jpg`, `.webp`, `.svg`, `.gif`, `.bmp`, `.ico`, `.tiff`), ATBCmder launches the dedicated **Image Viewer** (`ImagePanel`).

![Image Viewer](images/图像查看器.png)  
*Figure 4.2: Integrated Image Viewer with interactive canvas zoom, rotation, and EXIF metadata extraction.*

#### Interactive Canvas Navigation
- **Smooth Mouse Wheel Zoom**: Zooms into the exact point under your cursor using bilinear interpolation (`SmoothPixmapTransform`).
- **One-to-One Pixels (`1:1`)**: Resets the canvas to 100% native resolution for pixel-level inspection.
- **Fit to Window**: Scales the image to fill the available window area while strictly preserving original aspect ratios.
- **Hand Drag Panning**: Click and drag anywhere on the canvas to pan across high-resolution photographs or panoramic graphics.

#### EXIF Metadata Inspector
Clicking **EXIF Info** opens a detailed camera telemetry dialog extracted directly from the image headers (powered by Pillow/ExifTags):
- **Camera Details**: Make, Model, Serial Number, Firmware version.
- **Optics & Lens**: Focal length, 35mm equivalent, Lens model, Maximum aperture.
- **Exposure Settings**: Exposure time (shutter speed), F-stop aperture, ISO speed rating, Exposure bias, Metering mode, Flash status.
- **Geolocation & Timestamps**: GPS Latitude, Longitude, Altitude (with direct coordinates for mapping), Date and time digitized.

#### Built-in Image Editor (`ImageEditor`)
Need to make quick adjustments before sharing or deploying an asset? Click **Edit Image** to open the integrated editor:
- **Crop Tool**: Drag handles to frame a region. Supports freeform cropping or fixed aspect ratios (`1:1 Square`, `4:3`, `16:9 Cinema`).
- **Canvas Annotations**:
  - *Rectangles & Circles*: Highlight areas of interest with customizable border width and color.
  - *Directional Arrows*: Draw crisp vector callouts pointing to key interface elements.
  - *Freehand Pen*: Sketch freehand notes directly onto the canvas.
  - *Text Stamps*: Add scalable typography with font family, size, and drop-shadow options.
- **Privacy Obfuscation (Mosaic / Blur)**: Select sensitive credentials, phone numbers, or personal avatars and apply variable-radius pixelation or Gaussian blur to redact information securely.
- **Watermark Module**: Stamp single logos or apply tiled text watermarks with opacity and angle controls.
- **Geometric Transforms**: Rotate 90° clockwise/counter-clockwise, arbitrary angle leveling, and horizontal/vertical mirroring.
- **Checkerboard Background**: Transparent areas in PNG, WebP, and SVG images are rendered over an industry-standard gray-and-white checkerboard grid (`CheckerboardScene`), ensuring transparency boundaries are clearly visible.

---

### 3.4 Audio Player & Background Playback Mode

Managing sound libraries, podcasts, or music collections is seamless with ATBCmder’s integrated **Audio Player** (`AudioPlayerDialog`).

![Audio Player](images/audio_player.png)  
*Figure 4.3: Integrated Audio Player featuring ID3 tag parsing, album artwork, and drag-and-drop playlist management.*

#### Core Playback Features
- **Format Support**: MP3, FLAC, WAV, AAC, M4A, OGG, and AIFF.
- **Metadata & Cover Art**: Automatically extracts ID3 tags (`mutagen`), rendering track title, artist, album name, and embedded cover art.
- **JumpSlider Progress Bar**: Click anywhere along the timeline slider to jump instantly to that position in the track.
- **Interactive Playlist**: Reorder upcoming tracks using drag-and-drop. Remove tracks with `Delete` or `Backspace`. Double-click any track to play it immediately.

#### Background Playback Mode
The defining feature of ATBCmder's audio system is **Background Playback Mode**:

![Music Player in Panel](images/音乐播放器.png)  
*Figure 4.4: Background mini-player embedded directly in the panel operations bar.*

1. In the Audio Player dialog, click the **Background** button.
2. The player dialog hides itself, but the music continues playing without a single hiccup.
3. A compact **mini-player controller** docks directly into the Right Panel's background operations area (`bg_ops_container`):
   - Displays the current track title and artist.
   - Provides instant mouse controls: Previous (`⏮`), Play/Pause (`▶` / `⏸`), and Next (`⏭`).
   - Clicking the track title instantly re-expands the full Audio Player dialog with its complete playlist and album artwork.
4. You can continue organizing files, running batch renames, or copying data across panels while listening to your playlist.

---

### 3.5 Video Player

For video assets (`.mp4`, `.mkv`, `.mov`, `.avi`, `.webm`), ATBCmder includes a native hardware-accelerated **Video Player** (`MediaPanel`):

![Video Player](images/视频播放器.png)  
*Figure 4.5: Hardware-accelerated Video Player with floating on-screen display (OSD) controls.*

- **Hardware Acceleration**: Built on `QtMultimedia`, taking full advantage of Apple Silicon (Metal) and macOS VideoToolbox for zero-overhead decoding.
- **Auto-Hiding OSD Controls**: Play/pause, scrub slider, elapsed/total time, volume slider, and mute toggles float over the video and automatically fade out during playback.
- **Track & Subtitle Selection**: Toggle between multiple embedded audio tracks and external or embedded subtitle streams (`.srt`, `.vtt`).
- **Fullscreen Mode**: Press **`F11`** or double-click the video canvas to enter seamless fullscreen playback; press `Esc` to return to windowed mode.

---

### 3.6 PDF Viewer

ATBCmder embeds an enterprise-grade **PDF Viewer** (`PdfPanel`) powered natively by `PySide6.QtPdf` and `QPdfView`.

![PDF Viewer](images/pdf_viewer.png)  
*Figure 4.6: PDF Viewer featuring bookmarks outline, thumbnail sidebar, in-document search, and dark reading theme.*

#### Navigation & Reading Modes
- **Continuous Scrolling**: Seamlessly scroll across hundreds of pages in multi-page mode (`QPdfView.PageMode.MultiPage`), or switch to single-page and two-page book spread views.
- **Document Sidebar**:
  - *Outline / Bookmarks Tree*: Click any chapter or section heading in the PDF table of contents (`QPdfBookmarkModel`) to navigate directly to that section.
  - *Page Thumbnails*: Visually scan page layout via the thumbnail gallery strip (`PdfThumbnailList`).
- **Zoom Presets**: Instant switching between *Fit to Width*, *Fit to Page*, *100% Actual Size*, or granular zoom via the slider.

#### In-Document Search & Themes
- **Full-Text Search Bar**: Press `Ctrl+F` (`Cmd+F`) to search text. Occurrences are highlighted across pages with real-time match indexing (`Match 3 of 28`). Jump between occurrences with `Enter` or `Shift+Enter`.
- **Reading Themes**:
  - *Normal*: Standard document paper rendering.
  - *Inverted Night Mode*: Inverts RGB pixel luminance (`InvertColorEffect`) for comfortable reading in dark environments without eye strain.
  - *Sepia Warmth*: Soft warm tone reducing blue light emission during extended document review.
- **Security & Metadata**: Seamlessly handles encrypted, password-protected PDF files via `PdfPasswordDialog` and inspects creator/producer metadata via `PdfPropertiesDialog`.

---

## 4. Internal Code Editor (`F4` / `Fn+F4` / `cm_Edit`)

When you need to edit configuration files, write shell scripts, or tweak code, pressing **`F4`** (or `Fn+F4` on Apple keyboards, or clicking **Edit** on the Middle Toolbar) opens the **Internal Code Editor** (`EditorWindow`).

To create and edit a brand-new file from scratch in the active folder, press **`Shift+F4`** (`cm_EditNew`). ATBCmder prompts you for a file name (e.g. `deploy.sh` or `docker-compose.yml`), initializes the file, and immediately opens it in the editor.

```
┌────────────────────────────────────────────────────────────────────────────────────────┐
│  Edit: /Users/brain/Projects/atbcmder/scripts/deploy.sh [*]                            │
├────────────────────────────────────────────────────────────────────────────────────────┤
│  [💾 Save] [Save As] | [↶ Undo] [↷ Redo] | [🔍 Find] [Replace] | [Wrap] [Lines] [Zoom] │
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
│  Find: [deploy                   ]  Replace: [release                  ] [Match 1 of 3]│
│  [Aa] Match Case   [\b] Whole Word   [.*] RegEx   [Find Next] [Replace] [Replace All]  │
├────────────────────────────────────────────────────────────────────────────────────────┤
│  Line 5, Col 12 | 8 lines | UTF-8 | LF (UNIX) | Bash Shell | [Modified *]              │
└────────────────────────────────────────────────────────────────────────────────────────┘
```

### 4.1 Core Code Editor Capabilities

- **Syntax Highlighting**: Leverages Pygments to colorize code across 150+ languages with automatic language detection based on file extension and shebang headers (`#!/usr/bin/env python3`).
- **Dynamic Line Number Gutter**: Left gutter dynamically adjusts its width to accommodate file line counts, providing clear visual alignment.
- **Smart Auto-Indentation**:
  - Pressing `Enter` automatically carries forward the indentation whitespace (spaces or tabs) of the preceding line.
  - Configurable tab size (default: 4 spaces).
- **Block Indentation (`Tab` / `Shift+Tab`)**: Select multiple lines and press `Tab` to indent the entire block, or `Shift+Tab` (`Backtab`) to unindent.
- **Word Wrap (`Alt+W` / `⌥W`)**: Wraps long lines at window boundaries without inserting hard newline breaks into the underlying file.
- **Zoom Controls**: Scale font size effortlessly using `Cmd++` (`⌘+`), `Cmd+-` (`⌘-`), or reset to default with `Cmd+0` (`⌘0`).

### 4.2 Interactive Find & Replace Bar

Pressing **`Cmd+F`** (`⌘F`) or **`Cmd+Option+F`** (`⌥⌘F`) slides open the docked Find & Replace Bar (`EditorReplaceBar`) at the bottom of the editor:
- **Real-Time Incremental Search**: Highlights matching occurrences as you type.
- **Match Telemetry**: Displays exact occurrence indexing (e.g. `Match 4 of 19`).
- **Precision Matching Flags**:
  - **`[Aa]` Match Case**: Toggles case-sensitive searching.
  - **`[\b]` Whole Word**: Matches query only when bounded by word delimiters.
  - **`[.*]` Regular Expressions**: Enables full Python regex syntax, including capture groups (`$1`, `$2`) for replacements.
- **Batch Replacement**: Click **Replace** to substitute the active match and advance, or **Replace All** to transform all occurrences across the document instantaneously.

### 4.3 Status Bar & Atomic Save Protection

The editor footer bar (`EditorStatusBar`) keeps you informed of critical file properties:
- **Cursor Telemetry**: Current line number, column number, total document line count, and character selection length.
- **Dirty State Indicator**: A prominent `*` badge appears in the status bar and window title whenever unsaved modifications exist.
- **Character Encoding Selector**: Click the encoding badge to re-encode the file to UTF-8, GB18030, UTF-16, ISO-8859-1, or Windows-1252.
- **End-of-Line (EOL) Switcher**: Click to convert line endings between `LF` (macOS/Linux), `CRLF` (Windows), and legacy `CR`.
- **Atomic Save Protection**: When you press **`Cmd+S`** (`⌘S`), ATBCmder writes data to a temporary file on the same volume first, synchronizes buffers to disk, and executes an atomic file system replace. If your Mac loses power or crashes mid-save, your original file remains completely intact without corruption.
- **Unsaved Changes Guard**: Attempting to close the editor window with unsaved edits triggers a confirmation dialog offering to **Save**, **Discard**, or **Cancel**.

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
| **Lister** | Plain Text View Mode | `1` | `1` | — |
| **Lister** | Raw Hexadecimal View Mode | `2` | `2` | `cm_ViewHex` |
| **Lister** | Toggle Word Wrap | `Alt+W` / `⌥W` | `Alt+W` | `cm_ViewWrap` |
| **Lister** | Toggle Line Numbers | `Alt+L` / `⌥L` | `Alt+L` | — |
| **Lister** | Toggle Live Log Tail Mode | `F5` / `Fn+F5` | `F5` | — |
| **Lister** | Previous File in Directory | `P` | `P` | — |
| **Lister** | Next File in Directory | `N` | `N` | — |
| **Lister** | Find Text | `Cmd+F` / `⌘F` | `Ctrl+F` | — |
| **Lister** | Go to Line Number | `Cmd+G` / `⌘G` | `Ctrl+G` | — |
| **Lister** | Open in System Default App | `Cmd+O` / `⌘O` | `Ctrl+O` | — |
| **Lister** | Fullscreen Toggle | `F11` / `Fn+F11` | `Alt+Enter` | — |
| **Editor** | Edit Selected File | `F4` / `Fn+F4` | `F4` | `cm_Edit` |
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
