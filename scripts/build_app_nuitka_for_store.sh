#!/bin/bash
# Build ATBCmder into a macOS .app and .pkg for Mac App Store

set -e

PROJECT_ROOT=$(cd "$(dirname "$0")/.." && pwd)
echo "$PROJECT_ROOT"
cd "$PROJECT_ROOT"

TEAM_ID="WC7C59Q92T"

# ==========================================
# 1. 核心变量配置区 (请核对这些信息)
# ==========================================
APP_NAME="ATBCmder"
BUNDLE_ID="com.aitobox.atbcmder"
APP_VERSION="1.0.0" # App Store 要求标准的三段式版本号
ENTRY_POINT="run_atbcmder.py"
ICON_PATH="resource/AppIcon.icns"
OUTPUT_DIR="build"

#plutil -replace CFBundleVersion -string "3" "$INFO_PLIST" # Build Number

# 证书配置：请在“钥匙串访问”中找到这两张证书的精确全名
# 注意：一定要包含括号里的 Team ID
APP_CERT_NAME="Shanghai Tianzhi Cloud Information Technology Co., LTD (WC7C59Q92T)"
INSTALL_CERT_NAME="Shanghai Tianzhi Cloud Information Technology Co., LTD (WC7C59Q92T)"

# 描述文件路径 (假设你放在了项目根目录的 certs 文件夹下)
PROVISION_FILE="$PROJECT_ROOT/certs/ATBCmder_MAC_Profile.provisionprofile"

rm -rf $PROJECT_ROOT/$OUTPUT_DIR/

# ==========================================
# 2. Nuitka 编译阶段
# ==========================================
echo "🚀 [1/5] Building $APP_NAME using Nuitka..."

if [ ! -f "$ICON_PATH" ]; then
    echo "Icon not found! Generating icon first..."
    ./scripts/build_icons.sh
fi

mkdir -p "$OUTPUT_DIR"

# Nuitka 编译命令
PYTHONPATH=src conda run -n ATBCmder python -m nuitka \
    --standalone \
    --macos-create-app-bundle \
    --macos-app-icon="$ICON_PATH" \
    --macos-app-name="$APP_NAME" \
    --macos-app-version="$APP_VERSION" \
    --enable-plugin=pyside6 \
    --include-qt-plugins=sensible,multimedia \
    --noinclude-qt-translations \
    --include-package-data=atbcmder \
    --include-package-data=pypinyin \
    --include-data-dir=resource=resource \
    --nofollow-import-to=PySide6.QtWebEngineWidgets \
    --nofollow-import-to=PySide6.QtWebEngineCore \
    --nofollow-import-to=fitz \
    --nofollow-import-to=pymupdf \
    --output-dir="$OUTPUT_DIR" \
    --assume-yes-for-downloads \
    "$ENTRY_POINT"

APP_BUNDLE="$OUTPUT_DIR/${APP_NAME}.app"

if [ -d "$OUTPUT_DIR/run_atbcmder.app" ]; then
    rm -rf "$APP_BUNDLE"
    mv "$OUTPUT_DIR/run_atbcmder.app" "$APP_BUNDLE"
fi

# ==========================================
# 3. App Store 资质注入与沙盒配置
# ==========================================
echo "🔧 [2/5] Injecting App Store metadata and Provisioning Profile..."

# 注入描述文件
if [ -f "$PROVISION_FILE" ]; then
    cp "$PROVISION_FILE" "$APP_BUNDLE/Contents/embedded.provisionprofile"
else
    echo "❌ Error: Provisioning profile not found at $PROVISION_FILE"
    exit 1
fi

# 修复 Info.plist 满足 MAS 要求
INFO_PLIST="$APP_BUNDLE/Contents/Info.plist"
plutil -replace CFBundleIdentifier -string "$BUNDLE_ID" "$INFO_PLIST"
plutil -replace CFBundleShortVersionString -string "$APP_VERSION" "$INFO_PLIST"
plutil -replace CFBundleVersion -string "3" "$INFO_PLIST" # Build Number

# 设置应用分类（效率工具）
plutil -replace LSApplicationCategoryType -string "public.app-category.productivity" "$INFO_PLIST"

# 🚀 新增：App Store 强制要求的平台与系统版本声明
# 1. 声明这是一个应用程序 (Application)
plutil -replace CFBundlePackageType -string "APPL" "$INFO_PLIST"
# 2. 声明支持的最低系统版本 (根据你之前编译日志，Nuitka 输出了 macOS 12.0)
plutil -replace LSMinimumSystemVersion -string "12.0" "$INFO_PLIST"
# 3. 极其重要：声明这是一个 macOS 平台的应用
plutil -replace CFBundleSupportedPlatforms -json '["MacOSX"]' "$INFO_PLIST"

