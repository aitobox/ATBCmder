#!/usr/bin/env bash
set -e

# Change to project root
cd "$(dirname "$0")/.." || exit 1

# Create temporary config directory
TEST_DIR="tests/.test_config"
mkdir -p "$TEST_DIR"

# Copy the test config to the temporary directory
cp src/atbcmder/resources/test_config.xml "$TEST_DIR/atbcmder.xml"

# Run the application with the test configuration path
export ATBCMDER_CONFIG_PATH="$(pwd)/$TEST_DIR"
echo "Running ATBCmder in Test Mode with config from $ATBCMDER_CONFIG_PATH"
PYTHONPATH=src conda run -n ATBCmder python -m atbcmder.main "$@"
