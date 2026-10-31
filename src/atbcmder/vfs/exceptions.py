"""
Unified VFS exception hierarchy.
Normalizes error handling across network VFS backends (FTP, SFTP, SMB, WebDAV).
"""

class VFSError(Exception):
    """Base exception for all Virtual File System errors."""
    def __init__(self, message: str = "", path: str = "", original_error: Exception | None = None) -> None:
        super().__init__(message)
        self.message = message
        self.path = path
        self.original_error = original_error

    def __str__(self) -> str:
        if self.path:
            return f"{self.message} ({self.path})"
        return self.message


class VFSConnectionError(VFSError):
    """Raised when connection, authentication, or network socket fails."""
    pass


class VFSFileNotFoundError(VFSError):
    """Raised when a specified remote file or directory does not exist."""
    pass


class VFSPermissionError(VFSError):
    """Raised when access is denied or permissions are insufficient."""
    pass


class VFSOperationError(VFSError):
    """Raised when a remote file operation (read/write/delete/rename) fails."""
    pass


class VFSTransferCancelledError(VFSError):
    """Raised inside a progress_callback when the user cancels a transfer mid-stream."""
    pass

