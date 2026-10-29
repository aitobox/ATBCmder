# Issue #89: Clipboard copy collision naming

## Intent and decisions
Only local copies from cm_PasteFromClipboard gain a naming prompt. Cut/paste,
PasteAsMove, VFS transfers and F5 retain their existing dispatch. Resolve all
names before any IO, so rejecting any prompt cancels the entire copy batch.
Preserve symlinks and empty directories. Never overwrite a destination even
if it appears between naming and copying. Use the existing QThread progress,
pause, cancellation, free space and error reporting facilities.

## Approaches
Changing the global overwrite dialog would affect F5. Copying then renaming
would overwrite the source in a same-directory copy. Instead, a pure naming
planner returns explicit destinations to CopyMoveWorker; its optional mapping
enables exclusive creation. This is an autonomous implementation choice under
the user's request to run the entire pipeline.

## UX and validation
Show a suggested name (file (1).ext), select the stem, and show the batch
checkbox for multiple sources. Checking it ignores the entered name and
automatically names this and subsequent conflicts. Reject empty names, dot
segments, separators, NULs and existing/reserved names. Reserve unconflicted
source basenames too. Directories with dots keep their full name as stem.
All new control text uses tr/safe_tr and retranslate_ui; add all 31 locales.

## Reference
Pascal umaincommands.pas:4477-4564 sets AutoRenameItSelf for clipboard copies;
ufilesystemutil.pas:1185 uses GetNextCopyName for self-copy and checks cancellation.

## Checklist
- [x] Naming planner and rejection tests
- [x] Rename dialog and live translation tests
- [x] Safe worker destinations and clipboard integration tests
- [x] All-language catalogs, regression suite and audit
- [x] Reviewed PR pushed; CI-gated merge tracked in agent state

## Review audit and rulings
Independent reviewer found two P2 and two P3 defects. All four are fixed and
pinned by six regressions observed RED then GREEN: macOS case/Unicode naming,
late target success reporting (file and directory), UTF-16 stem selection, and
dialog disposal. No changes to source scanning, cancellation cleanup, process
selection, or existing F5/move/VFS implementations were needed.

macOS reservations conservatively treat canonical Unicode and case variants
as identical, including on case-sensitive volumes; this may suggest a numbered
copy unnecessarily on such volumes but preserves every selected item.

For catalogs, append only this feature's five messages. Validate against the
normal sync_locale pipeline in scratch catalogs; all 155 translations match.
This avoids rewriting the unrelated PO syntax issues tracked by #88.

Focused verification: 91 tests pass; all 31 catalogs compile; extraction emits
3393 strings with zero warnings; Chinese dialog visually inspected in Fusion.
