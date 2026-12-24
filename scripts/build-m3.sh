#!/bin/bash
set -euo pipefail
cd "$(dirname "$0")/.."
app=dist/M3-Build2/TRACE-M3.app
bundle="$app/Contents"
mkdir -p "$bundle"/{MacOS,Resources} .work/swiftmodules
cargo build --offline --locked --release -p trace-core --example m3
cp target/release/examples/m3 "$bundle/MacOS/trace-market-core"
codesign -f -s - "$bundle/MacOS/trace-market-core"
swiftc -O -module-cache-path .work/swiftmodules -target arm64-apple-macos13.0 research/binance/{Trades,Transport}.swift apps/m3/*.swift -o "$bundle/MacOS/TRACE-M3"
cp apps/desktop/src-tauri/icons/AppIcon.icns "$bundle/Resources/"
python3 scripts/m3-notices.py "$bundle/Resources/NOTICE.txt"
cp apps/desktop/mac/Info.plist "$bundle/"
plutil -replace CFBundleIdentifier -string local.trace.m3b2 "$bundle/Info.plist"
for field in CFBundleDisplayName CFBundleName CFBundleExecutable; do
  plutil -replace "$field" -string TRACE-M3 "$bundle/Info.plist"
done
plutil -replace CFBundleVersion -string 2 "$bundle/Info.plist"
plutil -replace CFBundleShortVersionString -string 0.1.1 "$bundle/Info.plist"
plutil -lint "$bundle/Info.plist"
test ! "$bundle/MacOS/trace-market-core" -ef "$bundle/MacOS/TRACE-M3"
printf '%s\n' 'init {"mask":2,"tick":"0.01"}' poll | "$bundle/MacOS/trace-market-core" | grep -q '"mask":2'
codesign -f -s - "$app"
codesign --verify --deep --strict --verbose=2 "$app"
