#!/bin/bash
# Build ATBCmder for Linux as a Nuitka standalone bundle at build/linux/atbcmder.dist.
#
# Run inside quay.io/pypa/manylinux_2_28_x86_64 (glibc 2.28) for release builds, after
# scripts/linux/build_atbsys_linux.sh. The bundle's executable is named "ATBCmder", because
# the "atbcmder" directory beside it holds the package's data files.
#
# The arm64 portable tarball builds the same way inside python:3.12-bullseye (glibc 2.31).
#
# Env: PYTHON_BIN (default python3), LINUX_BUILD_DIR (default build/linux),
#      BUILD_WEBENGINE=1 to keep QtWebEngine, NUITKA_JOBS for parallel compiler jobs,
#      NUITKA_LOW_MEMORY=1 to reduce C compiler memory usage,
#      SKIP_BUNDLE_PORTABLE_LIBS=1 to skip copying the XCB glue libraries into the bundle.

set -euo pipefail

PROJECT_ROOT=$(cd "$(dirname "$0")/../.." && pwd)
cd "$PROJECT_ROOT"

PY="${PYTHON_BIN:-python3}"
BUILD_DIR="${LINUX_BUILD_DIR:-$PROJECT_ROOT/build/linux}"
NUITKA_VERSION="4.2.2"
ENTRY_POINT="run_atbcmder.py"
DIST_DIR="$BUILD_DIR/atbcmder.dist"
ATBSYS_BIN="$BUILD_DIR/atbsys"
ICON_PATH="resource/images/IconComposer-iOS-Default-256.png"

if [ ! -x "$ATBSYS_BIN" ]; then
    echo "❌ Error: $ATBSYS_BIN not found. Run scripts/linux/build_atbsys_linux.sh first." >&2
    exit 1
fi

INSTALLED_NUITKA=$("$PY" -c "import importlib.metadata as m; print(m.version('nuitka'))" 2>/dev/null || true)
if [ "$INSTALLED_NUITKA" != "$NUITKA_VERSION" ]; then
    echo "❌ Error: nuitka==$NUITKA_VERSION is required (found: ${INSTALLED_NUITKA:-none})." >&2
    exit 1
fi

"$PY" scripts/check_cloud_dependencies.py
"$PY" -m scripts.compile_mo

EXTRA_ARGS=()
if [ "${BUILD_WEBENGINE:-0}" = "0" ]; then
    EXTRA_ARGS+=( "--nofollow-import-to=PySide6.QtWebEngineWidgets" )
    EXTRA_ARGS+=( "--nofollow-import-to=PySide6.QtWebEngineCore" )
    EXTRA_ARGS+=( "--nofollow-import-to=PySide6.QtQml" )
    EXTRA_ARGS+=( "--nofollow-import-to=PySide6.QtQuick" )
    EXTRA_ARGS+=( "--nofollow-import-to=PySide6.QtQuickWidgets" )
fi
if [ -n "${NUITKA_JOBS:-}" ]; then
    EXTRA_ARGS+=( "--jobs=$NUITKA_JOBS" )
fi
if [ "${NUITKA_LOW_MEMORY:-0}" = "1" ]; then
    EXTRA_ARGS+=( "--low-memory" )
fi

mkdir -p "$BUILD_DIR"
rm -rf "$BUILD_DIR/run_atbcmder.dist" "$DIST_DIR"

# PyPA manylinux images ship no shared libpython and archive libpython*.a to discourage
# wheel linking; Nuitka standalone needs the static archive unpacked to embed Python.
if [ -f /opt/_internal/static-libs-for-embedding-only.tar.xz ]; then
    PY_STATIC_LIB=$("$PY" -c "import os, sysconfig; print(os.path.join(sysconfig.get_config_var('LIBPL') or '', sysconfig.get_config_var('LIBRARY') or ''))")
    if [ -n "$PY_STATIC_LIB" ] && [ ! -f "$PY_STATIC_LIB" ]; then
        echo "📦 Extracting manylinux static libpython archive for Nuitka embedding..."
        (cd /opt/_internal && tar xf static-libs-for-embedding-only.tar.xz)
    fi
fi

