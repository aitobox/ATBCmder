#!/bin/bash
# Build GPG-signed APT (flat, for GitHub Releases) and RPM (for GitHub Pages) repositories.
#
# Usage: scripts/linux/build_linux_repos.sh <assets_dir> <pages_dir>
#
# Environment:
#   LINUX_REPO_GPG_PRIVATE_KEY   Required ASCII-armored GPG private key.
#   LINUX_REPO_GPG_PASSPHRASE    Optional passphrase for the GPG private key.
#   GITHUB_REPOSITORY            GitHub owner/repo (default: aitobox/ATBCmder).
#   PAGES_BASE_URL               Public URL of GitHub Pages repo root
#                                (default: https://aitobox.github.io/ATBCmder).
#   APP_VERSION                  Optional version label for index.html (falls back to pyproject.toml).

set -euo pipefail

ASSETS_DIR_ARG="${1:-}"
PAGES_DIR_ARG="${2:-}"

if [ -z "$ASSETS_DIR_ARG" ] || [ -z "$PAGES_DIR_ARG" ]; then
    echo "Usage: $0 <assets_dir> <pages_dir>" >&2
    exit 1
fi

if [ ! -d "$ASSETS_DIR_ARG" ]; then
    echo "❌ Error: assets directory '$ASSETS_DIR_ARG' does not exist." >&2
    exit 1
fi

if [ -z "${LINUX_REPO_GPG_PRIVATE_KEY:-}" ]; then
    echo "❌ Error: LINUX_REPO_GPG_PRIVATE_KEY is not set." >&2
    exit 1
fi

for tool in gpg dpkg-scanpackages apt-ftparchive gzip rpm rpmsign createrepo_c; do
    if ! command -v "$tool" >/dev/null 2>&1; then
        echo "❌ Error: required tool '$tool' is not installed on PATH." >&2
        exit 1
    fi
done

PROJECT_ROOT=$(cd "$(dirname "$0")/../.." && pwd)
ASSETS_DIR=$(cd "$ASSETS_DIR_ARG" && pwd)
mkdir -p "$PAGES_DIR_ARG"
PAGES_DIR=$(cd "$PAGES_DIR_ARG" && pwd)

GITHUB_REPOSITORY="${GITHUB_REPOSITORY:-aitobox/ATBCmder}"
PAGES_BASE_URL="${PAGES_BASE_URL:-https://aitobox.github.io/ATBCmder}"
PAGES_BASE_URL="${PAGES_BASE_URL%/}"

if [ -z "${APP_VERSION:-}" ] && [ -f "$PROJECT_ROOT/pyproject.toml" ]; then
    APP_VERSION=$(python3 -c 'import tomllib, sys; print(tomllib.load(open(sys.argv[1], "rb"))["project"]["version"])' "$PROJECT_ROOT/pyproject.toml" 2>/dev/null || echo "")
fi
APP_VERSION="${APP_VERSION:-latest}"

