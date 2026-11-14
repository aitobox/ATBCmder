# ATBCmder Python Edition
from .core.version_manager import get_current_version
__version__ = get_current_version()
__app_name__ = "ATBCmder"

# Apply global QMessageBox / QDialog keyboard focus patch
from .utils import qmessagebox_patch  # noqa: F401

