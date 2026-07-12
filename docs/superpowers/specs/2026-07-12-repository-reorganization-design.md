# Repository Reorganization Design

## Overview
This document outlines the directory structure and file migration plan for moving the Python port of Double Commander (`atbcmder`) from the `aitobox/doublecmd` repository to the new `aitobox/ATBCmder` repository.

## Approach
The reorganization will use the **`src/` layout** pattern, which is the recommended best practice for modern Python projects. This pattern separates the package source code from tests, scripts, and documentation, ensuring reliable packaging and testing.

## Directory Structure
The new repository (`aitobox/ATBCmder`) will be structured as follows:

```text
ATBCmder/
├── pyproject.toml       # Modern Python packaging configuration
├── README.md            # Project documentation (exists)
├── .gitignore           # Git ignore rules (exists)
├── docs/                # Project documentation
│   ├── superpowers/     # Agent/Design specifications
│   └── ...              # Other docs copied from atbcmder
├── scripts/             # Development, build, and CI/CD scripts
│   └── doublecmd_py.sh  # Launch script (renamed/adapted if necessary)
├── tests/               # Pytest test suite
└── src/                 # Source root
    └── atbcmder/        # Main application package
        ├── __init__.py
        ├── main.py      # Entrypoint
        ├── core/        # Core business logic and VFS
        ├── ui/          # PySide6 user interface
        ├── vfs/         # Virtual file systems
        ├── plugins/     # Application plugins
        ├── utils/       # Utility functions
        ├── deep/        # Background/deep scan tasks
        ├── resources/   # Packaged static assets (icons, styles)
        └── locale/      # Packaged translation files (.po/.mo)
```

## Migration Steps
1. **Prepare ATBCmder**: Ensure `.gitignore` and other root files are updated.
2. **Copy Non-Source Files**: 
   - Copy `tests/`, `docs/`, `scripts/` from `doublecmd/src/atbcmder/` to `ATBCmder/`.
   - Copy `.agents`, `.omo`, `.superpowers`, `AGENTS.md`, `opencode.json` if applicable.
3. **Copy Source Files**:
   - Create `src/atbcmder/`.
   - Copy `core/`, `ui/`, `vfs/`, `plugins/`, `utils/`, `deep/`, `resources/`, `locale/` into `src/atbcmder/`.
   - Copy `main.py` and `__init__.py` into `src/atbcmder/`.
4. **Update Imports and Paths**:
   - Change package imports (if they use absolute imports referring to `atbcmder`). Since the original code often used relative imports (e.g. `from .core import i18n`), many will work out-of-the-box. Any absolute imports will be updated from `atbcmder` to `atbcmder`.
   - Update launch scripts (like `doublecmd_py.sh`) to point to `src/atbcmder/main.py`.
5. **Configuration Files**:
   - Create a basic `pyproject.toml` to define dependencies and package structure.

## Verification
- Run tests using `pytest tests/` (with `PYTHONPATH=src`).
- Run the application using the updated launch script to verify successful execution and resource loading.
