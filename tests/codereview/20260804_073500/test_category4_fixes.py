"""
Category 4 Verification Tests: Code Architecture & Organization.
Stored under timestamped directory tests/codereview/20260804_073500/ as required by audit workflow.
"""
import pytest
from atbcmder.vfs.exceptions import (
    VFSError,
    VFSConnectionError,
    VFSFileNotFoundError,
    VFSPermissionError,
    VFSOperationError
)
from atbcmder.core.elevation import WindowsElevator


def test_vfs_exceptions_hierarchy():
    err = VFSPermissionError("Access denied", path="/etc/secret")
    assert isinstance(err, VFSError)
    assert "Access denied (/etc/secret)" in str(err)
    assert isinstance(VFSConnectionError("Timeout"), VFSError)
    assert isinstance(VFSFileNotFoundError("Missing"), VFSError)
    assert isinstance(VFSOperationError("Write failed"), VFSError)


def test_windows_elevator_quote():
    elevator = WindowsElevator()
    quoted = elevator._quote('C:\\Program Files\\My App\\run.exe')
    assert quoted == '"C:\\Program Files\\My App\\run.exe"'
    
    quoted_with_space_and_quote = elevator._quote('hello "world"')
    assert 'hello' in quoted_with_space_and_quote
