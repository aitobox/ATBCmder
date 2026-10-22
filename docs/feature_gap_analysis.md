# ATBCmder — Feature Gap Analysis (Pascal → Python)

> Generated: 2026-07-08
> Scope: All features across the full Pascal (src/) vs Python (src/atbcmder/) codebases.

---

## A: Pascal Original — Complete Feature Map

| # | Feature Domain | Details |
|---|----------------|---------|
| 1 | **Dual-Panel File Management** | Left/right panels, tabs, file lists, sorting, column views |
| 2 | **File Operations** | Copy, move, delete, rename, mkdir, wipe, set attributes |
| 3 | **Built-in File Viewer (lpe)** | Text, hex, binary, image, multimedia; WLX plugin-based |
| 4 | **Built-in Text Editor** | Syntax highlighting, search/replace, encoding, print |
| 5 | **Search Tool** | Full-text, attribute, plugin (DSX), feed results |
| 6 | **Archive/Packer** | ZIP, 7z, TAR, GZip, BZip2, LZMA, CPIO, DEB, RPM, Ace + WCX plugin system |
| 7 | **Multi-Rename Tool** | Regex rename, counter, case, tokens, live preview |
| 8 | **Directory Sync** | Compare by time/size/content, subdirs, direction control |
| 9 | **File Diff** | Internal diff viewer (line-by-line) |
| 10 | **Checksum/Hash** | CRC, MD5, SHA1, SHA256, SHA512, SFV verify |
| 11 | **File Splitter/Joiner** | Split by size/custom, joiner |
| 12 | **Link Operations** | Symlink, hardlink, junction (NTFS) |
| 13 | **File Properties/Details** | Detailed property dialogs, modify attributes/timestamps |
| 14 | **Virtual File Systems** | FTP, SFTP(SSH), Samba/CIFS, Google Drive, WebDAV, archive-as-folder |
| 15 | **Plugin System** | WCX (packer), WDX (content), WFX (filesystem), WLX (listers), DSX (search) |
| 16 | **Lua Scripting** | Full scripting engine + WX Lua bindings |
| 17 | **Directory Hotlist** | Grouped favourite directories, submenus |
| 18 | **Favorite Tabs** | Save/restore tab sets |
| 19 | **Configuration System** | 60+ option pages, ini-based, save position |
| 20 | **Hotkey System** | Fully customizable keybindings |
| 21 | **Toolbar Customization** | Buttons, separators, commands, icons |
| 22 | **File Associations** | Custom actions per extension |
| 23 | **i18n/L10n** | 40+ language files |
| 24 | **Elevation** | Windows UAC / Linux sudo/kdesu |
| 25 | **Disk Benchmark** | Disk speed benchmark |
| 26 | **Thumbnails** | Image thumbnails in panels |
| 27 | **Command System** | ~230 built-in `cm_*` commands |
| 28 | **Drives/Device List** | Drive enumeration, mount/unmount |
| 29 | **Quick Search/Filter** | Incremental search, filter bar |
| 30 | **Terminal Emulator** | Embedded terminal widget |
| 31 | **Operations Viewer** | Background operation queue viewer |
| 32 | **Log Viewer** | Operation logs |
| 33 | **Custom Columns** | User-defined column presets |
| 34 | **File View Modes** | Brief, full, columns, thumbnails, tree, quick view |
| 35 | **Directory Statistics** | Size calculation by directory |
| 36 | **Compare by Content** | Binary comparison for dir sync |
| 37 | **Focus/Selection History** | Navigation history, selection memory |
| 38 | **Target Selection** | Path bar autocomplete, dropdown history |
| 39 | **Command Line** | Built-in cmd line (`cd`, run programs) |
| 40 | **Help System** | CHM help file |
