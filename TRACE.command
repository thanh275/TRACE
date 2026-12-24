#!/bin/bash
set -euo pipefail
cd "$(dirname "$0")"
app="$PWD/dist/MT5/TRACE.app"
if [[ ! -d "$app" ]]; then
  export PATH="$PATH:/opt/homebrew/bin:/usr/local/bin"
  if ! command -v node >/dev/null || ! /usr/bin/xcrun --find swiftc >/dev/null; then
    echo "Cần Node.js và Xcode Command Line Tools để dựng TRACE từ mã nguồn."
    exit 1
  fi
  mt5="/Applications/MetaTrader 5.app"
  editor="$HOME/Library/Application Support/net.metaquotes.wine.metatrader5/drive_c/Program Files/MetaTrader 5/MetaEditor64.exe"
  if [[ ! -f "$editor" ]]; then
    if [[ ! -d "$mt5" ]]; then
      echo "Hãy cài MetaTrader 5 cho Mac trong Applications trước khi chạy TRACE."
      exit 1
    fi
    echo "Đang chờ MT5 khởi tạo MetaEditor. Đăng nhập tài khoản Demo trong MT5 nếu được yêu cầu."
    /usr/bin/open "$mt5"
    for ((i=0; i<120; i++)); do
      [[ -f "$editor" ]] && break
      /bin/sleep 1
    done
    if [[ ! -f "$editor" ]]; then
      echo "Chưa tìm thấy MetaEditor. Hoàn tất khởi tạo MT5 rồi mở lại TRACE.command."
      exit 1
    fi
  fi
  /bin/bash scripts/build-mt5.sh
fi
/usr/bin/codesign --verify --deep --strict "$app"
/usr/bin/open "$app"
