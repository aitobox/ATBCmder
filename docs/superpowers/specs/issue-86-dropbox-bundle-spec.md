# Issue #86: Complete cloud SDK packaging

The four Nuitka entry points must ship Dropbox and its Stone runtime. Currently all four explicitly exclude Stone. The selected issue is the oldest unblocked high-priority bug; no open issue or PR was active. Work is authorized through merge in single-issue, serial mode.

## Design and alternatives

Use explicit package includes in each existing build command and a shared, standard-library-only Python preflight. This keeps the existing build interfaces and makes dependency installation happen in the interpreter that actually compiles the app. Duplicating pip commands across scripts would drift; restructuring the entire build pipeline adds unrelated risk. This is an autonomous implementation choice under the issue-solver confidence rule.

The preflight imports Dropbox, Stone's Python runtime and the Google Drive client/auth modules. In check mode failures are actionable and nonzero. With `--install`, install only failed distributions with the current interpreter, then verify in a fresh process; failed installation or verification stops the build. Explicitly include Dropbox, Stone and Google client/auth packages in all four entry points, removing the conflicting Stone exclusion. Google discovery fallback belongs to #87.

Replace Dropbox's missing-package message with a localized instruction to update or reinstall ATBCmder. No new widgets are introduced; the message is translated at connection time and needs no widget retranslation hook. Add this message to every existing locale and the curated glossary without rewriting unrelated translations.

## Robustness and reference

Cover missing direct/transitive imports, pip failures, broken installations after pip succeeds, interpreter paths containing spaces, and no network/install activity when healthy. The original `.doublecmd/plugins/wfx/MacCloud/src/drivers/oauth2/dropbox/udropboxclient.pas` uses its own HTTP client and localized typed errors; it has no Python SDK packaging equivalent. Keep Python's existing VFS return/error contract and authorization flow.

## Verification

Tests must fail first for missing includes, preflight behavior and user-facing errors. Run targeted VFS/build/i18n tests, shell syntax checks, full pytest and a focused standalone Nuitka cloud import smoke build. A real Dropbox service connection and signed App Store installation require account/release validation and must not be claimed from mocks.

## Checklist

- [x] Add failing packaging/preflight/error regressions.
- [x] Implement build preflight and all four build integrations.
- [x] Localize Dropbox installation guidance across existing catalogs.
- [x] Verify tests, shell syntax and compiled cloud imports; audit limitations.
- [ ] Review, push, create PR, validate CI and merge to main.
