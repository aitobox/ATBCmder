# Design: Massive Tooltips & Self-Documenting UI

## Goal
To eliminate the need for external documentation by adding comprehensive, detailed Tooltips to every interactive element (menus, buttons, input fields, shortcut bars) in the ATBCmder Python Port.

## Architecture

We will use a "Pure Tooltip" mode combined with centralized text management.

1. **Centralized Text Module**:
   All tooltip texts will be maintained in a new file: `src/atbcmder/locale/tooltips_text.py`.
   - Organizes strings into Python classes serving as namespaces (e.g., `MainWindowTooltips`, `FilePanelTooltips`).
   - Wraps all strings in `tr()` for standard `gettext` internationalization compatibility.
   - UI files will import these namespaces, keeping the core logic clean from massive string blocks.

2. **Tooltip Content Guidelines**:
   Each tooltip must follow a three-part structure (where applicable):
   - **Feature Description**: Direct explanation of what the element does.
   - **Trigger / Shortcut**: Associated keyboard shortcuts or alternative ways to trigger the action.
   - **Advanced Help**: Deep explanation of behavior, placeholders, filters, or edge cases. Paragraphs should be separated by `\n\n` for readability.

## Components to Update

The following areas will be systematically updated to inject `setToolTip()` or `setStatusTip()`:
- **Main Window (`main_window.py`)**: Menus, Main Toolbar, Bottom Function Keys (F1-F10), Drive Selection Buttons.
- **File Panels (`file_panel.py`)**: Column Headers, Path Input, Navigation Buttons (Up, Root, Home, Bookmarks).
- **Dialogs**:
  - `Search Dialog`: Regex rules, date filters, advanced attributes.
  - `Sync Dirs Dialog`: Left-to-right logic, asymmetric syncing comparison details.
  - `Multi-Rename Dialog`: Naming masks (`[N]`, `[E]`, `[C]`, `[YMD]`).
  - `Options Dialog`: Explanations for all behavior-modifying checkboxes and dropdowns.

## Testing & Validation
- Standard `pytest` suite (`tests/`) will be run to ensure no UI regressions.
- No logical behavior changes are introduced, only `setToolTip()` calls and module imports.

## i18n Considerations
By using `tooltips_text.py` and standard `tr()`, the extraction process for `.po`/`.mo` generation remains identical to existing UI strings. Translators can use Poedit as normal.
