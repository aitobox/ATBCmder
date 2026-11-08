# Spec: Issue #187 — Cloud drive detection & permission flow in macOS App Sandbox

## Problem
`get_cloud_drives()` uses `os.path.expanduser`, which resolves to the sandbox
container under MAS builds, so FileProvider drives (OneDrive, Dropbox, Google
Drive, iCloud) never appear. Unreadable cloud folders also fail silently.

## Design
1. `drive_utils.get_cloud_drives()` resolves every `~` path via
   `path_utils.expand_user()` (real home via `pwd` when sandboxed).
2. `VolumeInfo` gains `accessible: bool = True`. Cloud entries are marked
   `accessible=False` when `is_dir_readable()` fails.
3. When `~/Library/CloudStorage` exists but cannot be listed (sandbox, no
   grant), probe `/Applications/{OneDrive,Dropbox,Google Drive,Box}.app` and
   add one placeholder entry per installed app pointing at
   `~/Library/CloudStorage` (`accessible=False`, provider in `device`).
4. `FilePanel._on_drive_combo_changed()`: for a local path under the sandbox
   that is not readable, open `PermissionOnboardingDialog(target_path=path)`.
   On grant: refresh the drive list and navigate; on cancel: re-sync combo to
   the current path. Non-sandboxed behaviour is unchanged.
5. Unreadable cloud items get a tooltip hint ("Access required — select to grant").

## Decisions (autonomous, >=90%)
- Placeholder target is the `CloudStorage` root: the per-domain folder names
  (e.g. `OneDrive-Personal`) are unknowable without read access, and
  `promote_grant_path` promotes it to the real home anyway.
- Placeholders bypass realpath dedupe (they share a target) but are deduped
  by provider.

## Task List
- [x] Task 1: Resolve cloud paths via expand_user (TDD)
- [x] Task 2: Accessible flag + app-probe placeholders (TDD)
- [x] Task 3: Permission onboarding on drive combo selection (TDD)
- [x] Task 4: i18n for new strings
- [x] Task 5: Full test suite pass + audit