# 🚀 新增：防止 Qt multimedia 插件触发 TCC 隐私暗杀机制
plutil -replace NSCameraUsageDescription -string "ATBCmder 需要访问相机以支持多媒体预览功能。" "$INFO_PLIST"
plutil -replace NSMicrophoneUsageDescription -string "ATBCmder 需要访问麦克风以支持多媒体预览功能。" "$INFO_PLIST"
plutil -replace NSLocationUsageDescription -string "ATBCmder 需要位置权限以支持本地网络功能。" "$INFO_PLIST"
plutil -replace NSBluetoothAlwaysUsageDescription -string "ATBCmder 需要蓝牙权限以支持外部设备连接。" "$INFO_PLIST"

# 动态生成 entitlements.plist ... (接后面的代码)

# 动态生成 entitlements.plist (增加 Apple 强制要求的应用标识符与 Hardened Runtime 豁免)
ENTITLEMENTS_FILE="$OUTPUT_DIR/entitlements.plist"
cat <<EOF > "$ENTITLEMENTS_FILE"
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
    <!-- 沙盒与基础权限 -->
    <key>com.apple.security.app-sandbox</key>
    <true/>
    <key>com.apple.security.files.user-selected.read-write</key>
    <true/>
    <key>com.apple.security.network.client</key>
    <true/>

    <!-- TestFlight 强制要求的应用标识符 -->
    <key>com.apple.application-identifier</key>
    <string>${TEAM_ID}.${BUNDLE_ID}</string>
    <key>com.apple.developer.team-identifier</key>
    <string>${TEAM_ID}</string>

    <!-- 🚀 针对 Python/PySide6 Segmentation Fault 的救命豁免权 🚀 -->
    <!-- 允许执行未签名的动态分配内存 (解决 libffi 和 PySide6 的段错误核心) -->
    <key>com.apple.security.cs.allow-unsigned-executable-memory</key>
    <true/>
    <!-- 允许加载未通过严格苹果验证的第三方 C 扩展库 (.so 文件) -->
    <key>com.apple.security.cs.disable-library-validation</key>
    <true/>
    <!-- 允许 JIT 编译 (防止正则表达式引擎等底层组件崩溃) -->
    <key>com.apple.security.cs.allow-jit</key>
    <true/>
</dict>
</plist>
EOF

# ==========================================
# 4. 清理与深度代码签名
# ==========================================
echo "🔐 [3/5] Performing deep code signing..."

# 强行清除系统中可能存在的下载隔离属性 (解决 91109 错误)
echo "   -> Removing quarantine attributes..."
xattr -cr "$APP_BUNDLE"

# 剥离非二进制数据文件的可执行权限，防止苹果静态分析误判
echo "   -> Fixing permissions for non-code files..."
find "$APP_BUNDLE/Contents/MacOS" -type f | while read -r filepath; do
    if ! file "$filepath" | grep -q "Mach-O"; then
        chmod -x "$filepath"
    fi
done

# 清理无用头文件
find "$APP_BUNDLE" -name "Headers" -type d -exec rm -rf {} + 2>/dev/null || true
find "$APP_BUNDLE" -name "PrivateHeaders" -type d -exec rm -rf {} + 2>/dev/null || true

# 🚀 新增：清理 Nuitka 产生的 0 字节占位文件，防止 codesign 崩溃
find "$APP_BUNDLE" -name ".keep_dir.txt" -delete 2>/dev/null || true

# 🚀 核心修复：由内而外签名所有内部文件（取消 Mach-O 限制，所有文件全部签名！）
echo "   -> Signing internal libraries and data files..."
find "$APP_BUNDLE/Contents/MacOS" -type f | while read -r filepath; do
    # 跳过主程序（主程序要在最后单独带权限签名）
    if [[ "$filepath" != *"/$APP_NAME" ]] && [[ "$filepath" != *"/run_atbcmder" ]]; then
        codesign --force --options runtime --sign "$APP_CERT_NAME" "$filepath"
    fi
done

# 签所有的 Frameworks
echo "   -> Signing frameworks..."
if [ -d "$APP_BUNDLE/Contents/Frameworks" ]; then
    find "$APP_BUNDLE/Contents/Frameworks" -name "*.framework" -type d | while read -r framework; do
        codesign --force --options runtime --sign "$APP_CERT_NAME" "$framework"
    done
fi

# 最后，给最外层的主程序签名（全村唯一带 entitlements 的地方！）
echo "   -> Signing main application..."
codesign --force --verify --verbose --sign "$APP_CERT_NAME" --options runtime --entitlements "$ENTITLEMENTS_FILE" "$APP_BUNDLE"

# ==========================================
# 5. 生成 PKG 安装包
# ==========================================
echo "📦 [4/5] Building PKG for App Store Connect..."

PKG_PATH="$OUTPUT_DIR/${APP_NAME}.pkg"
productbuild --component "$APP_BUNDLE" /Applications --sign "$INSTALL_CERT_NAME" "$PKG_PATH"

echo "✅ [5/5] All done! PKG is ready at: $PKG_PATH"
echo "You can now upload $PKG_PATH using the Transporter app."
