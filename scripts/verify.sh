#!/bin/bash
# R21 is the default. The archived M2 toolchain is retained only for explicitly scoped work.
if [[ "${TRACE_LEGACY_M2:-0}" != 1 ]]; then
  exec /bin/bash "$(dirname "$0")/verify-mt5.sh" "$@"
fi
# Run every group and report all failures before returning.
set -u
cd "$(dirname "$0")/.."
out=.work/continuous/checks
mkdir -p "$out"
if [[ -n "${TRACE_QA_RUN:-}" ]]; then
  test -s "$TRACE_QA_RUN/M2/result.jsonl" || exit 2
  ln -sfn "$TRACE_QA_RUN/M2" "$out/M2"
  ln -sfn "$TRACE_QA_RUN/Reports" "$out/Reports"
fi
fail=0
bundle="${TRACE_BUNDLE:-$PWD/dist/Integrated/TRACE.app}"
export TRACE_TEST_CORE="$bundle/Contents/MacOS/trace-core"
verify_group(){
  name="$1"; shift
  if "$@" >"$out/$name.txt" 2>&1; then
    echo "OK  $name"
  else
    echo "ERR $name"
    tail -20 "$out/$name.txt"
    fail=1
  fi
}
check_deepseek() {
  swiftc -parse-as-library -D LAB_TEST -module-cache-path .work/swiftmodules -target arm64-apple-macos13.0 apps/desktop/mac/DeepSeek.swift -o .work/deepseek-check && .work/deepseek-check
}
verify_group vault_offline "$(dirname "$bundle")/TRACE-Vault.app/Contents/MacOS/TRACE-Vault" --test
verify_group advisor python3 tests/integration/advisor.py
verify_group proposal "$bundle/Contents/MacOS/trace-advisor" test
verify_group recovery python3 tests/integration/recovery.py
verify_group minutes "$bundle/Contents/MacOS/trace-feed" --test-minutes
check_archive_boundary() {
  swiftc -parse-as-library -module-cache-path .work/swiftmodules -target arm64-apple-macos13.0 research/binance/Transport.swift apps/desktop/mac/ContractData.swift tests/integration/ArchiveBoundary.swift -o .work/archive-boundary && .work/archive-boundary
}
verify_group archive_boundary check_archive_boundary
verify_group workspace python3 tests/integration/workspace.py
verify_group adaptive python3 tests/integration/adaptive.py
verify_group market_sync python3 tests/integration/market_sync.py
verify_group live node tests/integration/live.mjs
verify_group products python3 tests/integration/products.py
verify_group deepseek check_deepseek
verify_group rust cargo test --locked --offline
verify_group clippy cargo clippy --offline --locked --all-targets -- -D warnings
verify_group desktop cargo clippy --offline --locked --release --manifest-path apps/desktop/src-tauri/Cargo.toml -- -D warnings
verify_group preflight python3 tests/integration/preflight.py
verify_group history python3 tests/integration/history.py
verify_group channels python3 tests/integration/channels.py
verify_group labels python3 tests/integration/labels.py
verify_group paths python3 tests/integration/paths.py
verify_group probabilities python3 tests/integration/probabilities.py
verify_group benchmark python3 tests/integration/benchmark.py
verify_group protection python3 tests/integration/protection.py
verify_group exits python3 tests/integration/exits.py
verify_group research python3 tests/integration/research_books.py
verify_group series python3 tests/integration/series_books.py
verify_group stability python3 tests/integration/stability.py
verify_group confirmation python3 tests/integration/confirmation.py
verify_group selection python3 tests/integration/selection.py
verify_group comparison python3 tests/integration/comparison.py
verify_group settlement python3 tests/integration/settlement.py
verify_group registration python3 tests/integration/registration.py
verify_group response python3 tests/integration/response.py
verify_group shadow python3 tests/integration/parallel.py
verify_group desk python3 tests/integration/desk.py
verify_group desk_ui node tests/integration/desk.mjs
verify_group feed python3 tests/integration/feed.py
verify_group archive python3 tests/integration/archive.py
verify_group coverage python3 tests/integration/coverage.py
verify_group groups python3 tests/integration/groups.py
verify_group paper python3 tests/integration/paper.py
verify_group validation python3 tests/integration/validation.py
verify_group timeline python3 tests/integration/timeline.py
verify_group ts node_modules/.bin/tsc --target ES2021 --lib ES2022,DOM --module none --noEmit apps/desktop/src/*.ts
verify_group core .work/duck/bin/python tests/integration/run.py
verify_group faults cargo build --offline --locked --features fault-injection
verify_group cuts python3 tests/integration/cuts.py
verify_group protection_cuts python3 tests/integration/protection.py --cuts
verify_group exit_cuts python3 tests/integration/exits.py --cuts
verify_group research_cuts python3 tests/integration/research_books.py --cuts
verify_group comparison_cuts python3 tests/integration/comparison.py --cuts
verify_group settlement_cuts python3 tests/integration/settlement.py --cuts
verify_group confirmation_cuts python3 tests/integration/confirmation.py --cuts
verify_group shadow_cuts python3 tests/integration/parallel.py --cuts
verify_group group_cuts python3 tests/integration/groups.py --cuts
verify_group paper_cuts python3 tests/integration/paper.py --cuts
verify_group simulation node tests/integration/simulation.mjs
verify_group rr node tests/integration/rr.mjs
verify_group metrics node tests/integration/metrics.mjs
verify_group indicators node tests/integration/indicators.mjs
verify_group reference python3 tests/integration/reference.py
verify_group parquet .work/duck/bin/python tests/integration/snapshot.py
verify_group journal python3 tests/integration/verify_journal.py "$out"
verify_group mac python3 tests/integration/verify_mac.py "$out"
verify_group signature codesign --verify --deep --strict --verbose=2 "$bundle"
verify_group memory python3 TRI_NHO/tra_cuu.py --check
exit "$fail"
