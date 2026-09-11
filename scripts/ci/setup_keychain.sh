#!/usr/bin/env bash
# scripts/ci/setup_keychain.sh: Create ephemeral keychain and import p12 certificates for CI
set -eo pipefail

ACTION="${1:-setup}"

if [ "$ACTION" = "--cleanup" ] || [ "$ACTION" = "cleanup" ]; then
    if [ -n "$KEYCHAIN_PATH" ] && [ -f "$KEYCHAIN_PATH" ]; then
        echo "🧹 Cleaning up ephemeral keychain at $KEYCHAIN_PATH..."
        security delete-keychain "$KEYCHAIN_PATH" 2>/dev/null || true
    fi
    exit 0
fi

if [ "$ACTION" = "--check" ]; then
    if [ -z "$MAC_CERTS_P12_BASE64" ]; then
        echo "❌ Error: MAC_CERTS_P12_BASE64 is not set" >&2
        exit 1
    fi
    if [ -z "$MAC_CERTS_PASSWORD" ]; then
        echo "❌ Error: MAC_CERTS_PASSWORD is not set" >&2
        exit 1
    fi
    exit 0
fi

if [ -z "$MAC_CERTS_P12_BASE64" ] || [ -z "$MAC_CERTS_PASSWORD" ]; then
    echo "❌ Error: MAC_CERTS_P12_BASE64 and MAC_CERTS_PASSWORD must be provided" >&2
    exit 1
fi

KEYCHAIN_PASSWORD=$(openssl rand -base64 24)
KEYCHAIN_NAME="build-$(date +%s)-$$.keychain-db"
KEYCHAIN_PATH="/tmp/${KEYCHAIN_NAME}"

echo "🔐 Creating ephemeral keychain: $KEYCHAIN_PATH"
security create-keychain -p "$KEYCHAIN_PASSWORD" "$KEYCHAIN_PATH"
security set-keychain-settings -lut 21600 "$KEYCHAIN_PATH"
security unlock-keychain -p "$KEYCHAIN_PASSWORD" "$KEYCHAIN_PATH"

P12_TMP=$(mktemp /tmp/cert_import.XXXXXX.p12)
trap 'rm -f "$P12_TMP"' EXIT

echo "$MAC_CERTS_P12_BASE64" | base64 --decode > "$P12_TMP"

echo "📥 Importing certificate bundle into keychain..."
security import "$P12_TMP" \
    -k "$KEYCHAIN_PATH" \
    -P "$MAC_CERTS_PASSWORD" \
    -T /usr/bin/codesign \
    -T /usr/bin/productbuild \
    -T /usr/bin/pkgbuild

echo "🔓 Setting key partition access list to suppress authorization dialogs..."
security set-key-partition-list -S apple-tool:,apple:,codesign: -s -k "$KEYCHAIN_PASSWORD" "$KEYCHAIN_PATH" >/dev/null 2>&1 || true

EXISTING_KEYCHAINS=$(security list-keychains -d user | tr -d '"' | tr '\n' ' ')
security list-keychains -d user -s "$KEYCHAIN_PATH" $EXISTING_KEYCHAINS

echo "📜 Verified identities in keychain:"
security find-identity -v -p codesigning "$KEYCHAIN_PATH"

if [ -n "$GITHUB_ENV" ]; then
    echo "KEYCHAIN_PATH=$KEYCHAIN_PATH" >> "$GITHUB_ENV"
    echo "KEYCHAIN_PASSWORD=$KEYCHAIN_PASSWORD" >> "$GITHUB_ENV"
fi

echo "✅ Ephemeral keychain setup complete."
