# Task 2 Report: Implement Config Migration & Initialization in `src/atbcmder/main.py`

## Overview
Implemented `_initialize_llm_config()` in `src/atbcmder/main.py` and called it in `main()` to handle standalone `atbllm.xml` initialization and legacy migration from `atbcmder.xml`. Added migration unit tests in `tests/test_llm_config.py`.

## Work Completed

1. **TDD Unit Test Creation**:
   - Added `test_initialize_llm_config_migration` in `tests/test_llm_config.py`.
   - Verified initial TDD failure (ImportError on `_initialize_llm_config`).

2. **Initialization & Migration Logic**:
   - Added `_initialize_llm_config()` in `src/atbcmder/main.py`:
     - Checks if `config_directory() / "atbllm.xml"` exists.
     - If `atbllm.xml` does NOT exist, checks if legacy `semantic_filter` section in `atbcmder.xml` has LLM configuration keys.
     - If legacy keys exist: instantiates `LlmConfig`, transfers all matching LLM keys from `Config`, deletes migrated keys from `semantic_filter` in `Config`, and saves both `atbllm.xml` and `atbcmder.xml`.
     - If no legacy keys exist: copies package resource `default_llm.xml` to `atbllm.xml` and initializes `LlmConfig`.
   - Called `_initialize_llm_config()` inside `main()` after `_initialize_hotlist_config()`.

3. **Testing & Verification**:
   - Executed `PYTHONPATH=src conda run -n ATBCmder python -m pytest tests/test_llm_config.py -v`.
   - All 6 tests passed (100%).

4. **Version Control**:
   - Committed changes in git commit `6332a24` (`fix(test): use Config._instance = None to reset Config singleton in migration test`).

## Verification Results
```
tests/test_llm_config.py::test_llm_config_defaults PASSED               [ 16%]
tests/test_llm_config.py::test_llm_config_singleton PASSED              [ 33%]
tests/test_llm_config.py::test_llm_config_get_set PASSED                 [ 50%]
tests/test_llm_config.py::test_llm_config_save_load PASSED                [ 66%]
tests/test_llm_config.py::test_llm_config_update PASSED                   [ 83%]
tests/test_initialize_llm_config_migration PASSED    [100%]
```

## Files Changed
- `src/atbcmder/main.py`
- `tests/test_llm_config.py`
