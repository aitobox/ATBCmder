# Issue #87 verification

## Behavior and scope

Drive v3 first uses bundled static discovery with the disk discovery cache disabled. Only `UnknownApiNameOrVersion` triggers a single online-discovery build. Failed online discovery returns localized guidance; it does not expose the raw SDK error or token data. The existing reauthorization exception remains visible to the connection manager. Reconnect and failed probes close services and clear stale status/cache state; successful connections clear previous error messages.

The four Nuitka entrypoints already include Google client/auth packages and `--include-package-data=googleapiclient` after PR #90. Their existing packaging tests remain green; no redundant build script edits are needed.

The Pascal reference `.doublecmd/plugins/wfx/MacCloud/src/wfx/ui/uwfxoptionsoauth2.pas` handles authorization failures separately from the subsequent status refresh. Its drivers do not contain Google Drive discovery logic. The Python-specific fallback follows the installed SDK and [Google's discovery implementation](https://github.com/googleapis/google-api-python-client/blob/main/googleapiclient/discovery.py).

## Regressions and catalogs

Tests retain real `googleapiclient.discovery.build`, credential handling, service construction, quota probing and file listing. Only external HTTP/token storage is controlled. Removing static data reproduced the original error before implementation. Initial RED: 7 failed, 2 baseline successes. Runtime fallback and connection state tests then passed.

Localization RED: 32 failing catalog/language tests; final targeted cloud and i18n verification: **105 passed**. The new tests cover all 31 compiled catalogs and language switching on the same driver. String extraction completed with zero warnings (3383 unique messages).

Ran `sync_all_translations.sync_locale` scoped to these three curated messages per locale and `compile_mo` across all 31 locales. Preserved original PO formatting after synchronization. Compared every final compiled catalog against origin/main: **exactly 3 added messages per locale, no removed entries, no changed existing translations**. Full translation-quality backlog #88 is unchanged.

Four shell syntax checks, cloud SDK preflight, placeholder/table validation and `git diff --check` pass.

## Independent review and baseline

A fresh independent review of e27e1852..2abce2ac found no actionable findings. It inspected all five review-focus paths and the SDK's real discovery behavior. Existing authentication string classification, SDK timeout/retry defaults and transfer handling remain outside this repair.

Live anonymous Google Drive v3 discovery and request construction succeeded with `static_discovery=False`; no authenticated API request was made. This machine has zero saved Google Drive connections, so no live authorized account probe was possible.

Two offscreen UI failures were independently reproduced on an untouched `git archive origin/main`:

- `tests/test_options_system_status_capsule.py::test_main_window_set_status_widget_visible`
- `tests/test_paywall_dialog.py::test_main_window_toolbar_badge_position_and_click`

Both reproduce the previous run's baseline failures. Do not count them as passing or attribute them to this VFS patch.

## Final local verification

Full pytest: **3196 passed, 6 skipped, 2 failed** in 1060.43 seconds. The only failures are the two UI tests above, both reproduced on untouched origin/main. The local full suite is not green; no assertions were weakened or tests excluded.

Nuitka 4.1.3 produced a standalone ARM64 macOS app containing the actual GDriveVFS driver, Google client/auth modules, 605 Google discovery data files and certifi data. It compiled 550 C files and linked 551 inputs. The executable ran from `/tmp` with PYTHONPATH, PYTHONHOME, PYTHONSTARTUP and PYTHONUSERBASE unset.

All four compiled-driver scenarios passed:

- Bundled discovery: quota probe and root file listing succeed without a discovery HTTP request.
- Physically remove `googleapiclient/discovery_cache/documents/drive.v3.json`: one online-discovery request restores probe and file listing.
- Missing document plus discovery network failure: localized actionable failure and cleared connection state.
- Missing document plus revoked authorization: VFSAuthExpiredError propagates and service state is cleared.

The removed data file was restored afterward. The smoke entry uses controlled HTTP and synthetic credentials; the live public discovery probe is recorded separately. Final merge remains gated on PR CI. A signed production installation and live OAuth account access are separate release validation: the smoke uses synthetic credentials and controlled HTTP and must not be described as a live Google account connection.
