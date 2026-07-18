# Documentation Consolidation Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Consolidate multiple scattered markdown files in `docs/plans`, `docs/superpowers/plans`, and `docs/superpowers/specs` into unified feature documents in `docs/wiki/design`, then delete the old source files.

**Architecture:** Use a standalone Python script (`scripts/consolidate_docs.py`) to systematically map, concatenate, and output the target files, followed by deleting the source files. This avoids massive manual tool calls and token exhaustion while cleanly managing the I/O operations.

**Tech Stack:** Python 3 (built-in `os` and `pathlib` modules)

## Global Constraints

- Preserve all original text content during the merge.
- Target directory is `docs/wiki/design`.
- All original files must be deleted after being successfully merged.

---

### Task 1: Create the consolidation script

**Files:**
- Create: `scripts/consolidate_docs.py`

**Interfaces:**
- Consumes: Existing markdown files in `docs/plans`, `docs/superpowers/plans`, `docs/superpowers/specs`.
- Produces: Output markdown files in `docs/wiki/design`.

- [ ] **Step 1: Write the python script implementation**

```python
import os
from pathlib import Path

ROOT = Path('/Users/brainzhang/work/aitobox/ATBCmder')

# Map of target file -> list of source files (relative to ROOT)
MAPPING = {
    'docs/wiki/design/archive_features.md': [
        'docs/superpowers/plans/2026-07-07-archive-features.md',
        'docs/superpowers/specs/2026-07-07-archive-features-design.md'
    ],
    'docs/wiki/design/archive_vfs.md': [
        'docs/superpowers/plans/2026-07-07-archive-vfs.md',
        'docs/superpowers/specs/2026-07-07-archive-vfs-design.md'
    ],
    'docs/wiki/design/network_vfs.md': [
        'docs/superpowers/plans/2026-07-11-network-vfs-plan.md',
        'docs/superpowers/specs/2026-07-11-network-vfs-design.md'
    ],
    'docs/wiki/design/tree_view.md': [
        'docs/superpowers/plans/2026-07-12-tree-view.md',
        'docs/superpowers/specs/2026-07-12-tree-view-design.md'
    ],
    'docs/wiki/design/branch_view.md': [
        'docs/superpowers/plans/2026-07-13-branch-view-enhancement.md'
    ],
    'docs/wiki/design/favorite_tabs.md': [
        'docs/superpowers/specs/2026-07-17-favorite-tabs-design.md'
    ],
    'docs/wiki/design/auto_refresh.md': [
        'docs/superpowers/plans/2026-07-17-auto-refresh-plan.md',
        'docs/superpowers/specs/2026-07-17-auto-refresh-design.md'
    ],
    'docs/wiki/design/massive_tooltips.md': [
        'docs/superpowers/plans/2026-07-16-massive-tooltips-plan.md',
        'docs/superpowers/specs/2026-07-16-massive-tooltips-design.md'
    ],
    'docs/wiki/design/auto_fit_columns.md': [
        'docs/superpowers/specs/2026-07-15-auto-fit-columns-design.md'
    ],
    'docs/wiki/design/directory_hotlist.md': [
        'docs/superpowers/specs/2026-07-12-directory-hotlist-crud-design.md'
    ],
    'docs/wiki/design/quicksearch.md': [
        'docs/superpowers/specs/2026-07-14-quicksearch-design.md'
    ],
    'docs/wiki/design/qinputdialog_patch.md': [
        'docs/superpowers/plans/2026-07-12-qinputdialog-patch-plan.md',
        'docs/superpowers/specs/2026-07-12-qinputdialog-patch-design.md'
    ],
    'docs/wiki/design/hotkeys.md': [
        'docs/superpowers/plans/2026-07-11-hotkeys-complete-integration.md',
        'docs/superpowers/specs/2026-07-11-hotkeys-complete-design.md',
        'docs/superpowers/specs/2026-07-14-secondary-shortcut-design.md'
    ],
    'docs/wiki/design/toolbar.md': [
        'docs/superpowers/specs/2026-07-11-toolbar-implementation-design.md'
    ],
    'docs/wiki/design/semantic_command.md': [
        'docs/wiki/design/semantic-command.md',
        'docs/superpowers/specs/2026-07-16-semantic-command-templates-design.md'
    ],
    'docs/wiki/design/full_command_parity.md': [
        'docs/plans/2026-06-24-full-command-parity.md'
    ],
    'docs/wiki/design/audio_player.md': [
        'docs/superpowers/plans/2026-07-14-audio-player-background.md',
        'docs/superpowers/specs/2026-07-14-audio-player-background-design.md'
    ],
    'docs/wiki/design/pdf_viewer.md': [
        'docs/superpowers/specs/2026-07-14-pdf-viewer-refactor-design.md'
    ],
    'docs/wiki/design/thumbnails.md': [
        'docs/superpowers/plans/2026-07-14-thumbnails-bug-fix.md',
        'docs/superpowers/specs/2026-07-14-thumbnails-bug-fix-design.md'
    ],
    'docs/wiki/design/i18n.md': [
        'docs/plans/2026-07-09-i18n-multilingual-support.md',
        'docs/superpowers/plans/2026-07-16-i18n-audit.md',
        'docs/superpowers/specs/2026-07-16-i18n-audit-design.md',
        'docs/superpowers/plans/2026-07-17-system-language-follow.md',
        'docs/superpowers/specs/2026-07-17-system-language-follow-design.md'
    ],
    'docs/wiki/design/config_management.md': [
        'docs/superpowers/specs/2026-07-17-config-management-design.md',
        'docs/plans/2026-07-08-settings-options-migration.md',
        'docs/plans/2026-06-24-refactor-tests-mock-config.md'
    ],
    'docs/wiki/design/doublecmd_refactor.md': [
        'docs/superpowers/plans/2026-07-06-doublecmd-phase2-plan.md',
        'docs/superpowers/plans/2026-07-06-doublecmd-refactor-plan.md',
        'docs/superpowers/specs/2026-07-06-doublecmd-refactor-design.md',
        'docs/superpowers/plans/2026-07-12-repository-reorganization.md',
        'docs/superpowers/specs/2026-07-12-repository-reorganization-design.md'
    ]
}

def main():
    target_dir = ROOT / 'docs' / 'wiki' / 'design'
    target_dir.mkdir(parents=True, exist_ok=True)
    
    files_to_delete = []

    for target_rel, sources in MAPPING.items():
        target_path = ROOT / target_rel
        content = []
        for src in sources:
            src_path = ROOT / src
            if src_path.exists():
                content.append(f"<!-- Source: {src} -->\\n\\n")
                content.append(src_path.read_text(encoding='utf-8'))
                content.append("\\n\\n---\\n\\n")
                
                if target_path != src_path:
                    files_to_delete.append(src_path)
            else:
                print(f"Warning: {src} not found.")

        if content:
            target_path.write_text("".join(content), encoding='utf-8')
            print(f"Generated {target_path}")

    # Delete the source files that were merged
    for f in set(files_to_delete):
        try:
            f.unlink()
            print(f"Deleted {f}")
        except FileNotFoundError:
            pass

if __name__ == '__main__':
    main()
```

- [ ] **Step 2: Commit the script**

```bash
git add scripts/consolidate_docs.py
git commit -m "chore: add script to consolidate documentation"
```

### Task 2: Execute Consolidation

**Files:**
- Create: Various `.md` files in `docs/wiki/design/`
- Delete: Various `.md` files in `docs/plans/`, `docs/superpowers/plans/`, `docs/superpowers/specs/`

**Interfaces:** N/A

- [ ] **Step 1: Run the script**

```bash
python scripts/consolidate_docs.py
```

- [ ] **Step 2: Commit the documentation reorganization**

```bash
git add docs/
git commit -m "docs: consolidate plan and spec documents into wiki design feature docs"
```
