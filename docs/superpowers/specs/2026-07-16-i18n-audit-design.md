# ATBCmder i18n Audit Design

## Goal

To comprehensively audit and complete i18n (internationalization) support across the ATBCmder project by finding and wrapping all hardcoded user-facing strings with the `tr()` function. 

## Context

ATBCmder is a PySide6 (Qt6) based desktop application. Currently, it uses a custom `tr()` function (wrapping Python's `gettext`) for translations. While many strings are translated, there is a need to systematically ensure 100% coverage for dialogs, status bars, menus, toolbars, and prompt messages.

## Architecture & Approach

Instead of relying solely on manual inspection or regex searches, which are prone to false positives/negatives, we will implement an Abstract Syntax Tree (AST) static analysis script.

### 1. Analysis Script (`scripts/audit_i18n.py`)

A standalone Python script will be created to parse the AST of the codebase.

**Target Directories:**
- `src/atbcmder/ui/`
- `src/atbcmder/core/`

**Target Methods / Classes:**
The script will specifically look for the following AST Call nodes:
- `setText`
- `setWindowTitle`
- `setToolTip`
- `setStatusTip`
- `setPlaceholderText`
- `setHeaderLabel`
- `showMessage`
- `QAction`
- `QMenu`, `addMenu`, `addAction`
- `QMessageBox.information`, `QMessageBox.warning`, `QMessageBox.critical`, `QMessageBox.question`, `QMessageBox.about`
- `QInputDialog.getText`, `QInputDialog.getItem`

### 2. Detection Logic

For each identified method/class call:
1.  **Extract Arguments:** Isolate the arguments that typically contain user-facing text (usually the first argument, but for `QMessageBox` and `QInputDialog` static methods, it includes titles and messages which are often the second and third arguments).
2.  **Filter `tr()`:** Check if the argument is an `ast.Call` to the `tr` function. If it is, the string is safely translated.
3.  **Identify Unwrapped Literals:** If the argument is an `ast.Constant` representing a string, it is potentially an unwrapped, hardcoded string.
4.  **Ignore Heuristics:** Filter out pure symbols or empty strings (e.g., `""`, `"-"`, `"%s"`, `"*.*"`). Only strings containing at least one alphabetical character will be flagged.

### 3. Output & Execution

The script will output a report to the console detailing every suspect string:
`[File Path]:[Line Number] - [Method Name] - "[String Content]"`

### 4. Remediation

Using the generated report, we will manually review and modify the codebase to wrap the missing strings with `tr()`. After remediation, the existing `extract_strings.py` and `build_translations.py` scripts can be run to update the `.pot` and `.mo` files.

## Testing & Verification

1. Run `audit_i18n.py` to generate the initial report.
2. Apply `tr()` to the reported strings.
3. Re-run `audit_i18n.py` to verify the report is clean (or only contains intentional non-translated strings).
4. Run the project's test suite to ensure no syntax errors were introduced during the wrapping process.
