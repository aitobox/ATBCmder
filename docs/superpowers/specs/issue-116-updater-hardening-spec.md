# Issue #116 — Updater hardening (TLS, verification, safe install)

## Decisions (autonomous, >=90% confidence)
- **TLS**: always verify. `ssl.create_default_context(cafile=certifi.where())` when certifi is importable, else the system store. Download and checksum URLs must be `https://`.
- **Trust anchor (the "needs decision" item)**: the app bundle inside the DMG must pass
  `codesign --verify --deep --strict`, `spctl --assess --type execute`, and its `TeamIdentifier`
  must equal the release Team ID `WC7C59Q92T` (the `TEAM_ID` used by `scripts/build_app_dmg.sh`;
  overridable via config `upgrade.team_id`). Signature is the primary check because it survives a
  compromised download server.
- **SHA-256**: if the listing publishes `<dmg>.sha256`, it is fetched (TLS, size-capped) and must match
  the streamed hash; mismatch deletes the file. `build_app_dmg.sh` now writes that sidecar.
- **Filename**: basename only, anchored `^ATBCmder[-_]?X.Y.Z[A-Za-z0-9._-]*\.dmg$`; anything else is ignored.
- **Size**: refuse Content-Length > 1 GiB, abort streaming past the cap, fail on short reads; write to `.part` then `os.replace`.
- **Install**: attach `-readonly -nobrowse -noautoopen`; verify; `ditto` to a temp sibling in `/Applications`;
  rename old -> backup, new -> target, remove backup (restore backup if swap fails); always detach (force fallback);
  delete DMG only on success. Raises `UpgradeError` with a translated message; no silent `open dmg` fallback.
  Non-macOS: opens the DMG and returns `False` so the UI says "opened for manual install", not "installed".
- **UI**: `InstallWorker(QThread)` runs the install; dialog shows "Installing…" and reports real success/failure.

## Task list
- [x] Task 1: TLS-verified context + https-only download/checksum URLs
- [x] Task 2: Anchored filename sanitizer + sha256 sidecar discovery
- [x] Task 3: DownloadWorker size cap, Content-Length check, .part + sha256 verify
- [x] Task 4: Signature/Team ID verification + atomic install, DMG detach, real errors
- [x] Task 5: InstallWorker off UI thread; dialog reports true outcome
- [x] Task 6: Translations (31 locales) for new strings
- [x] Task 7: Tests (tests/codereview/20261106_160000/test_upgrade_hardening.py) + full suite
