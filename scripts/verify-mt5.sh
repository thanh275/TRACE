#!/bin/bash
set -euo pipefail
cd "$(dirname "$0")/.."
bash scripts/build-mt5.sh --qa
/usr/bin/python3 -ISB tests/mt5/native.py
if [[ -d TRI_NHO/QUYET_DINH || -f TRI_NHO/00_DOC_TRUOC.md || -f AGENTS.md ]]; then
  /usr/bin/python3 -ISB TRI_NHO/tra_cuu.py --check
else
  echo "Source checkout only. Private project notes not present, documentation check skipped."
fi
