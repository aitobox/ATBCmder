# Plan — Issue #117
1. Tests in tests/codereview/20261106_170000/test_sftp_host_key.py using a real paramiko in-process stub SSH server (thread + socketpair-free localhost socket) with a generated host key; run → RED.
2. Add src/atbcmder/vfs/sftp_fsspec.py; register lazily in vfs_manager; use in get_fs; remove dead TOFU block → GREEN.
3. SFTPVFS.connect: set last_error via shared host_key_error_message().
4. Replace tests/codereview/20261031_182000 legacy `fs.ssh` mock test; scripts/update_issue117_i18n.py adds string to .pot + 31 .po, compiles .mo.
5. PYTHONPATH=src pytest focused, then tests/ -q (baseline: 2 pre-existing failures).
