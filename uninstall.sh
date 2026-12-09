#!/bin/sh
# uninstall.sh — убирает команды «ё» и «rick».
set -eu

BIN="${XDG_BIN_HOME:-$HOME/.local/bin}"
rm -f "$BIN/ё" "$BIN/rick"
echo "удалено: $BIN/ё, $BIN/rick"
