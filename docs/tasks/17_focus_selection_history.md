# Task: Focus / Selection History

## Overview

Implement navigation history tracking — remember which directories the user visited and which files were selected, allowing easy back/forward navigation and selection restoration.

## Status

🟢 LOW Priority | Not Started

## Requirements

### Functional
1. **Directory History** — track visited directories per panel tab (back/forward like a web browser)
2. **Back/Forward Buttons** — toolbar buttons + Alt+← / Alt+→ shortcuts to navigate history
3. **History Dropdown** — dropdown list of recent directories (click the back/forward button to show list)
4. **History Size Config** — configurable number of entries remembered (default 100)
5. **Selection Memory** — when navigating back to a directory, restore which files were selected
6. **Tab History** — each tab maintains its own independent history
7. **Persistent** — history survives restart (stored in config)

## Architecture

```
src/atbcmder/
├── core/
│   └── navigation_history.py   # Per-tab history stack
└── ui/
    └── history_widgets.py      # Back/Forward buttons with dropdown
```

### Data Model

```python
class NavigationHistory:
    _back_stack: List[str]
    _forward_stack: List[str]
    _selection_cache: Dict[str, Set[str]]  # dirpath → selected filenames

    def push(path: str): ...
    def back() -> Optional[str]: ...
    def forward() -> Optional[str]: ...
    def can_go_back() -> bool: ...
    def can_go_forward() -> bool: ...
    def clear(): ...
```

## Implementation Plan

1. Create `NavigationHistory` — manages back/forward stacks, selection caching
2. Wire into `FilePanel.navigate_to()` — push to history before navigating
3. Create back/forward `QToolButton` with menu dropdown (shows last 10 entries)
4. Connect Alt+← / Alt+→ to back/forward
5. On navigate back: restore selection from cache
6. Add persistent save/load to config (last 100 entries per tab)
7. Wire tab switch: each tab maintains its own `NavigationHistory` instance

## Dependencies

No new dependencies.

## Files Affected

- `src/atbcmder/core/navigation_history.py` — new file
- `src/atbcmder/ui/history_widgets.py` — new file (or inline in file_panel.py)
- `src/atbcmder/ui/file_panel.py` — wire navigation history
- `src/atbcmder/ui/main_window.py` — toolbar buttons
