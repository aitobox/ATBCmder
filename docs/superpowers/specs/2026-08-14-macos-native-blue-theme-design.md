# macOS Native (Aqua Blue) Theme Design Specification

## Overview

This specification details the comprehensive macOS Sequoia / Sonoma inspired "Aqua Blue" theme design for the `stylish` ("macOS Native") theme in ATBCmder.

The design establishes a unified bright blue visual palette across the main file manager UI, dialog windows, tooltips, media player scrubbers, and interactive input widgets, while preserving complete backward compatibility and isolation for the `classic`, `light`, and `dark` themes.

---

## 1. Color Palette Tokens

| Token Name | Color Code / RGBA | Usage |
| :--- | :--- | :--- |
| **Accent / Primary Blue** | `#007AFF` | Primary buttons, active selection highlight, active slider tracks, checked switches |
| **Hover Blue** | `#0062E3` | Hover state for primary buttons, active menu items, breadcrumb links |
| **Active / Pressed Blue** | `#004BB5` | Pressed state for buttons, active segment tabs, clicked indicators |
| **Focus Ring Glow** | `rgba(0, 122, 255, 0.28)` | 3px halo around focused `QLineEdit`, `QTextEdit`, `QComboBox` |
| **Subtle Blue Tint** | `rgba(0, 122, 255, 0.10)` | Inactive selection rows, hover rows in tables, highlighted badges |
| **Window Background** | `#F5F5F7` | Main window background, sidebar backgrounds |
| **Surface Background** | `#FFFFFF` | File list background, cards, popup menus, active tab body |
| **Border / Divider** | `#D0D0D4` | Outer panel borders, header bottom border, container horizontal lines |
| **Text Primary** | `#1C1C1E` | Main headings, filenames, active tab text, input text |
| **Text Secondary** | `#6E6E73` | Inactive tab text, file size/date details, breadcrumb chevrons |
| **Tooltip Background** | `rgba(32, 32, 36, 0.90)` | Translucent frosted dark glass with 1px border `rgba(255, 255, 255, 0.15)` |

---

## 2. Component Design & Styling Rules

### 2.1 File Table (`QTableView` & `MacFileItemDelegate`)
- **Active Table Selection**: Rounded inset rectangle (`border-radius: 5px`, `margin: 0 4px`) filled with `#007AFF` and crisp white text.
- **Inactive Panel Selection**: Rounded inset rectangle with `rgba(0, 122, 255, 0.12)` subtle tint with `#1C1C1E` dark text.
- **Table Headers (`QHeaderView`)**: Clean `#F0F0F3` background, 500-weight typography, `#D0D0D4` bottom line, sorting indicator highlighted in `#007AFF`.
- **Zebra Striping**: Alternating row color `#FBFBFC`.

### 2.2 Tabs (`QTabWidget` & `QTabBar`)
- **Tab Container**: Top 1px border `#D0D0D0` with subtle curvature.
- **Active Tab**: Crisp `#FFFFFF` background, bold `#1C1C1E` label, seamlessly blended into the file table container.
- **Inactive Tab**: `#E8E8EC` background with smooth hover transition to `#DFDFE3`.
- **Close Button**: Positioned with 8px margin from right edge via `ATBTabBar`.

### 2.3 Input Fields (`QLineEdit`, `QTextEdit`, `QPlainTextEdit`)
- Default: `#FFFFFF` background, 1px solid `#C8C8CC` border, 6px border radius.
- Focused: 1px solid `#007AFF` border with `0 0 0 3px rgba(0, 122, 255, 0.28)` focus ring.

### 2.4 Action Buttons (`QPushButton`, `QToolButton`)
- **Primary Buttons (`QPushButton#primary` or default dialog buttons)**: `#007AFF` background, `#FFFFFF` text, `border-radius: 6px`, hover `#0062E3`, pressed `#004BB5`.
- **Secondary Buttons**: `#FFFFFF` background, 1px solid `#C8C8CC` border, `#1C1C1E` text, hover `background: #F2F2F7`.
- **Toolbar Buttons (`QToolButton`)**: Transparent background, 4px border-radius, hover `rgba(0, 122, 255, 0.08)`, pressed `rgba(0, 122, 255, 0.16)`.

### 2.5 Form Controls (`QCheckBox`, `QRadioButton`, `QComboBox`, `QSpinBox`)
- **Checkboxes & Radios**: Checked indicator filled with `#007AFF` and white checkmark/dot.
- **Comboboxes**: Clean 6px rounded borders, `#007AFF` drop-down arrow highlight on open, focus ring on focus.

### 2.6 Tooltips (`QToolTip`)
- Translucent dark glass styling:
  ```css
  QToolTip {
      background-color: rgba(32, 32, 36, 0.90);
      color: #F2F2F7;
      border: 1px solid rgba(255, 255, 255, 0.15);
      border-radius: 6px;
      padding: 4px 8px;
      font-size: 11px;
      font-family: -apple-system, "SF Pro Text", "Helvetica Neue", sans-serif;
  }
  ```

### 2.7 Media Players & Scrubbers (`QSlider`, Audio Player, QuickView)
- **Slider Track (`QSlider::groove:horizontal`)**: Height 4px, background `#E5E5EA`, `border-radius: 2px`.
- **Slider Active Fill (`QSlider::sub-page:horizontal`)**: Height 4px, background `#007AFF`, `border-radius: 2px`.
- **Slider Handle (`QSlider::handle:horizontal`)**: 14px circle, `#FFFFFF` background, 1px solid `#D0D0D4`, shadow `0 1px 3px rgba(0,0,0,0.18)`.
- **Player Play/Pause/Volume Controls**: Highlighted in `#007AFF` when active/hovered.

### 2.8 Dialogs (`QDialog`)
- Unified modal palette:
  - Dialog background: `#F5F5F7`
  - Group boxes (`QGroupBox`): Clean 1px `#D0D0D4` border, 8px radius, bold header text.
  - Ok / Confirm button: Primary `#007AFF` button.
  - Cancel button: Secondary border button.

---

## 3. Implementation Scope

1. **`src/atbcmder/core/theme_manager.py`**:
   - Update `STYLISH_QSS` with the complete comprehensive Aqua Blue color system, controls, sliders, group boxes, dialogs, and tooltips.
2. **`src/atbcmder/ui/delegates.py`**:
   - Ensure `MacFileItemDelegate` renders active selection in `#007AFF` and inactive selection in `rgba(0, 122, 255, 0.12)`.
3. **`src/atbcmder/ui/segmented_control.py` & `src/atbcmder/ui/storage_meter.py`**:
   - Verify `MacSegmentedControl` and `MacStorageMeter` use `#007AFF` accents in `stylish` mode.
4. **`src/atbcmder/ui/audio_player_dialog.py` & `src/atbcmder/ui/quick_view_panel.py`**:
   - Ensure player scrubbers and viewer controls respond to `STYLISH_QSS` styling.

---

## 4. Verification & Testing

- **Automated Tests**:
  - `tests/test_theme_manager.py`: Validate `STYLISH_QSS` tokens and rules.
  - `tests/test_stylish_table_view.py`: Validate active and inactive selection colors.
  - Full suite run: `tests/test_stylish_table_view.py tests/test_breadcrumb_bar.py tests/test_storage_meter.py tests/test_segmented_control.py tests/test_theme_manager.py tests/test_page_general_theme.py`.
- **Visual Validation**:
  - Launch app in `stylish` theme and verify file manager, dialogs, tooltips, and media players.
