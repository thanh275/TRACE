#!/bin/bash
set -euo pipefail
cd "$(dirname "$0")/.."
app=dist/Binance/TRACE-Binance.app
bundle="$app/Contents"
mkdir -p "$bundle"/{MacOS,Resources} .work/swiftmodules
swiftc -O -module-cache-path .work/swiftmodules -target arm64-apple-macos13.0 research/binance/*.swift -o "$bundle/MacOS/TRACE-Binance"
cp apps/desktop/src-tauri/icons/AppIcon.icns "$bundle/Resources/"
cp apps/desktop/mac/Info.plist "$bundle/"
plutil -replace CFBundleIdentifier -string local.trace.binance.probe "$bundle/Info.plist"
for field in CFBundleDisplayName CFBundleName CFBundleExecutable; do
  plutil -replace "$field" -string TRACE-Binance "$bundle/Info.plist"
done
plutil -replace CFBundleVersion -string 1 "$bundle/Info.plist"
plutil -replace CFBundleShortVersionString -string 0.1.0 "$bundle/Info.plist"
plutil -lint "$bundle/Info.plist"
codesign -f -s - "$app"
codesign --verify --deep --strict --verbose=2 "$app"
