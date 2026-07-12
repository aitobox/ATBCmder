# Repository Reorganization Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Move the Double Commander Python port codebase to the ATBCmder repository using a standard `src/` layout.

**Architecture:** Use `src/atbcmder` as the root package, separating `tests`, `docs`, and `scripts` at the top level.

**Tech Stack:** Python 3.12+, PySide6, pytest

## Global Constraints

- Use `cp -a` or `rsync` to preserve file attributes when copying.
- Do not modify logic; only paths and imports if necessary.

---

### Task 1: Scaffolding and Top-Level Files

**Files:**
- Create: `pyproject.toml`
- Create: `src/atbcmder/__init__.py`

- [ ] **Step 1: Create directory structure**

```bash
mkdir -p /Users/brainzhang/work/aitobox/ATBCmder/src/atbcmder
```

- [ ] **Step 2: Write basic pyproject.toml**

```toml
[build-system]
requires = ["setuptools>=61.0.0", "wheel"]
build-backend = "setuptools.build_meta"

[project]
name = "atbcmder"
version = "0.1.0"
description = "A modern, keyboard-native dual-panel file manager"
dependencies = [
    "PySide6>=6.6.0",
]

[tool.setuptools.packages.find]
where = ["src"]
```
Write this to `/Users/brainzhang/work/aitobox/ATBCmder/pyproject.toml`

- [ ] **Step 3: Copy __init__.py**

```bash
cp /Users/brainzhang/work/aitobox/doublecmd/src/atbcmder/__init__.py /Users/brainzhang/work/aitobox/ATBCmder/src/atbcmder/
```

- [ ] **Step 4: Commit**

```bash
cd /Users/brainzhang/work/aitobox/ATBCmder
git add pyproject.toml src/atbcmder/__init__.py
git commit -m "chore: initial pyproject.toml and src structure"
```

### Task 2: Migrate Non-Source Files

**Files:**
- Copy: `tests`, `docs`, `scripts`, `.agents`, `.omo`, `.superpowers`, `AGENTS.md`, `opencode.json`

- [ ] **Step 1: Copy top-level metadata and tools**

```bash
cd /Users/brainzhang/work/aitobox/ATBCmder
cp -a ../doublecmd/src/atbcmder/.agents .
cp -a ../doublecmd/src/atbcmder/.omo .
cp -a ../doublecmd/src/atbcmder/.superpowers .
cp ../doublecmd/src/atbcmder/AGENTS.md .
cp ../doublecmd/src/atbcmder/opencode.json .
```

- [ ] **Step 2: Copy docs, tests, and scripts**

```bash
cd /Users/brainzhang/work/aitobox/ATBCmder
cp -a ../doublecmd/src/atbcmder/docs/* docs/
cp -a ../doublecmd/src/atbcmder/scripts .
cp -a ../doublecmd/src/atbcmder/tests .
cp ../doublecmd/src/atbcmder/doublecmd_py.sh scripts/
```

- [ ] **Step 3: Commit**

```bash
cd /Users/brainzhang/work/aitobox/ATBCmder
git add .agents .omo .superpowers AGENTS.md opencode.json docs scripts tests
git commit -m "chore: migrate tests, docs, and top-level configs"
```

### Task 3: Migrate Source Code

**Files:**
- Copy: `core`, `ui`, `vfs`, `plugins`, `utils`, `deep`, `resources`, `locale`, `main.py`

- [ ] **Step 1: Copy main source folders**

```bash
cd /Users/brainzhang/work/aitobox/ATBCmder
cp -a ../doublecmd/src/atbcmder/core src/atbcmder/
cp -a ../doublecmd/src/atbcmder/ui src/atbcmder/
cp -a ../doublecmd/src/atbcmder/vfs src/atbcmder/
cp -a ../doublecmd/src/atbcmder/plugins src/atbcmder/
cp -a ../doublecmd/src/atbcmder/utils src/atbcmder/
cp -a ../doublecmd/src/atbcmder/deep src/atbcmder/
cp -a ../doublecmd/src/atbcmder/resources src/atbcmder/
cp -a ../doublecmd/src/atbcmder/locale src/atbcmder/
cp ../doublecmd/src/atbcmder/main.py src/atbcmder/
```

- [ ] **Step 2: Update doublecmd_py.sh launch path**

Modify `/Users/brainzhang/work/aitobox/ATBCmder/scripts/doublecmd_py.sh`:
```bash
sed -i '' 's/src/atbcmder/atbcmder/g' /Users/brainzhang/work/aitobox/ATBCmder/scripts/doublecmd_py.sh
sed -i '' 's/python -m atbcmder.main/PYTHONPATH=src python -m atbcmder.main/g' /Users/brainzhang/work/aitobox/ATBCmder/scripts/doublecmd_py.sh
```

- [ ] **Step 3: Update `tests/` imports**
```bash
cd /Users/brainzhang/work/aitobox/ATBCmder
find tests -name "*.py" -type f -exec sed -i '' 's/src/atbcmder/atbcmder/g' {} +
```

- [ ] **Step 4: Verify with Pytest**

```bash
cd /Users/brainzhang/work/aitobox/ATBCmder
PYTHONPATH=src conda run -n ATBDoubleCMD python -m pytest tests/
```
Expected: Tests should run and pass (or have the same 1 failure as before).

- [ ] **Step 5: Commit**

```bash
cd /Users/brainzhang/work/aitobox/ATBCmder
git add src/atbcmder scripts/doublecmd_py.sh tests/
git commit -m "refactor: migrate source code and rename atbcmder to atbcmder"
```
