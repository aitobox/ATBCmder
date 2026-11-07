# Plan — Issue #120 Credential hardening

Spec: `docs/superpowers/specs/issue-120-credential-hardening-spec.md`
Tests: `tests/codereview/20261107_020000/test_credential_hardening.py`

Chunk A (backup): write RED tests (iterations 10**12, 0, "abc", True → ValueError fast;
plaintext export without consent → ValueError; with consent → plain dict) → implement in
`credential_backup.py`, `config.py::export_all_to_zip`, `main_window.py::cmd_ExportConfiguration`.

Chunk B (LLM keys): RED tests (save puts key in keyring, XML empty; legacy XML migrates;
keyring write failure keeps XML; keyring read failure does not wipe blob; no write when
unchanged) → implement `_load_secrets/_store_secrets` in `llm_config.py`; conftest autouse
in-memory keyring for `atbcmder.core.llm_config`.

Chunk C (OAuth): RED tests (`?error=<script>` escaped; mismatched-state error doesn't end
flow; PKCE challenge = b64url(sha256(verifier)); auth URLs carry S256 challenge; Dropbox
token request carries verifier) → implement in `cloud_auth.py` and
`network_connection_dialog.py`.

Chunk D: `scripts/update_issue120_i18n.py` for new strings, run full suite.
