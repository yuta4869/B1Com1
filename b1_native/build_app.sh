#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
PROJECT_DIR="$(cd "${SCRIPT_DIR}/.." && pwd)"
APP_DIR="${PROJECT_DIR}/B1-014.app"
CONTENTS="${APP_DIR}/Contents"
MACOS_DIR="${CONTENTS}/MacOS"
RESOURCES="${CONTENTS}/Resources"
BUILD_DIR="${SCRIPT_DIR}/build"
ICONSET="${BUILD_DIR}/B1-014.iconset"

PYTHON="${PROJECT_DIR}/.venv/bin/python"
if [[ ! -x "${PYTHON}" ]]; then
  echo "Python environment not found: ${PYTHON}" >&2
  exit 1
fi

"${PYTHON}" "${SCRIPT_DIR}/make_icon.py"

rm -rf "${ICONSET}"
mkdir -p "${ICONSET}"
SOURCE_ICON="${SCRIPT_DIR}/assets/icon_1024.png"
for spec in \
  "16 icon_16x16" "32 icon_16x16@2x" \
  "32 icon_32x32" "64 icon_32x32@2x" \
  "128 icon_128x128" "256 icon_128x128@2x" \
  "256 icon_256x256" "512 icon_256x256@2x" \
  "512 icon_512x512" "1024 icon_512x512@2x"; do
  size="${spec%% *}"
  name="${spec##* }"
  sips -z "${size}" "${size}" "${SOURCE_ICON}" --out "${ICONSET}/${name}.png" >/dev/null
done
iconutil -c icns "${ICONSET}" -o "${BUILD_DIR}/B1-014.icns"
cp "${ICONSET}/icon_256x256.png" "${SCRIPT_DIR}/assets/icon_256x256.png"

rm -rf "${APP_DIR}"
mkdir -p "${MACOS_DIR}" "${RESOURCES}"
cp "${BUILD_DIR}/B1-014.icns" "${RESOURCES}/B1-014.icns"

cat > "${CONTENTS}/Info.plist" <<PLIST
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
  <key>CFBundleName</key><string>B1-014</string>
  <key>CFBundleDisplayName</key><string>B1-014</string>
  <key>CFBundleIdentifier</key><string>com.local.b1014.chat</string>
  <key>CFBundleVersion</key><string>1.0.0</string>
  <key>CFBundleShortVersionString</key><string>1.0</string>
  <key>CFBundlePackageType</key><string>APPL</string>
  <key>CFBundleSignature</key><string>B014</string>
  <key>CFBundleExecutable</key><string>B1014Launcher</string>
  <key>CFBundleIconFile</key><string>B1-014</string>
  <key>LSMinimumSystemVersion</key><string>13.0</string>
  <key>LSMultipleInstancesProhibited</key><true/>
  <key>NSHighResolutionCapable</key><true/>
  <key>NSSupportsAutomaticGraphicsSwitching</key><true/>
  <key>NSMicrophoneUsageDescription</key>
  <string>B1-014が、押して話す音声入力をローカルのWhisperで文字起こしします。</string>
</dict>
</plist>
PLIST

cat > "${MACOS_DIR}/B1014Launcher" <<LAUNCHER
#!/bin/zsh
PROJECT_DIR="${PROJECT_DIR}"
PYTHON="\${PROJECT_DIR}/.venv/bin/python"
LOG_DIR="\${HOME}/Library/Logs/B1-014"
mkdir -p "\${LOG_DIR}"
export PATH="/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin:/usr/sbin:/sbin"
export HF_HUB_OFFLINE=1
export TRANSFORMERS_OFFLINE=1
export PYTHONUNBUFFERED=1
cd "\${PROJECT_DIR}"
exec "\${PYTHON}" "\${PROJECT_DIR}/b1_native/app.py" >> "\${LOG_DIR}/app.log" 2>&1
LAUNCHER
chmod +x "${MACOS_DIR}/B1014Launcher"

plutil -lint "${CONTENTS}/Info.plist"
codesign --force --deep --sign - "${APP_DIR}" >/dev/null
touch "${APP_DIR}"

echo "Built: ${APP_DIR}"
echo "Open with: open '${APP_DIR}'"
