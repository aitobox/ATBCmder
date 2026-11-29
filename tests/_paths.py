"""Repository path constants for tests.

Import these instead of computing paths from ``__file__`` so that test modules can move
between ``tests/`` sub-packages without breaking::

    from tests._paths import REPO_ROOT, LOCALE_DIR
"""

from pathlib import Path

TESTS_ROOT = Path(__file__).resolve().parent
REPO_ROOT = TESTS_ROOT.parent
RAR_FIXTURES_DIR = TESTS_ROOT / "archive" / "fixtures" / "rar"
SRC_ROOT = REPO_ROOT / "src"
ATBCMDER_ROOT = SRC_ROOT / "atbcmder"
LOCALE_DIR = ATBCMDER_ROOT / "locale"
SCRIPTS_DIR = REPO_ROOT / "scripts"
BRIDGE_DIR = SRC_ROOT / "atbsys-bridge"
