# System Keychain Security and Credential Architecture Design

This document details ATBCmder's security credential architecture on the macOS system Keychain, prompt consolidation strategies, seamless backward compatibility for existing users, and the disaster recovery backup subsystem.

---

## 1. Background and Core Challenges

In desktop operating systems—specifically macOS—storing user credentials, third-party cloud application secrets (Google Client Secret, Dropbox App Secret), and commercial software licenses in plaintext XML/JSON configuration files poses significant security vulnerabilities. Furthermore, improper Keychain usage can lead to degraded user experiences and the risk of irreversible credential loss:

1. **Keychain Access Prompt Avalanche**:
   macOS Keychain Access Control Lists (ACLs) grant "Always Allow" permissions keyed by the `(kSecAttrService, kSecAttrAccount)` tuple. When an application scatters data across multiple independent accounts (e.g., separate keys for `licensed`, `install_date`, and individual cloud accounts like `gdrive:user:refresh_token`), macOS presents a separate authorization dialog for every unrecognized item during startup, severely degrading the initial user experience.
2. **Eager Loading on Cold Launch**:
   When the connection manager or main window preloads all connection credentials during startup (such as when populating bookmark menus), it forces Keychain authorization dialogs to appear even before the main UI renders.
3. **Accidental License Erasure while Offline**:
   When a user is offline, experiencing network instability, or when the system StoreKit daemon has not completed synchronization, StoreKit 2's `Transaction.currentEntitlements` returns an empty sequence. If an application interprets an empty entitlement query as "unlicensed", it will overwrite the user's active Keychain license with `0`, causing legitimate paid users to lose their license simply by launching the app offline.
4. **Legacy Signature Format Disconnect**:
   Early versions of ATBCmder recorded purchase state as a literal `"1"`, whereas later versions introduced an HMAC-SHA256 signature tied to the machine's hardware UUID. Upgrades that fail to recognize legacy signatures risk falsely invalidating existing licenses.

---

## 2. Keychain Storage Architecture and Item Consolidation

To eliminate prompt clutter and isolate sensitive credentials, ATBCmder consolidates all Keychain storage into **three primary aggregated records**, supported by read-only legacy disaster recovery backups:

| Service (`kSecAttrService`) | Account (`kSecAttrAccount`) | Format | Purpose |
| :--- | :--- | :--- | :--- |
| `com.aitobox.atbcmder.license` | `com.aitobox.atbcmder.license_data` | JSON String | Aggregates the software install calendar baseline date (`install_date`) and the hardware-bound HMAC-SHA256 license signature (`license_signature`). |
| `ATBCmder_VFS` | `VFS_Passwords_JSON` | JSON String | Aggregates all FTP/SFTP/SMB/WebDAV connection passwords, as well as Google Drive and Dropbox Client IDs and Secrets. |
| `ATBCmder_VFS` | `VFS_Cloud_Tokens_JSON` | JSON String | Aggregates OAuth 2.0 refresh tokens for all cloud storage providers and accounts (`provider:account -> refresh_token`). |

---

## 3. Detailed Design and Implementation

### 3.1 License Consolidation and Disaster Recovery (`ATBLicenseKit`)

