"""Import of a library that is not needed to run the application, with a helpful error. Qt-free."""
from __future__ import annotations

import importlib
from types import ModuleType

from atbcmder.core.i18n import safe_tr


class MissingPackageError(ImportError):
    """An optional library is not installed; the message is already translated."""

    def __init__(self, package: str) -> None:
        super().__init__(safe_tr("This needs the optional Python package '%s'.", package))
        self.package = package


def require(module: str, package: str = "") -> ModuleType:
    """Import *module*, which the PyPI project *package* provides (the same name by default)."""
    try:
        return importlib.import_module(module)
    except ImportError as exc:
        raise MissingPackageError(package or module.partition(".")[0]) from exc
