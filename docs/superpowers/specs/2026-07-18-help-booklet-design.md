# ATBCmder Help Booklet Design

## Objective
Create a comprehensive, easy-to-read user manual/booklet in markdown format. This booklet will help users understand ATBCmder's basic features and how to use them, while also providing a dedicated section for power users to explore advanced capabilities.

## Requirements
1. **Output Format**: Markdown (`.md`).
2. **Location**: All documents must be placed in the `docs/help/` directory.
3. **Images/UI Examples**: Any required screenshots or UI visual aids should be placed in `docs/help/images/`.
4. **Language Style**: Simple, accessible, and concise. Avoid overly long paragraphs. Explain concepts clearly.
5. **Language**: The first version must be written entirely in English.
6. **Target Audience**: Primarily everyday end-users, with a dedicated advanced section for power users, and a final FAQ/How-To section.

## Architecture & Structure
The booklet will follow a multi-page book structure, tied together by an index file serving as the Table of Contents.

### Proposed Files
1. **`docs/help/index.md`** - Welcome to ATBCmder (Table of Contents)
2. **`docs/help/01_getting_started.md`** - Getting Started
   - The Dual Panel Philosophy
   - Understanding the Layout (Top Toolbar & Middle Toolbar)
   - Changing the Language (Internationalization)
3. **`docs/help/02_navigation.md`** - Navigating Like a Pro
   - Using the Tree View
   - Folder Tabs, Favorite Tabs & Directory Hotlist
   - Finding things instantly with Quick Search
   - Essential Keyboard Shortcuts (Hotkeys)
   - Auto-fitting columns for better readability
4. **`docs/help/03_file_management.md`** - Working With Files
   - Previewing Media: Built-in Audio Player & PDF Viewer
   - Visualizing Files: Thumbnails & Massive Tooltips
   - Real-time updates (Auto-refresh)
5. **`docs/help/04_advanced_features.md`** - Advanced Features (For Power Users)
   - Connecting to Remote Servers (Network VFS)
   - Mastering Archives (Archive Features & Archive VFS)
   - Exploring deep folders with Branch View (Flat View)
   - Supercharging workflows with Semantic Commands & Command Parity
   - Under the hood: Configuration Management
6. **`docs/help/05_faq_howtos.md`** - How-To Guides & FAQ
   - Task-based quick references (e.g., How do I connect to an FTP server?, How do I extract a ZIP?, How do I play an audio file?)

## Data Source
The booklet will be synthesized from the existing engineering design documents located in `docs/wiki/design/`.

## Spec Self-Review
- **Placeholder scan:** No TBDs or TODOs are present.
- **Internal consistency:** The structure logically flows from beginner to advanced.
- **Scope check:** The scope is strictly documentation creation based on existing knowledge base.
- **Ambiguity check:** Requirements are explicitly defined including the output language and tone.
