# Anchored Summary — DoubleCMD Python Edition

## Objective
- Implement Archive Virtual File System (VFS) for zip/tar/7z archives as native file panels in DoubleCMD.
- Reorganize the Python project files into the `src/atbcmder/` layout, separating from the original Pascal DoubleCommand project.

## Important Details
- Branch: `main`
- Target macOS native patterns, PySide6, Python 3.12+, with `conda run -n ATBDoubleCMD` for Python env
- Test command: `PYTHONPATH=src conda run -n ATBCmder python -m pytest tests/`
- Pre-existing uncommitted changes on branch: iterative `calc_dir_size` refactor in `src/atbcmder/core/file_ops.py`, minor changes in `src/atbcmder/ui/file_panel.py`
- Activation chain: `cmd_Open` → `FilePanelTab._on_activated_entry(entry)` → if dir: `navigate_to` or `navigate_parent`; if file: detects `.zip`/`.tar`/`.7z` → `vfs://{path}/` or emits `activated_entry` signal up to `main_window.py`
- User confirmed: moved all root-level ad-hoc scripts (`patch_*.py`, `fix_*.py`, `test_*.py`) into `scripts/`
- Python project root reorganized: source (`src/atbcmder/core/`, `src/atbcmder/ui/`), tests (`tests/`), scripts (`scripts/`), docs (`docs/`), config (`opencode.json`, `scripts/ATBCmder_py.sh`)
- Runtime agent directories at root (`.omo/`, `.superpowers/`, `.agents/`), added to `.gitignore`
- Total project dir: `ATBCmder/`
