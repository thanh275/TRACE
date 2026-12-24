#!/bin/bash
set -eu
cd "$(dirname "$0")/.."
dest=${TRACE_VAULT_DIR:-dist/Integrated}
bundle="$dest/TRACE-Vault.app/Contents"
mkdir -p "$bundle/MacOS" "$bundle/Resources"
cp apps/desktop/mac/Info.plist "$bundle/Info.plist"
for attr in CFBundleName CFBundleExecutable CFBundleDisplayName; do
  plutil -replace "$attr" -string TRACE-Vault "$bundle/Info.plist"
done
plutil -replace CFBundleIdentifier -string local.trace.vault "$bundle/Info.plist"
touch "$bundle/Resources/live-v1"
cp dist/Integrated/TRACE.app/Contents/Resources/AppIcon.icns "$bundle/Resources/"
mkdir -p .work/vault-build
cp scripts/TraceKeys.swift .work/vault-build/main.swift
swiftc -D KEY_STATUS -O -module-cache-path .work/swiftmodules -target arm64-apple-macos13.0 .work/vault-build/main.swift scripts/MarketCheck.swift -o "$bundle/MacOS/TRACE-Vault"
codesign --force --sign - "$dest/TRACE-Vault.app"
codesign --verify --strict "$dest/TRACE-Vault.app"

"$bundle/MacOS/TRACE-Vault" --test
