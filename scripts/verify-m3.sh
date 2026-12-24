#!/bin/bash
# Run all offline groups, then return the combined result. No external requests.
set -u
cd "$(dirname "$0")/.."
app=dist/M3-Build2/TRACE-M3.app
out=evidence/m3
mkdir -p "$out" .work/m3-test .work/swiftmodules
fail=0
verify_group(){
  name="$1"; shift
  if "$@" >"$out/$name.txt" 2>&1; then
    echo "OK  $name"
  else
    echo "ERR $name"
    tail -15 "$out/$name.txt"
    fail=1
  fi
}
check_m3_bridge(){
  cp "$app/Contents/MacOS/trace-market-core" .work/m3-test/trace-market-core &&
  swiftc -module-cache-path .work/swiftmodules -target arm64-apple-macos13.0 research/binance/{Trades,Transport}.swift apps/m3/Session.swift tests/integration/m3.swift -o .work/m3-test/bridge &&
  .work/m3-test/bridge
}
check_trades(){
  swiftc -module-cache-path .work/swiftmodules research/binance/{Trades,PublicFeed,Transport}.swift tests/integration/binance.swift -o .work/m3-test/binance &&
  .work/m3-test/binance
}
verify_group rust cargo test --locked --offline
verify_group clippy cargo clippy --offline --locked --all-targets -- -D warnings
verify_group synthetic python3 tests/integration/m3.py
verify_group bridge check_m3_bridge
verify_group trades check_trades
verify_group exness node --test tests/integration/exness.mjs
verify_group terminal python3 tests/integration/exness_terminal.py
verify_group signature codesign --verify --deep --strict --verbose=2 "$app"
verify_group previous shasum -a 256 -c "$out/v1.sha256"
verify_group desktop codesign --verify --deep --strict dist/Build4/TRACE.app
verify_group memory python3 TRI_NHO/tra_cuu.py --check
exit "$fail"
