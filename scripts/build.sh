#!/bin/bash
# R21 is the default. The archived M2 toolchain is retained only for explicitly scoped work.
if [[ "${TRACE_LEGACY_M2:-0}" != 1 ]]; then
  exec /bin/bash "$(dirname "$0")/build-mt5.sh" "$@"
fi
set -eu
cd "$(dirname "$0")/.."
out=apps/desktop/dist
project=apps/desktop/src-tauri
app=${TRACE_BUNDLE:-dist/Integrated/TRACE.app}
bundle="$app/Contents"
if [[ "${1:-}" == qa ]]; then
  export TAURI_CONFIG='{"identifier":"local.trace.m2qa"}'
  app=.work/TRACE-QA.app
  bundle="$app/Contents"
fi
export TRACE_BUNDLE="$app"
mkdir -p "$out" "$bundle/MacOS" "$bundle/Resources"
  node_modules/.bin/tsc --lib ES2022,DOM --target ES2021 --module none --outFile "$out/lab.js" apps/desktop/src/{bar,indicators,chart,market,channels,main,panels,labels,paths,probabilities,benchmark,validation,stability,confirmation,desk,feed,lab,protection,research,series,exits,settings,preflight,simulation,marketForm,live,pulse,adaptive,advisor,tabChat,rr,performance,journalChart,journal,chartInk,chartLab,chartDesk,comparison,coverage,workspace,selftest}.ts
  node_modules/.bin/tsc --lib ES2022,WebWorker --target ES2021 --module none --outFile "$out/indicatorWorker.js" apps/desktop/src/{bar,indicators,indicatorWorker}.ts
  cp apps/desktop/{lab.css,index.html} "$out/"
  cp node_modules/lightweight-charts/dist/lightweight-charts.standalone.production.js "$out/chart.js"
cargo build --release --offline --locked
cargo build --manifest-path "$project/Cargo.toml" --release --offline --locked
cp apps/desktop/mac/Info.plist "$bundle/"
plutil -replace CFBundleVersion -string 21 "$bundle/Info.plist"
if [[ "${1:-}" == qa ]]; then
  plutil -replace CFBundleIdentifier -string local.trace.m2qa "$bundle/Info.plist"
  plutil -replace CFBundleName -string TRACE-QA "$bundle/Info.plist"
  plutil -replace CFBundleDisplayName -string TRACE-QA "$bundle/Info.plist"
fi
cp "$project/icons/AppIcon.icns" "$bundle/Resources/"
cp node_modules/lightweight-charts/LICENSE "$bundle/Resources/Lightweight-Charts-LICENSE.txt"
cp "$project/target/release/trace-desktop" "$bundle/MacOS/TRACE"
cp target/release/trace-core "$bundle/MacOS/"
mkdir -p .work/swiftmodules
swiftc -parse-as-library -O -module-cache-path .work/swiftmodules -target arm64-apple-macos13.0 apps/desktop/mac/{DeepSeek,KeyEntry}.swift -o "$bundle/MacOS/trace-deepseek"
codesign -f -s - "$bundle/MacOS/trace-deepseek"
swiftc -parse-as-library -O -module-cache-path .work/swiftmodules -target arm64-apple-macos13.0 apps/desktop/mac/{Advisor,KeyEntry,ChatLogin}.swift -o "$bundle/MacOS/trace-advisor"
codesign -f -s - "$bundle/MacOS/trace-advisor"
"$bundle/MacOS/trace-advisor" test
cargo build --offline --locked --release -p trace-core --example m3
cp target/release/examples/m3 "$bundle/MacOS/trace-market-core"
swiftc -parse-as-library -D TRACE_INTEGRATED -O -module-cache-path .work/swiftmodules -target arm64-apple-macos13.0 research/binance/{Trades,Transport}.swift apps/m3/Session.swift apps/desktop/mac/{Minutes,Pulse,ContractData,MarketFeed}.swift -o "$bundle/MacOS/trace-feed"
for exe in trace-market-core trace-feed; do codesign -f -s - "$bundle/MacOS/$exe"; done
"$bundle/MacOS/trace-feed" --offline-smoke | grep -q OFFLINE
python3 scripts/licenses.py
codesign -f -s - "$bundle/MacOS/trace-core"
codesign -f -s - "$app"
codesign --verify --deep --strict "$app"
plutil -lint "$bundle/Info.plist"

if [[ "$app" == dist/Integrated/TRACE.app && "${TRACE_KEEP_VAULT:-}" != 1 ]]; then
  # A freshly ad-hoc signed vault may need Keychain approval. A normal
  # desktop rebuild must not replace a working credential reader.
  if [[ -d dist/Integrated/TRACE-Vault.app && "${TRACE_KEEP_VAULT:-1}" != 0 ]]; then
    codesign --verify --strict -R='identifier "local.trace.vault"' dist/Integrated/TRACE-Vault.app
    echo "Đã giữ TRACE-Vault hiện có. Dùng TRACE_KEEP_VAULT=0 khi cần dựng lại tiện ích."
  else
    bash scripts/build-keys.sh
  fi
fi
