# ATBCmder Help Booklet Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Create a comprehensive, markdown-based help booklet for ATBCmder, targeting everyday users with an advanced section for power users.

**Architecture:** A multi-page markdown documentation set located in `docs/help/`, utilizing existing design documents in `docs/wiki/design/` as the source material.

**Tech Stack:** Markdown

## Global Constraints

- Output must be in Markdown (`.md`) format.
- Output location is exactly `docs/help/`.
- UI Images are placed in `docs/help/images/`.
- Language must be simple, accessible, and in English.

---

### Task 1: Setup and Index creation

**Files:**
- Create: `docs/help/index.md`
- Create: `docs/help/images/` (directory)

**Interfaces:**
- Consumes: `docs/superpowers/specs/2026-07-18-help-booklet-design.md`
- Produces: The main entry point for the booklet.

- [ ] **Step 1: Create directories**

Run: `mkdir -p docs/help/images`
Expected: Directories created successfully.

- [ ] **Step 2: Write index.md**

Synthesize the Table of Contents outlined in the design spec into a welcome page. Write it to `docs/help/index.md`. Include a brief welcome message.

- [ ] **Step 3: Verify index.md exists**

Run: `ls -la docs/help/index.md`
Expected: PASS (file exists)

- [ ] **Step 4: Commit**

```bash
git add docs/help/
git commit -m "docs: create help booklet index and images dir"
```

---

### Task 2: Getting Started Guide

**Files:**
- Create: `docs/help/01_getting_started.md`

**Interfaces:**
- Consumes: `docs/wiki/design/middle-toolbar.md`, `docs/wiki/design/toolbar.md`, `docs/wiki/design/i18n.md`
- Produces: `docs/help/01_getting_started.md`

- [ ] **Step 1: Read source materials**

Read the design docs for toolbars and i18n to understand the basic layout and language configuration.

- [ ] **Step 2: Write 01_getting_started.md**

Write the markdown file covering: The Dual Panel Philosophy, Layout (Toolbars), and Internationalization. Place UI image placeholders using `![Placeholder Name](images/placeholder_name.png)` if needed.

- [ ] **Step 3: Verify file exists**

Run: `ls -la docs/help/01_getting_started.md`
Expected: PASS (file exists)

- [ ] **Step 4: Commit**

```bash
git add docs/help/01_getting_started.md
git commit -m "docs: add getting started guide"
```

---

### Task 3: Navigation Guide

**Files:**
- Create: `docs/help/02_navigation.md`

**Interfaces:**
- Consumes: `docs/wiki/design/tree_view.md`, `docs/wiki/design/favorite_tabs.md`, `docs/wiki/design/directory_hotlist.md`, `docs/wiki/design/quicksearch.md`, `docs/wiki/design/hotkeys.md`, `docs/wiki/design/auto_fit_columns.md`
- Produces: `docs/help/02_navigation.md`

- [ ] **Step 1: Read source materials**

Read the tree view, tabs, hotlist, quick search, hotkeys, and auto-fit columns design docs.

- [ ] **Step 2: Write 02_navigation.md**

Write the markdown file covering: Tree View, Folder Tabs & Favorites (Directory Hotlist), Quick Search, Essential Keyboard Shortcuts (Hotkeys), and Auto-fitting columns.

- [ ] **Step 3: Verify file exists**

Run: `ls -la docs/help/02_navigation.md`
Expected: PASS (file exists)

- [ ] **Step 4: Commit**

```bash
git add docs/help/02_navigation.md
git commit -m "docs: add navigation guide"
```

---

### Task 4: File Management Guide

**Files:**
- Create: `docs/help/03_file_management.md`

**Interfaces:**
- Consumes: `docs/wiki/design/audio_player.md`, `docs/wiki/design/pdf_viewer.md`, `docs/wiki/design/thumbnails.md`, `docs/wiki/design/massive_tooltips.md`, `docs/wiki/design/auto_refresh.md`
- Produces: `docs/help/03_file_management.md`

- [ ] **Step 1: Read source materials**

Read the design docs for audio player, pdf viewer, thumbnails, tooltips, and auto refresh.

- [ ] **Step 2: Write 03_file_management.md**

Write the markdown file covering: Previewing Media (Audio/PDF), Thumbnails, Massive Tooltips, and Auto-refresh.

- [ ] **Step 3: Verify file exists**

Run: `ls -la docs/help/03_file_management.md`
Expected: PASS (file exists)

- [ ] **Step 4: Commit**

```bash
git add docs/help/03_file_management.md
git commit -m "docs: add file management guide"
```

---

### Task 5: Advanced Features Guide

**Files:**
- Create: `docs/help/04_advanced_features.md`

**Interfaces:**
- Consumes: `docs/wiki/design/network_vfs.md`, `docs/wiki/design/archive_features.md`, `docs/wiki/design/archive_vfs.md`, `docs/wiki/design/branch_view.md`, `docs/wiki/design/semantic_command.md`, `docs/wiki/design/full_command_parity.md`, `docs/wiki/design/config_management.md`
- Produces: `docs/help/04_advanced_features.md`

- [ ] **Step 1: Read source materials**

Read the design docs for network VFS, archives, branch view, semantic commands, command parity, and config management.

- [ ] **Step 2: Write 04_advanced_features.md**

Write the markdown file covering all the advanced power-user features.

- [ ] **Step 3: Verify file exists**

Run: `ls -la docs/help/04_advanced_features.md`
Expected: PASS (file exists)

- [ ] **Step 4: Commit**

```bash
git add docs/help/04_advanced_features.md
git commit -m "docs: add advanced features guide"
```

---

### Task 6: FAQ and How-Tos

**Files:**
- Create: `docs/help/05_faq_howtos.md`

**Interfaces:**
- Consumes: Synthesized context from all prior docs.
- Produces: `docs/help/05_faq_howtos.md`

- [ ] **Step 1: Formulate FAQs**

Review the major use-cases from previous guides and formulate actionable questions (e.g., "How do I extract an archive?", "How do I connect to FTP?").

- [ ] **Step 2: Write 05_faq_howtos.md**

Write the markdown file containing the compiled FAQ and Task-based quick reference.

- [ ] **Step 3: Verify file exists**

Run: `ls -la docs/help/05_faq_howtos.md`
Expected: PASS (file exists)

- [ ] **Step 4: Commit**

```bash
git add docs/help/05_faq_howtos.md
git commit -m "docs: add FAQ and howtos guide"
```