In [`KeychainStore.swift`](file:///Users/brainzhang/work/aitobox/ATBCmder/swift/ATBLicenseKit/Sources/ATBLicenseKit/KeychainStore.swift), license checking is structured as a multi-tier defense:

```mermaid
graph TD
    A["App Launch / License Verification"] --> B{"Read In-Memory Cache (cachedRecord)"}
    B -- "Hit" --> Z["Return Cached State"]
    B -- "Miss" --> C["Read unifiedLicenseKey (license_data)"]
    C -- "Found with Valid Signature" --> D["Cache In-Memory and Return LICENSED"]
    C -- "Missing or Invalid Signature" --> E["Tier 2: Probe Legacy Key (com.aitobox.atbcmder.licensed)"]
    E -- "Legacy Signature or '1' Found" --> F["Silent Upgrade: Merge into license_data & Upgrade to HMAC"]
    E -- "No Record Found" --> G["Evaluate as TRIAL Status"]
    F --> H["Retain Legacy Keys Intact as Read-Only Backup"]
    H --> D
```

#### Key Resilience Strategies:
1. **Dual-Tier Backup Retention (No Destructive Deletion)**:
   When legacy records (`com.aitobox.atbcmder.licensed` and `com.aitobox.atbcmder.install_date`) are migrated into `com.aitobox.atbcmder.license_data`, **the legacy keys are never deleted**. They remain in the Keychain as permanent, read-only disaster recovery fallbacks. If the unified record is ever damaged or deleted by external tools, the system automatically recovers from the legacy keys on the next read.
2. **Silent Upgrade for Legacy `"1"` Signatures**:
   `readLicensed()` recognizes both current hardware HMAC signatures and early `"1"` markers. When `"1"` is detected, the store automatically generates a hardware-bound HMAC-SHA256 signature, writes it to the unified record, and updates the cache without prompting the user or requiring an App Store "Restore Purchases" action.
3. **Dual-Write Synchronization**:
   When a user completes a new purchase or restores purchases, the system writes to `license_data` and mirrors the signature back to `licensedKey`, ensuring synchronized state across both current and legacy fallback layers.

### 3.2 StoreKit 2 Offline Refresh Safety (`LicenseChecker`)

In [`LicenseChecker.swift`](file:///Users/brainzhang/work/aitobox/ATBCmder/swift/ATBLicenseKit/Sources/ATBLicenseKit/LicenseChecker.swift), `refresh()` and `updateListenerTask` guard against false revocations:

```swift
var hasActiveEntitlement = false
var hasRevokedEntitlement = false

for await result in Transaction.currentEntitlements {
    if case .verified(let transaction) = result {
        if transaction.productID == productID {
            if transaction.revocationDate != nil {
                hasRevokedEntitlement = true
            } else {
                hasActiveEntitlement = true
            }
        }
    }
}

let alreadyLicensed = keychain.readLicensed()
if hasActiveEntitlement {
    if !alreadyLicensed {
        _ = keychain.writeLicensed(true)
    }
} else if hasRevokedEntitlement {
    // Only revoke the license when Apple explicitly provides a verified revocation date
    if alreadyLicensed {
        _ = keychain.writeLicensed(false)
    }
}
// Critical Guard: If StoreKit returns no transactions (offline / network error / storekitd sync lag),
// the existing active license in the Keychain is strictly preserved!
```

### 3.3 VFS Network Connections & Cloud Credentials Lazy Loading (`ConnectionManager`)

In [`connection_manager.py`](file:///Users/brainzhang/work/aitobox/ATBCmder/src/atbcmder/vfs/connection_manager.py):

1. **Strict Lazy Loading**:
   `ConnectionManager.load()` parses local XML without touching the Keychain during cold launch. Unless legacy plaintext credentials require migration, the application performs **zero Keychain I/O on launch**.
2. **Cloud Client ID and Secret Sanitization**:
   - `custom_client_id` and `custom_client_secret` are never persisted to `atbvfs.xml`.
   - `save()` explicitly clears credential fields before writing to disk.
   - When legacy XML configurations with plaintext credentials are encountered, `load()` migrates them into `VFS_Passwords_JSON` and immediately overwrites `atbvfs.xml` with sanitized copies.
3. **Dual-Mode Dictionary Compatibility**:
   `VFS_Passwords_JSON` seamlessly supports both legacy flat password mappings:
   ```json
   { "MyFTP": "plain_password" }
   ```
   and composite credential objects:
   ```json
   {
     "MyGDrive": {
       "password": "",
       "client_id": "custom_id_123",
       "client_secret": "custom_sec_456"
     }
   }
   ```
4. **Thread Safety and Negative Caching**:
   - Uses `_keyring_lock = threading.RLock()` to prevent re-entrant deadlocks across UI and background worker threads during `SecItemCopyMatching`.
   - Missing connection labels are cached as empty strings in memory (`_passwords_cache[label] = ""`), preventing background file panel polling from triggering repeated Keychain lookups.

### 3.4 Cloud OAuth Token Consolidation (`CloudAuthManager`)

In [`cloud_auth.py`](file:///Users/brainzhang/work/aitobox/ATBCmder/src/atbcmder/vfs/cloud_auth.py):

1. Cloud refresh tokens previously scattered across individual items (`provider:account:refresh_token`) are bundled into a single `VFS_Cloud_Tokens_JSON` item.
2. `load_tokens()` incorporates backward compatibility: if a token is not yet in the unified JSON, it checks the legacy individual key, migrates the token to the JSON record upon discovery, and deletes the legacy individual item.
3. In-memory caching (`_cloud_tokens_cache`) and negative state recording ensure multiple cloud drives share a single Keychain authorization grant across the application lifecycle.

### 3.5 Secure Credential Export & Import Subsystem (`credential_backup.py`)

In [`credential_backup.py`](file:///Users/brainzhang/work/aitobox/ATBCmder/src/atbcmder/core/credential_backup.py), [`export_config_dialog.py`](file:///Users/brainzhang/work/aitobox/ATBCmder/src/atbcmder/ui/export_config_dialog.py), and [`config.py`](file:///Users/brainzhang/work/aitobox/ATBCmder/src/atbcmder/core/config.py):

1. **Portable Bundle Schema (`credentials.json`)**:
   - **Plain JSON Mode**:
     ```json
     {
       "version": 1,
       "encrypted": false,
       "passwords": { ... },
       "cloud_tokens": { ... }
     }
     ```
   - **AES-GCM-256 Encrypted Mode**:
     When the user specifies an encryption password, the JSON payload is encrypted using AES-GCM with a 32-byte key derived via PBKDF2-HMAC-SHA256 (100,000 iterations):
     ```json
     {
       "version": 1,
       "encrypted": true,
       "kdf": "PBKDF2HMAC-SHA256",
       "salt": "<hex>",
       "iterations": 100000,
       "nonce": "<hex>",
       "ciphertext": "<hex>"
     }
     ```
2. **Interactive Export Flow (`ExportConfigDialog`)**:
   - Allows users to choose whether to include Keychain credentials in the backup ZIP.
   - If included, users can enter an optional encryption passphrase (min 6 chars) or export unencrypted after accepting a security warning.
3. **Incremental Merge on Import (`import_all_from_zip`)**:
   - Inspects the ZIP archive via `inspect_zip_archive()` without extracting files.
   - Prompts for the decryption password if encrypted (allowing the user to skip credentials and restore only XML settings if desired).
   - Merges imported passwords and cloud tokens incrementally (`existing.update(imported)`) into the target system's Keychain, avoiding destructive overwrites of pre-existing unique local connections.

---

## 4. Migration & Backward Compatibility Specification Matrix

| Scenario | Legacy Behavior | Modern Migration Strategy | Risk of Data Loss |
| :--- | :--- | :--- | :--- |
| **Existing Paid License Holders** | Keychain contains `com.aitobox.atbcmder.licensed` (HMAC or `"1"`) | First launch detects legacy key, upgrades `"1"` to HMAC, writes `license_data`, **retains legacy keys intact as backup** | **Zero Loss** |
| **Offline App Launch with Paid License** | StoreKit query returns empty, older implementations wiped license | Only `revocationDate != nil` triggers revocation; offline launches trust existing Keychain state | **Zero Loss** |
| **Legacy Network Connection Passwords** | Individual Keychain items or flat string JSON | Load/save methods transparently unpack both flat string and dict formats, auto-upgrading on save | **Zero Loss** |
| **Legacy Plaintext Cloud App Keys** | Hardcoded in `atbvfs.xml` | Extracted and moved to `VFS_Passwords_JSON` on launch; XML sanitized | **Zero Loss; Security Enhanced** |
| **Fragmented Cloud OAuth Tokens** | Separate Keychain items per provider and user | Automatically merged into `VFS_Cloud_Tokens_JSON` | **Zero Loss** |
| **Cross-Machine Credential Migration** | XML export dropped all passwords and cloud tokens | Optional encrypted `credentials.json` export/import merges passwords and tokens seamlessly | **Zero Loss** |

---

## 5. Verification and Test Suite

All Keychain and licensing workflows are verified by automated test suites:

1. **Native Swift Test Suite** ([`KeychainStoreTests.swift`](file:///Users/brainzhang/work/aitobox/ATBCmder/swift/ATBLicenseKit/Tests/ATBLicenseKitTests/KeychainStoreTests.swift)):
   - `testLegacyMigrationRetainsDualBackup`: Confirms legacy keys migrate seamlessly and retain read-only backups.
   - `testLegacyOneSignatureAutoUpgradesToHMAC`: Validates automatic upgrade of legacy `"1"` signatures.
   - `testUnifiedRecordMissingLicenseRecoversFromLegacyKey`: Verifies fallback recovery when unified records lack signatures.
   - `testInstallDateIsWriteOnce`: Validates write-once protection for trial start dates.
2. **Python Test Suite**:
   - [`test_license_service.py`](file:///Users/brainzhang/work/aitobox/ATBCmder/tests/test_license_service.py): Covers ctypes CDLL bindings, purchase/restore state machines, and callback safety.
   - [`test_connection_manager.py`](file:///Users/brainzhang/work/aitobox/ATBCmder/tests/test_connection_manager.py): Validates zero-Keychain cold launches, XML credential sanitization, and backward-compatible password loading.
   - [`test_cloud_auth.py`](file:///Users/brainzhang/work/aitobox/ATBCmder/tests/test_cloud_auth.py): Verifies cloud token bundling, legacy token migration, and thread-safe memory caching.
   - [`test_config_zip.py`](file:///Users/brainzhang/work/aitobox/ATBCmder/tests/test_config_zip.py): Covers credential export, ZIP inspection, AES-GCM encryption/decryption, password validation, and incremental merge.
   - [`test_export_config_dialog.py`](file:///Users/brainzhang/work/aitobox/ATBCmder/tests/test_export_config_dialog.py): Tests export dialog state management, credential toggle, password validation, and security warnings.
   - [`test_main_window_config_export_import.py`](file:///Users/brainzhang/work/aitobox/ATBCmder/tests/test_main_window_config_export_import.py): Tests end-to-end user commands `cmd_ExportConfiguration` and `cmd_ImportConfiguration`.
