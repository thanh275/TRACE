#!/bin/bash
# Chuẩn bị thư viện phát triển của TRACE. Chạy trong Terminal của chủ máy.
set -eu
cd "$(dirname "$0")/.."
mkdir -p .work
if [ ! -e .git ]; then git init -b main; fi
echo "1/3 • TypeScript và Lightweight Charts"
npm install --ignore-scripts --no-audit --no-fund
echo "2/3 • Tauri 2 cho MacBook"
cargo fetch --manifest-path apps/desktop/src-tauri/Cargo.toml --target aarch64-apple-darwin
echo "3/3 • DuckDB cho kiểm tra Parquet"
uv venv --python 3.13 --allow-existing .work/duck
uv pip install --python .work/duck/bin/python duckdb==1.4.4
echo "TRACE • Chuẩn bị xong"
