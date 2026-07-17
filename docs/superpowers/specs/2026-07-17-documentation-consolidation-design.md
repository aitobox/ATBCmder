# Documentation Consolidation Design

## Overview
This design outlines the plan to consolidate the fragmented documentation currently scattered across `docs/plans`, `docs/superpowers/plans`, and `docs/superpowers/specs` into the unified `docs/wiki/design` directory. 

## Approach
We will use a **Granular Feature Consolidation** approach (Option 3). Documents will be merged based on specific feature functionalities rather than massive monolithic module files. 

For each feature, all related plan and design files will be stitched together into a single Markdown file placed in `docs/wiki/design`. The original files in the source directories will be permanently deleted after the successful merge.

## Target Mapping (New files in `docs/wiki/design/`)

### File System & VFS
- `archive_features.md` <- `archive-features.md` + `archive-features-design.md`
- `archive_vfs.md` <- `archive-vfs.md` + `archive-vfs-design.md`
- `network_vfs.md` <- `network-vfs-plan.md` + `network-vfs-design.md`

### Views & UI
- `tree_view.md` <- `tree-view.md` + `tree-view-design.md`
- `branch_view.md` <- `branch-view-enhancement.md`
- `favorite_tabs.md` <- `favorite-tabs-design.md`
- `auto_refresh.md` <- `auto-refresh-plan.md` + `auto-refresh-design.md`
- `massive_tooltips.md` <- `massive-tooltips-plan.md` + `massive-tooltips-design.md`
- `auto_fit_columns.md` <- `auto-fit-columns-design.md`
- `directory_hotlist.md` <- `directory-hotlist-crud-design.md`
- `quicksearch.md` <- `quicksearch-design.md`
- `qinputdialog_patch.md` <- `qinputdialog-patch-plan.md` + `qinputdialog-patch-design.md`

### Commands & Hotkeys
- `hotkeys.md` <- `hotkeys-complete-integration.md` + `hotkeys-complete-design.md` + `secondary-shortcut-design.md`
- `toolbar.md` <- `toolbar-implementation-design.md`
- `semantic_command.md` <- `semantic-command.md` + `semantic-command-templates-design.md`
- `full_command_parity.md` <- `full-command-parity.md`

### Media & Viewers
- `audio_player.md` <- `audio-player-background.md` + `audio-player-background-design.md`
- `pdf_viewer.md` <- `pdf-viewer-refactor-design.md`
- `thumbnails.md` <- `thumbnails-bug-fix.md` + `thumbnails-bug-fix-design.md`

### Architecture & Mechanisms
- `i18n.md` <- `i18n-multilingual-support.md` + `i18n-audit.md` + `i18n-audit-design.md` + `system-language-follow.md` + `system-language-follow-design.md`
- `config_management.md` <- `config-management-design.md` + `settings-options-migration.md` + `refactor-tests-mock-config.md`
- `doublecmd_refactor.md` <- `doublecmd-phase2-plan.md` + `doublecmd-refactor-plan.md` + `doublecmd-refactor-design.md` + `repository-reorganization.md` + `repository-reorganization-design.md`

## Document Structure inside New Files
Each consolidated document will typically include:
1. **Goal / Context** (Derived from older Plans)
2. **Implementation Plan** (Steps and priorities)
3. **Architecture / Design** (Derived from older Design specs)

## Clean Up Phase
Once a merged file is created and verified, the corresponding source files will be removed via standard `git rm` (if tracked) or standard deletion to keep the repository clean.
