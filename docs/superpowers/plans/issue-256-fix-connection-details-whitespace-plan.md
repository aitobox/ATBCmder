# Plan: Issue #256

1. TDD: `tests/vfs/test_network_connection_form.py::test_connection_details_title_stays_compact_and_top_aligned`
   parametrized over ftp/ftps/sftp/smb/webdav/webdavs/gdrive/dropbox. Asserts title height near its sizeHint,
   title at top, first row directly under the title, and no gap from hidden rows. Verify it fails (8/8).
2. Edit `src/atbcmder/ui/network_connection_dialog.py`: trailing stretch + setRowVisible for key row.
3. Verify: `pytest tests/vfs -q`, full suite, `ruff check src`.
