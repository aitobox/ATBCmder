# Configuration Versioning & Auto-Upgrade Design

## Purpose
Introduce a versioning mechanism to all ATBCmder XML configuration files. This allows the application to detect when a configuration file comes from an older version of the software, and automatically apply necessary migrations or notify the user of added fields, ensuring a seamless upgrade experience.

## Architecture

We will implement **Approach 1: XML Root Attribute + Migration Registry**.

1.  **Version Tagging**: The root element of all XML config files (e.g., `<CONFIG>`) will include an `app_version` attribute (e.g., `<CONFIG app_version="1.1.0">`).
2.  **Migration Pipeline**: A new module `src/atbcmder/core/config_migrations.py` will hold a registry of migration functions.
3.  **Automatic Addition**: The existing `_deep_merge` strategy with `_DEFAULTS` will remain the primary method for handling pure field additions (automatically injecting new default values for missing keys).

## Data Flow

1.  **Read**: `config.py` loads the XML file.
2.  **Extract Version**: The XML parser (`xml_to_dict`) is updated to extract the `app_version` attribute from the root node. If it doesn't exist, it defaults to `"0.0.0"`.
3.  **Migrate**: The loaded configuration dictionary is passed through the migration pipeline (`config_migrations.py`). The pipeline checks the current application version (from `version_manager.py`) against the loaded `app_version`.
    *   If `loaded_version < current_version`, any registered migration functions between those versions are executed sequentially.
4.  **Merge Defaults**: The migrated dictionary is then `_deep_merge`'d with `_DEFAULTS` to pick up any new fields added in the current version.
5.  **Save**: If the `loaded_version` was older than the `current_version`, the config is automatically saved to disk immediately after loading, stamping the root XML node with the new `app_version`.

## Components to Modify

1.  **`src/atbcmder/core/config.py`**:
    *   Update `xml_to_dict` to capture root node attributes (or handle it at the `ET.parse` level in `_load`).
    *   Update `dict_to_xml` to accept an optional `app_version` parameter and set it as an attribute on the root tag.
    *   Update `_load()` and `import_from()` to extract the version, call the migration runner, and then merge.
    *   Update `save()` and `export_to()` to fetch the current app version and pass it to `write_xml`.
2.  **`src/atbcmder/core/config_migrations.py` [NEW]**:
    *   A new file to house the migration registry and the migration runner logic.
    *   Provides a clean interface: `def run_migrations(config_data: dict, old_version: str, new_version: str) -> dict`.

## Open Questions / Clarifications
- Since `favtab.xml` and `hotlist.xml` are also XML configs but managed by `fav_tab_config.py` and `hotlist_config.py`, we should ensure `dict_to_xml` and `xml_to_dict` changes apply generically so all XML files get the `app_version` attribute.

## Testing & Verification
- Unit test to verify that `xml_to_dict` and `dict_to_xml` correctly preserve and write the `app_version` root attribute.
- Unit test in `config_migrations.py` to ensure mock migration functions are called in the correct order when the loaded version is older than the current version.