shopt -s nullglob
DEB_FILES=("$ASSETS_DIR"/*.deb)
RPM_FILES=("$ASSETS_DIR"/*.rpm)
shopt -u nullglob

if [ "${#DEB_FILES[@]}" -eq 0 ] && [ "${#RPM_FILES[@]}" -eq 0 ]; then
    echo "❌ Error: no .deb or .rpm packages found in $ASSETS_DIR." >&2
    exit 1
fi

WORK_DIR=$(mktemp -d)
cleanup() {
    rm -rf "$WORK_DIR"
}
trap cleanup EXIT INT TERM

export GNUPGHOME="$WORK_DIR/gnupg"
mkdir -p "$GNUPGHOME"
chmod 700 "$GNUPGHOME"

PASSPHRASE_FILE="$WORK_DIR/passphrase"
printf '%s' "${LINUX_REPO_GPG_PASSPHRASE:-}" > "$PASSPHRASE_FILE"
chmod 600 "$PASSPHRASE_FILE"

KEY_FILE="$WORK_DIR/private.asc"
printf '%s\n' "$LINUX_REPO_GPG_PRIVATE_KEY" > "$KEY_FILE"
chmod 600 "$KEY_FILE"

gpg --batch --pinentry-mode loopback --passphrase-file "$PASSPHRASE_FILE" --import "$KEY_FILE"

KEY_FPR=$(gpg --list-secret-keys --with-colons | awk -F: '/^fpr:/ {print $10; exit}')
if [ -z "$KEY_FPR" ]; then
    echo "❌ Error: failed to import a GPG secret key from LINUX_REPO_GPG_PRIVATE_KEY." >&2
    exit 1
fi
echo "🔑 Using GPG signing key: $KEY_FPR"

gpg_sign_args=(
    --batch
    --yes
    --pinentry-mode loopback
    --passphrase-file "$PASSPHRASE_FILE"
    --digest-algo SHA256
    -u "$KEY_FPR"
)

# Export public keys for both GitHub Releases (APT) and GitHub Pages (APT/RPM).
gpg --batch --yes --export "$KEY_FPR" > "$PAGES_DIR/atbcmder.gpg"
gpg --batch --yes --armor --export "$KEY_FPR" > "$PAGES_DIR/atbcmder.asc"
cp -f "$PAGES_DIR/atbcmder.gpg" "$ASSETS_DIR/atbcmder.gpg"
cp -f "$PAGES_DIR/atbcmder.asc" "$ASSETS_DIR/atbcmder.asc"

# 1. Sign RPM packages and build the RPM repository in PAGES_DIR/rpm.
if [ "${#RPM_FILES[@]}" -gt 0 ]; then
    RPM_HOME="$WORK_DIR/rpm-home"
    TMP_RPMDB="$WORK_DIR/rpmdb"
    mkdir -p "$RPM_HOME" "$TMP_RPMDB" "$PAGES_DIR/rpm"

    cat > "$RPM_HOME/.rpmmacros" <<EOF
%_signature gpg
%_gpg_name $KEY_FPR
%_gpg_path $GNUPGHOME
%__gpg_sign_cmd %{__gpg} gpg --batch --no-armor --no-secmem-warning --pinentry-mode loopback --passphrase-file $PASSPHRASE_FILE -u "%{_gpg_name}" -sbo %{__signature_filename} --digest-algo sha256 %{__plaintext_filename}
EOF

    rpm --dbpath "$TMP_RPMDB" --import "$PAGES_DIR/atbcmder.asc"
    for rpm_file in "${RPM_FILES[@]}"; do
        echo "🔏 Signing RPM: $(basename "$rpm_file")"
        HOME="$RPM_HOME" rpmsign --addsign "$rpm_file"
        rpm --dbpath "$TMP_RPMDB" --checksig "$rpm_file"
        cp -f "$rpm_file" "$PAGES_DIR/rpm/"
    done

    echo "📦 Generating RPM repository metadata in $PAGES_DIR/rpm..."
    createrepo_c "$PAGES_DIR/rpm"
    gpg "${gpg_sign_args[@]}" --detach-sign --armor \
        -o "$PAGES_DIR/rpm/repodata/repomd.xml.asc" \
        "$PAGES_DIR/rpm/repodata/repomd.xml"
    gpg --verify "$PAGES_DIR/rpm/repodata/repomd.xml.asc" "$PAGES_DIR/rpm/repodata/repomd.xml"
fi

# 2. Build the flat APT repository metadata from staged .deb packages only.
if [ "${#DEB_FILES[@]}" -gt 0 ]; then
    APT_STAGE="$WORK_DIR/apt-stage"
    mkdir -p "$APT_STAGE"
    cp -f "${DEB_FILES[@]}" "$APT_STAGE/"

    ARCH_LIST=()
    shopt -s nullglob
    amd64_debs=("$APT_STAGE"/*-linux-x86_64.deb "$APT_STAGE"/*-linux-amd64.deb "$APT_STAGE"/*_amd64.deb)
    arm64_debs=("$APT_STAGE"/*-linux-arm64.deb "$APT_STAGE"/*_arm64.deb)
    shopt -u nullglob
    if [ "${#amd64_debs[@]}" -gt 0 ]; then
        ARCH_LIST+=("amd64")
    fi
    if [ "${#arm64_debs[@]}" -gt 0 ]; then
        ARCH_LIST+=("arm64")
    fi
    if [ "${#ARCH_LIST[@]}" -eq 0 ]; then
        ARCH_LIST=("amd64" "arm64")
    fi
    APT_ARCHES="${ARCH_LIST[*]}"

    echo "📦 Generating flat APT repository metadata (arches: $APT_ARCHES)..."
    (
        cd "$APT_STAGE"
        dpkg-scanpackages --multiversion . | sed 's|^Filename: \./|Filename: |' > Packages
        gzip -9nc Packages > Packages.gz
        apt-ftparchive \
            -o "APT::FTPArchive::Release::Origin=ATBCmder" \
            -o "APT::FTPArchive::Release::Label=ATBCmder" \
            -o "APT::FTPArchive::Release::Suite=stable" \
            -o "APT::FTPArchive::Release::Codename=stable" \
            -o "APT::FTPArchive::Release::Architectures=$APT_ARCHES" \
            -o "APT::FTPArchive::Release::Description=ATBCmder Official APT Repository" \
            release . > Release

        gpg "${gpg_sign_args[@]}" --detach-sign --armor -o Release.gpg Release
        gpg "${gpg_sign_args[@]}" --clearsign -o InRelease Release
        gpg --verify Release.gpg Release
        gpg --verify InRelease
    )

    for meta in Packages Packages.gz Release Release.gpg InRelease; do
        cp -f "$APT_STAGE/$meta" "$ASSETS_DIR/$meta"
    done
fi

# 3. Generate GitHub Pages client configs and landing page.
touch "$PAGES_DIR/.nojekyll"

APT_RELEASE_URI="https://github.com/${GITHUB_REPOSITORY}/releases/latest/download/"

cat > "$PAGES_DIR/atbcmder.sources" <<EOF
Types: deb
URIs: ${APT_RELEASE_URI}
Suites: ./
Signed-By: /usr/share/keyrings/atbcmder.gpg
EOF

cat > "$PAGES_DIR/atbcmder.repo" <<EOF
[atbcmder]
name=ATBCmder
baseurl=${PAGES_BASE_URL}/rpm
enabled=1
gpgcheck=1
repo_gpgcheck=1
gpgkey=${PAGES_BASE_URL}/atbcmder.asc
EOF

cat > "$PAGES_DIR/index.html" <<EOF
<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>ATBCmder Linux Package Repositories</title>
  <style>
    :root { color-scheme: light dark; }
    body { font-family: system-ui, -apple-system, sans-serif; max-width: 820px; margin: 2.5rem auto; padding: 0 1.25rem; line-height: 1.6; }
    pre { background: rgba(127, 127, 127, 0.12); padding: 0.9rem 1rem; border-radius: 8px; overflow-x: auto; }
    code { font-family: ui-monospace, SFMono-Regular, Menlo, monospace; font-size: 0.92em; }
    h1, h2 { line-height: 1.25; }
    ul { padding-left: 1.3rem; }
  </style>
</head>
<body>
  <h1>ATBCmder Linux Package Repositories</h1>
  <p>Official GPG-signed Linux package repositories for <strong>ATBCmder</strong> (latest release: <code>${APP_VERSION}</code>, architectures: <code>x86_64</code> / <code>amd64</code> and <code>arm64</code> / <code>aarch64</code>).</p>

  <h2>Debian / Ubuntu (APT)</h2>
  <pre><code>curl -fsSL ${PAGES_BASE_URL}/atbcmder.gpg | sudo tee /usr/share/keyrings/atbcmder.gpg &gt;/dev/null
curl -fsSL ${PAGES_BASE_URL}/atbcmder.sources | sudo tee /etc/apt/sources.list.d/atbcmder.sources &gt;/dev/null
sudo apt update
sudo apt install atbcmder</code></pre>

  <h2>Fedora / RHEL / Rocky / AlmaLinux (DNF)</h2>
  <pre><code>sudo curl -fsSL ${PAGES_BASE_URL}/atbcmder.repo -o /etc/yum.repos.d/atbcmder.repo
sudo dnf install atbcmder</code></pre>

  <h2>openSUSE (Zypper)</h2>
  <pre><code>sudo rpm --import ${PAGES_BASE_URL}/atbcmder.asc
sudo zypper addrepo -f ${PAGES_BASE_URL}/atbcmder.repo
sudo zypper refresh
sudo zypper install atbcmder</code></pre>

  <h2>Arch Linux (AUR)</h2>
  <pre><code>yay -S atbcmder-bin</code></pre>

  <h2>Repository Files</h2>
  <ul>
    <li><a href="atbcmder.gpg">atbcmder.gpg</a> (binary GPG public key)</li>
    <li><a href="atbcmder.asc">atbcmder.asc</a> (ASCII-armored GPG public key)</li>
    <li><a href="atbcmder.sources">atbcmder.sources</a> (DEB822 APT source config)</li>
    <li><a href="atbcmder.repo">atbcmder.repo</a> (DNF / Zypper repository config)</li>
  </ul>
</body>
</html>
EOF

echo "✅ Linux repositories built successfully."
echo "   APT metadata & keys in: $ASSETS_DIR"
echo "   RPM repo & Pages files in: $PAGES_DIR"
