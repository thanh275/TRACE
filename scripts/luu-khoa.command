#!/bin/bash
set +x
set -eu
umask 077
ulimit -c 0
cd "$(dirname "$0")/.."
mkdir -p runtime/credentials .work
if [[ ! -x .work/trace-keys ]]; then
  /usr/bin/swiftc -module-cache-path .work/swiftmodules -O scripts/TraceKeys.swift -o .work/trace-keys
  .work/trace-keys --test
fi
cd runtime/credentials
exec /usr/bin/env -i HOME="$HOME" PATH=/usr/bin:/bin LANG=en_US.UTF-8 ../../.work/trace-keys
