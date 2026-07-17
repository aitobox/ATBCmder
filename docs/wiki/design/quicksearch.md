<!-- Source: docs/superpowers/specs/2026-07-14-quicksearch-design.md -->

# Quick Search Focus Navigation (ATBCmder)

## Overview
This design implements the "Quick Search" (快速搜索) feature in ATBCmder, porting the Total Commander / Double Commander behavior. 
Unlike Quick Filter which hides files, Quick Search allows users to type characters to quickly jump the cursor focus between matching files. 

## 1. Configuration & UI Settings
- **Location**: `src/atbcmder/ui/options/page_quicksearch.py`
- **Trigger Modes** (Radio Buttons): 
  - `cmd_opt_letter`: Cmd+Option+Letter (mapped from Ctrl+Alt+Letter)
  - `opt_letter`: Option+Letter (mapped from Alt+Letter)
  - `letter_implicit`: Letter only, implicit (no UI)
  - `letter_explicit`: Letter only, explicit dialog (Recommended default)
  - `disabled`: Disabled
- **Matching Rules** (Checkboxes):
  - `match_beginning`: Match beginning of filename
  - `match_ending`: Match ending of filename (Main filename only, excludes extension. Triggered by a trailing dot `.`)

## 2. Trigger Engine
- **Location**: `src/atbcmder/ui/file_panel.py` -> `FilePanel.keyPressEvent`
- **Behavior**: Intercept key presses. If the key matches the configured `trigger_mode` modifier, the system suppresses the default tree navigation and spawns the `QuickSearchOverlay`. The initial keystroke is passed directly into the overlay.

## 3. QuickSearchOverlay Widget
- **UI**: A frameless, floating `QWidget` (or one styled explicitly) containing a `QLineEdit`. Placed dynamically over the bottom-right area of the `FilePanel`.
- **Keyboard Handling** (Overrides `keyPressEvent`):
  - `Up/Down Arrow`: Suppressed in QLineEdit. Calls `FilePanel._find_next_quick_match(direction)` to jump the focus on the underlying file view.
  - `Enter`: Accepts the active file (opens it/enters directory), then hides the overlay.
  - `Esc`: Cancels the search, clears the buffer, hides the overlay, restores focus.
- **Focus Loss**: Hides overlay when `focusOutEvent` occurs.
- **Implicit Mode**: If triggered via `letter_implicit`, the overlay calls `hide()` instead of `show()`, but still accepts inputs. A `QTimer` resets the buffer after 1500ms of inactivity.

## 4. Matching Logic Engine
- **Logic Location**: `FilePanel._find_next_quick_match(text, direction)`
- Retrieves `model.entries`. 
- **Rule 1**: `match_ending`: If text ends with `.` and the rule is checked, compare the text (excluding `.`) against the end of `os.path.splitext(entry.name)[0]`.
- **Rule 2**: `match_beginning`: `entry.name.lower().startswith(text)`.
- **Fallback**: `text in entry.name.lower()`.
- The engine searches forward or backward from the currently focused index, cycling completely around the directory listing. Focus is updated via `self.setCurrentIndex(model.index(next_row, 0))`.


---

