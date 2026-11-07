# Issue #120 — Credential hardening: plaintext backup/LLM keys, PBKDF2 DoS, OAuth callback XSS

Parent epic: #108 (Step 12 of 22). Scope is limited to the three findings below.

## 1. Credential backup (`core/credential_backup.py`)
- `export_credentials(password=None, *, allow_plaintext=False)`: without a password it
  now raises `ValueError` unless the caller passes `allow_plaintext=True`. The only UI
  caller (Export Configuration dialog) already shows a translated "Unencrypted
  Credentials Warning" Yes/No prompt; consent is threaded through
  `Config.export_all_to_zip(..., allow_plaintext_credentials=...)`.
- Import clamps PBKDF2 `iterations` to `[MIN_KDF_ITERATIONS=10_000, MAX_KDF_ITERATIONS=2_000_000]`.
  Out-of-range, non-integer, or bool values raise a translated `ValueError` *before*
  any key derivation, so a crafted backup cannot hang the app or weaken the KDF.

## 2. LLM API keys (`core/llm_config.py`)
- All `*_api_key` fields are persisted in the OS keyring (service `ATBCmder_LLM`,
  user `LLM_API_Keys_JSON`, one JSON blob — same pattern as VFS passwords).
- `atbllm.xml` stores the keys as empty strings, so config ZIP backups no longer leak them.
- Migration: non-empty keys found in XML on load are merged into the keyring (XML
  value wins — it is the only copy) and the XML is rewritten without them.
- Robustness:
  - Keyring read failure → keys from XML (if any) are kept in memory; the keyring blob is
    never overwritten with an empty/partial dict based on a failed read.
  - Keyring write failure (or `keyring` missing) → keys stay in XML (logged warning) so
    nothing is lost.
  - The keyring is only written when the key set actually changes (avoids Keychain prompts
    on every save).
- Tests isolate the keyring with an in-memory store (autouse fixture in `tests/conftest.py`)
  so the suite never touches the real Keychain.

## 3. OAuth loopback callback (`vfs/cloud_auth.py`)
- All values reflected into the callback HTML are `html.escape`d; pages are full UTF-8 documents.
- Requests whose `state` does not match are answered with 400 but **do not** end the flow
  (a stray/hostile `?error=` or `?code=` request can no longer abort a sign-in).
  Provider errors are accepted only with the matching `state` (RFC 6749 §4.1.2.1).
- `wait_for_callback` returns the result box for a genuine provider error so the UI shows
  the real reason instead of "timed out".
- PKCE (RFC 7636, S256): `generate_pkce_pair()`; `get_auth_url(..., code_challenge=)` and
  `exchange_code(..., code_verifier=)`; Google (Flow `code_verifier`) and Dropbox (token
  endpoint `code_verifier`) both support it. `CloudAuthWorker` uses it.

## Out of scope
Including LLM keys in the encrypted credential export; other epic subtasks.

## Task checklist
- [ ] Task 1: Tests for iteration clamping and plaintext-export consent
- [ ] Task 2: Implement clamping + `allow_plaintext` and thread consent through Config/UI
- [ ] Task 3: Tests for LLM key keyring storage, migration, failure fallbacks
- [ ] Task 4: Implement keyring-backed LLM keys + conftest keyring isolation
- [ ] Task 5: Tests for escaped callback output, state-gated errors, PKCE
- [ ] Task 6: Implement callback escaping, state gating, PKCE + worker wiring
- [ ] Task 7: i18n for new strings in all 31 locales; full suite green