# ATBOffice: only the Latin fonts (and their license) that stand in for Calibri, Cambria and Times New Roman.
# Never use --include-package-data=atboffice: it adds 70 MB of CJK fonts, dictionaries and catalogs.
OFFICE_FONT_DIR=$("$PY" -c "import importlib.util as u, sys; m = [x for x in ('atboffice.embed', 'msoffcrypto', 'olefile') if u.find_spec(x) is None]; sys.exit('❌ Error: missing Office build dependencies: ' + ', '.join(m) + '. Run pip install -e . first.') if m else print(u.find_spec('atboffice').submodule_search_locations[0] + '/resources/fonts')")
# The "*.tests" exclusions below spare names starting with "at": ATBOffice computes T.TEST and
# others in a module named "tests", and Nuitka lets an exclusion win over any inclusion.
OFFICE_ARGS=()
for font in "$OFFICE_FONT_DIR"/*.ttf "$OFFICE_FONT_DIR/OFL.txt"; do
    [ -f "$font" ] || { echo "❌ Error: $font is missing." >&2; exit 1; }
    OFFICE_ARGS+=( "--include-data-files=$font=atboffice/resources/fonts/$(basename "$font")" )
done

echo "🔨 Building ATBCmder with Nuitka $NUITKA_VERSION..."
PYTHONPATH=src "$PY" -m nuitka \
    --standalone \
    --lto=no \
    --output-filename=ATBCmder \
    --linux-icon="$ICON_PATH" \
    --enable-plugin=pyside6 \
    --include-qt-plugins=sensible,platforms,platforminputcontexts,wayland-shell-integration,wayland-decoration-client,wayland-graphics-integration-client,xcbglintegrations,imageformats,iconengines,tls,multimedia \
    --include-package=atbcmder \
    --include-package-data=atbcmder \
    --include-package-data=pypinyin \
    --include-package-data=docx \
    --include-package-data=pptx \
    --include-package=fsspec \
    --include-package=paramiko \
    --include-package=webdav3 \
    --include-package=requests \
    --include-package=urllib3 \
    --include-package=six \
    --include-package=stone \
    --include-package=googleapiclient \
    --include-package=google.auth \
    --include-package=google_auth_oauthlib \
    --include-package=google_auth_httplib2 \
    --include-package-data=googleapiclient \
    --include-package=keyring \
    --include-package=secretstorage \
    --include-package=jeepney \
    --include-package=send2trash \
    --include-package=numpy \
    --include-package=PIL \
    --include-package=chardet \
    --include-package=psutil \
    --include-package=py7zr \
    --include-package=pyzipper \
    --include-package=markdown \
    --include-package=markdown_it \
    --include-package=mdit_py_plugins \
    --include-package=mdurl \
    --include-package=python_calamine \
    --include-package=msgspec \
    --include-package=zstandard \
    --include-package=lz4 \
    --include-package=msgpack \
    --include-package=cbor2 \
    --include-package=docutils \
    --include-package=psd_tools \
    --include-package=pygments \
    --include-package=mutagen \
    --include-package=yaml \
    --include-package=openpyxl \
    --include-package=xlrd \
    --include-package=defusedxml \
    --include-package=atboffice.embed \
    --include-package=msoffcrypto \
    --include-package=olefile \
    --include-data-dir=src/atbcmder/resources=atbcmder/resources \
    --include-data-dir=src/atbcmder/locale=atbcmder/locale \
    --include-data-dir=resource=resource \
    --include-data-files=LICENSE=LICENSE \
    --include-data-files=docs/LICENSE-COMMERCIAL.md=LICENSE-COMMERCIAL.md \
    "${EXTRA_ARGS[@]}" \
    "${OFFICE_ARGS[@]}" \
    --nofollow-import-to=objc \
    --nofollow-import-to=AppKit \
    --nofollow-import-to=Foundation \
    --nofollow-import-to=Cocoa \
    --nofollow-import-to=CoreServices \
    --nofollow-import-to=FSEvents \
    --nofollow-import-to=Quartz \
    --nofollow-import-to=xattr \
    --nofollow-import-to=pytest \
    --nofollow-import-to=hypothesis \
    --nofollow-import-to="[!a]*.tests" \
    --nofollow-import-to="a[!t]*.tests" \
    --nofollow-import-to="[!a]*.testing" \
    --nofollow-import-to="a[!t]*.testing" \
    --nofollow-import-to=numpy.tests \
    --nofollow-import-to=numpy.typing.tests \
    --nofollow-import-to=fsspec.tests \
    --nofollow-import-to=fitz \
    --nofollow-import-to=pymupdf \
    --nofollow-import-to=cv2 \
    --nofollow-import-to=invoke \
    --nofollow-import-to=jinja2 \
    --nofollow-import-to=smbclient \
    --nofollow-import-to=smbprotocol \
    --nofollow-import-to=spnego \
    --nofollow-import-to=PySide6.Qt3DCore \
    --nofollow-import-to=PySide6.Qt3DRender \
    --nofollow-import-to=PySide6.QtCharts \
    --nofollow-import-to=PySide6.QtDesigner \
    --nofollow-import-to=PySide6.QtSql \
    --nofollow-import-to=PySide6.QtTest \
    --nofollow-import-to=tkinter \
    --nofollow-import-to=_tkinter \
    --nofollow-import-to=PIL.ImageTk \
    --nofollow-import-to=PIL._tkinter_finder \
    --nofollow-import-to=ruff \
    --nofollow-import-to=pyright \
    --nofollow-import-to=atboffice.mcp \
    --nofollow-import-to=atboffice.ui.shell \
    --nofollow-import-to=atboffice.ui.dialogs \
    --nofollow-import-to=atboffice.ui.panes \
    --nofollow-import-to=atboffice.core.updater \
    --nofollow-import-to=atboffice.modules.writer.dialogs \
    --nofollow-import-to=atboffice.modules.writer.panes \
    --nofollow-import-to=atboffice.modules.spreadsheet.dialogs \
    --nofollow-import-to=atboffice.modules.spreadsheet.panes \
    --nofollow-import-to=atboffice.modules.presentation.dialogs \
    --nofollow-import-to=atboffice.modules.presentation.panes \
    --nofollow-import-to=mcp \
    --nofollow-import-to=uvicorn \
    --nofollow-import-to=starlette \
    --nofollow-import-to=pydantic \
    --nofollow-import-to=pydantic_core \
    --nofollow-import-to=rpds \
    --nofollow-import-to=dropbox \
    --no-deployment-flag=excluded-module-usage \
    --output-dir="$BUILD_DIR" \
    --assume-yes-for-downloads \
    "$ENTRY_POINT"

mv "$BUILD_DIR/run_atbcmder.dist" "$DIST_DIR"
if [ ! -x "$DIST_DIR/ATBCmder" ]; then
    echo "❌ Error: Nuitka did not produce $DIST_DIR/ATBCmder." >&2
    exit 1
fi

# The bridge lives next to the executable, where bridge_installer looks first.
install -m 0755 "$ATBSYS_BIN" "$DIST_DIR/atbsys"

# Ship the pure-Python dropbox SDK directly in the bundle directory (on sys.path) instead of
# compiling its multi-megabyte generated Stone schemas to C, which OOMs GCC on Linux CI runners.
"$PY" - "$DIST_DIR/dropbox" <<'PY'
import dropbox, pathlib, shutil, sys
src = pathlib.Path(dropbox.__file__).resolve().parent
dst = pathlib.Path(sys.argv[1])
if dst.exists():
    shutil.rmtree(dst)
shutil.copytree(src, dst, ignore=shutil.ignore_patterns("__pycache__", "*.pyc"))
assert (dst / "__init__.py").is_file() and (dst / "files.py").is_file(), f"incomplete dropbox copy in {dst}"
print(f"   -> Copied pure-Python dropbox SDK into {dst}")
PY

# Portable tarballs must start on distributions without libxcb-cursor0 and friends.
if [ "${SKIP_BUNDLE_PORTABLE_LIBS:-0}" = "1" ]; then
    echo "   -> SKIP_BUNDLE_PORTABLE_LIBS=1: not bundling the XCB glue libraries."
else
    bash "$PROJECT_ROOT/scripts/linux/bundle_portable_libs.sh" "$DIST_DIR"
fi
echo "✅ Build completed: $DIST_DIR"
