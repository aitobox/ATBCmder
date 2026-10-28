# Issue 87: Google Drive discovery recovery

The installed app must construct Drive v3 from bundled discovery data and recover when that document is absent. The four Nuitka entrypoints already include googleapiclient package data and all Google auth modules following PR #90; preserve those settings and their regressions.

## Approach
Keep static discovery first (fast and works without discovery network access). Catch only googleapiclient.errors.UnknownApiNameOrVersion around service construction and retry once with static_discovery=False, cache_discovery=False. Always-online discovery adds an avoidable network requirement; a broad exception fallback would mask credential/configuration errors. Confidence > 90%; autonomous execution was requested.

If online discovery fails, return False with localized guidance to check the connection or update/reinstall. Avoid raw exception text or tokens in UI/logs. Ordinary authorization failures still propagate VFSAuthExpiredError for the existing reauthorization UI. Failed attempts must leave no connected service or stale quota/path state; a later successful attempt clears last_error. Close an old service when reconnecting.

No new UI widget is needed; messages are translated on connect, respecting the current language. Use tr/safe_tr literals and curate all 31 catalogs. No transfer/collision behavior changes. Existing connection workers keep I/O off the UI thread; SDK retry policy bounds discovery retries.

## Original reference
.doublecmd/plugins/wfx/MacCloud/src/wfx/ui/uwfxoptionsoauth2.pas: connectOrDisconnect catches failures then updates authorization status separately. The original cloud drivers in this checkout do not provide Google Drive discovery; Google SDK source is authoritative for this Python-specific behavior.

## Checklist
- [x] Reproduce missing-static-document failure using the real Google SDK and controlled HTTP.
- [x] Implement narrowly scoped fallback, localized failure handling and connection cleanup.
- [x] Curate/extract/compile all 31 locale catalogs and verify i18n regressions.
- [x] Verify packaging flags and a standalone app with bundled data and missing-data fallback; document live-account limitations.
- [x] Run the full suite, review the branch and prepare PR delivery. Push/CI/merge are tracked separately in GitHub and automation state.
