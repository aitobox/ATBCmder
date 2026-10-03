# Spec: macOS Color Label Backend (Read-Only)
*Issue #21 — Branch: agent/issue-21-macos-color-label-backend*

## Problem Statement

ATBCmder has no way to read macOS Finder color tags. Issues #22, #24, #25 all depend on this foundation module.

## Design Decisions

### Why `NSWorkspace.tagsForItemAtURL` instead of raw xattr

| Criterion | `NSWorkspace` API | Raw `getxattr` |
|-----------|-------------------|----------------|
| App Store sandbox | ✅ Compatible | ⚠️ Needs path access only |
| Stability across macOS versions | ✅ Stable public API | ⚠️ Internal plist format may change |
| Handles custom user-created tags | ✅ Yes | ✅ Yes |
| PyObjC dependency | Required (already in pyproject.toml) | Not needed |
| Error handling | System-managed | Manual |

**Decision**: Use `NSWorkspace.tagsForItemAtURL_error_` as primary. This is what Apple recommends. PyObjC is already declared as a dependency.

### Why NOT extend `macos_xattr.py`

`macos_xattr.py` is focused on xattr copy/clear operations for file ops. Color tag reading is a separate semantic concern (Finder metadata, not filesystem attribute copy). Keeping them separate maintains single-responsibility and avoids coupling file operation logic with display logic.

### Module location

`src/atbcmder/platform/macos_color_tags.py` — consistent with existing platform/ layout.

## Interface Contract

```python
# Public API (read-only)
MACOS_FINDER_TAGS: dict[str, tuple[int, int, int]]
MACOS_FINDER_TAG_ORDER: list[str]
def get_color_tags(path: str) -> list[str]: ...
def get_primary_tag(path: str) -> str | None: ...
```

### `MACOS_FINDER_TAGS`

Canonical Finder tag name → (R, G, B) mapping. Colors match macOS Ventura/Sonoma Finder sidebar:

```python
MACOS_FINDER_TAGS = {
    "Red":    (255, 81,  81),
    "Orange": (255, 147,  0),
    "Yellow": (255, 214, 10),
    "Green":  ( 41, 201, 64),
    "Blue":   (  0, 122, 255),
    "Purple": (155,  89, 182),
    "Gray":   (142, 142, 147),
}
```

### `MACOS_FINDER_TAG_ORDER`

Finder's canonical display/sort order (matches Finder sidebar top-to-bottom):
```python
MACOS_FINDER_TAG_ORDER = ["Red", "Orange", "Yellow", "Green", "Blue", "Purple", "Gray"]
```

### `get_color_tags(path: str) -> list[str]`

- Returns list of Finder color tag names for the file at `path`.
- Returns `[]` (empty list, no exception) for:
  - Untagged files
  - Non-macOS platforms (`sys.platform != "darwin"`)
  - PyObjC not available (ImportError)
  - File not found / permission denied / any OS error
  - VFS paths (`path.startswith("vfs://")`)
- Never raises to caller.
- Thread-safe (NSWorkspace is thread-safe for reads).

### `get_primary_tag(path: str) -> str | None`

- Convenience: returns the first Finder color tag if any, else `None`.
- Used by #22 (column display) and #25 (sort key).

## Edge Cases

| Scenario | Behavior |
|----------|----------|
| File has custom (non-color) Finder tag | Returned in list but not in `MACOS_FINDER_TAGS` — callers filter by membership |
| File has multiple color tags | All returned; `get_primary_tag` returns first |
| Symlink | `NSWorkspace` resolves symlink transparently — OK |
| Network mount (SMB/NFS) | `tagsForItemAtURL` may return `[]` or error — handled by error guard |
| VFS path (`vfs://`) | Early return `[]` — no system call made |
| Very long path (>PATH_MAX) | Error guard catches OSError/exception — returns `[]` |
| macOS < 10.9 | `tagsForItemAtURL` unavailable — ImportError/AttributeError caught — returns `[]` |

## Files to Create / Modify

| File | Action |
|------|--------|
| `src/atbcmder/platform/macos_color_tags.py` | **CREATE** — new module |
| `src/atbcmder/platform/__init__.py` | **MODIFY** — export `get_color_tags`, `MACOS_FINDER_TAGS`, `MACOS_FINDER_TAG_ORDER` |
| `tests/test_macos_color_tags.py` | **CREATE** — unit tests |

## Test Strategy

- Mock `AppKit.NSWorkspace` to avoid real filesystem/PyObjC dependency in CI.
- Test: tagged file → correct list returned.
- Test: untagged file → `[]`.
- Test: PyObjC import error → `[]`.
- Test: non-macOS guard (`sys.platform = "linux"`) → `[]`.
- Test: VFS path → `[]` (no system call).
- Test: `get_primary_tag` with tags → first tag.
- Test: `get_primary_tag` with no tags → `None`.
- Test: custom (non-color) tag in list → still returned.
