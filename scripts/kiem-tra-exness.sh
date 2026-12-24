#!/bin/bash
set +x
set +a
set -euo pipefail
ulimit -c 0
cd "$(dirname "$0")/.."
if [[ ! -t 0 || ! -t 1 || $# -ne 0 ]]; then
  echo "TRACE_EXNESS=TERMINAL_ONLY"
  exit 2
fi
# Start Node in a minimal environment, without diagnostic logging, preload
# modules or proxy variables. All input is read by Node directly from the TTY.
exec /usr/bin/env -i PATH=/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin \
  node scripts/exness-cli.mjs
