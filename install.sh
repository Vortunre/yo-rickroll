#!/bin/sh
# install.sh — ставит команду «ё» (и «rick») в ~/.local/bin.
# Работает в Linux и macOS; нужен только python3 (ffmpeg — для видео).
set -eu

DIR=$(cd "$(dirname "$0")" && pwd)
BIN="${XDG_BIN_HOME:-$HOME/.local/bin}"
mkdir -p "$BIN"

write_wrapper() {
    name="$1"
    cat > "$BIN/$name" <<EOF
#!/bin/sh
exec python3 "$DIR/rick.py" "\$@"
EOF
    chmod +x "$BIN/$name"
}

write_wrapper "rick"
write_wrapper "ё"

echo "установлено: $BIN/ё (и $BIN/rick)"

case ":$PATH:" in
    *":$BIN:"*) ;;
    *) echo "добавьте в PATH:  export PATH=\"$BIN:\$PATH\"" ;;
esac

if command -v python3 >/dev/null 2>&1; then
    echo "python3: $(command -v python3)"
else
    echo "python3 не найден — без него будет работать только готовый бинарь"
fi

if command -v ffmpeg >/dev/null 2>&1; then
    echo "ffmpeg:   $(command -v ffmpeg)"
else
    echo "ffmpeg не найден — будет играть встроенная анимация: ё --anim"
fi

echo
echo "запуск:"
echo "  ё              # клип с RuTube (первый раз скачается) или встроенная анимация"
echo "  ё --anim       # офлайн-анимация, без сети и без ffmpeg"
