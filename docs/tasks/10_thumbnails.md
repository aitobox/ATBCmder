# Task: Thumbnails (In-Panel Image Preview)

## Overview

Implement thumbnail view mode in file panels, showing image previews instead of file name lists. Users can browse directories of images visually.

## Status

🟡 MEDIUM Priority | Not Started

## Requirements

### Functional
1. **Thumbnail View Mode** — switch to thumbnail grid view (like Pascal's `cm_ThumbnailsView`)
2. **Image Formats** — JPEG, PNG, GIF, BMP, WebP, SVG, HEIC, TIFF, PSD (via Pillow)
3. **Video Thumbnails** — first-frame preview for MP4, MOV, AVI, MKV (via ffmpeg/ffprobe if available)
4. **Document Previews** — PDF first page (via pdfplumber), Office doc icon
5. **Configurable Size** — small (64px), medium (128px), large (256px), custom slider
6. **Caching** — generated thumbnails cached in `~/.cache/doublecmd/thumbnails/` with LRU eviction
7. **Lazy Loading** — only generate thumbnails for visible items; generate in background thread
8. **File Info Overlay** — filename, dimensions, filesize overlaid on thumbnail (configurable)
9. **Selection Indication** — clear visual indicator for selected thumbnails
10. **Context Menu** — right-click on thumbnail shows same context menu as list view

### Non-Functional
- Fast scrolling — smooth even with 1000+ images
- Memory — don't keep full-resolution images in memory; generate and cache thumbnails at display size
- Background generation — UI never blocks during thumbnail creation
- Cache invalidation — re-generate when source file is newer than cached thumbnail

## Architecture

```
src/atbcmder/
├── core/
│   └── thumbnail_manager.py   # Generate, cache, serve thumbnails
└── ui/
    └── thumbnail_view.py       # QListWidget / QGraphicsView mode for file panel
```

### Data Model

```python
@dataclass
class ThumbnailRequest:
    filepath: str
    size: int            # 64, 128, 256
    mtime: float         # for cache validation

class ThumbnailManager(QObject):
    thumbnail_ready = Signal(str, QPixmap)  # filepath → pixmap

    def request(filepath, size) -> Optional[QPixmap]:  # sync (from cache)
    def request_async(filepath, size):                  # background thread
    def cancel_pending(prefix_path):                    # on navigate away
```

## Implementation Plan

### Phase 1: Thumbnail Manager (1-2 sessions)
1. Implement `ThumbnailManager`:
   - Generate thumbnails using Pillow (`.thumbnail()` with `LANCZOS` resampling)
   - Save to cache directory as PNG
   - LRU cache in memory (keep last 500 pixmaps)
   - Cache key = `f"{filepath}_{mtime}_{size}.png"` hashed
2. Add background thread pool (`QThreadPool` / `QRunnable`) for async generation
3. Add cancellation support — cancel pending for a directory when user navigates away

### Phase 2: Thumbnail View Widget (1-2 sessions)
4. Create `ThumbnailView` — subclass `QListView` with `QIconMode` or `QGraphicsGridLayout`:
   - Configurable item size (via slider in toolbar)
   - Icons at center, filename below
   - Hover effect (brightness overlay)
   - Selection rectangle
5. Integrate with file panel model — show thumbnails when in thumbnail mode
6. Connect `ThumbnailManager.thumbnail_ready` → update list item when pixmap arrives

### Phase 3: Video/Document Extras (1 session)
7. Optional: add `ffmpeg` thumbnail extraction for video files
8. Optional: add PDF first-page thumbnail
9. Add overlay with image dimensions + file size

### Phase 4: Config & Polish (1 session)
10. Add config: thumbnail size default, cache size limit, enable/disable
11. Add thumbnail cache cleanup (menu item: "Clear Thumbnail Cache")
12. Add "View → Thumbnails" menu toggle and toolbar button

## Dependencies

- `Pillow` — image loading and resizing (likely already present)
- `ffmpeg-python` — optional, for video thumbnails
- `cachetools` — optional, for LRU cache implementation

## Files Affected

- `src/atbcmder/core/thumbnail_manager.py` — new file
- `src/atbcmder/ui/thumbnail_view.py` — new file
- `src/atbcmder/ui/file_panel.py` — switch view mode to thumbnail
- `src/atbcmder/ui/main_window.py` — add thumbnail menu/toolbar actions
- `src/atbcmder/core/config.py` — add thumbnail config options

## Testing

- Unit test `ThumbnailManager`: generate, cache hit, cache miss, invalidation
- Unit test LRU eviction
- Integration test: switch to thumbnail mode, verify images appear
- Performance test: navigate to directory with 500 images, measure time to all thumbnails loaded
