CurrentVersion: 1.2.0

Release Note:
===========

## 1.2.0 (2026-07-30)

- Implement global I/O process pool (IoWorkerPool) to isolate blocking file I/O operations and prevent GUI freezes
- Config versioning: read/write app_version on XML root node and add automated migration runner registry
- Drag & Drop / Clipboard: integrate native macOS Finder bridge, spring-loaded folders, and clipboard state machine
- Path expansion: add shared `expand_path` utility supporting `~`, `$VAR`, `%VAR%`, and `%COMMANDER_PATH%`
- Hotlist: implement standalone HotlistConfig singleton and default hotlist configuration

## 1.1.0 (2026-07-29)

- Fix release note entry order to ensure reverse chronological sorting below Release Note header
- Fix version manager script to support System/LastVersion XML node in default_config.xml
- Hotkeys: add Meta+Tab and Meta+Shift+Tab default shortcuts for tab navigation
- Favorite Tabs: add auto-migration and cleanup for legacy favorite tabs from main config
- File Viewer: optimize large file loading performance and memory usage

## 1.0.1 (2026-07-22)

> Fix F3 text preview failure in App Store sandbox environments

## 1.0.0 (2026-07-18)

> Initial implementation of the Python port of TotalCommander.
