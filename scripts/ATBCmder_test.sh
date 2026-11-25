#!/usr/bin/env bash
set -e

# Change to project root
cd "$(dirname "$0")/.." || exit 1

# Create a throwaway config directory outside the repository
TEST_DIR="$(mktemp -d "${TMPDIR:-/tmp}/atbcmder-test-config.XXXXXX")"
trap 'rm -rf "$TEST_DIR"' EXIT

# Copy the test config to the temporary directory
cp src/atbcmder/resources/test_config.xml "$TEST_DIR/atbcmder.xml"

# Run the application with the test configuration path
export ATBCMDER_CONFIG_PATH="$TEST_DIR"
echo "Running ATBCmder in Test Mode with config from $ATBCMDER_CONFIG_PATH"
PYTHONPATH=src conda run -n ATBCmder python -m atbcmder.main "$@"
