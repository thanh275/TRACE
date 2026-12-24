#!/bin/bash
set -euo pipefail
cd "$(dirname "$0")/.."
[[ ! -L .work && ! -L .work/mt5 && ! -L .work/mt5/trace-lab ]]
mkdir -p .work/mt5
xcrun clang -O2 -Wall -Wextra -Werror -mmacosx-version-min=13.0 -framework JavaScriptCore \
  apps/mt5/mac/lab.c -o .work/mt5/trace-lab
codesign --force -s - .work/mt5/trace-lab
codesign --verify --strict .work/mt5/trace-lab
