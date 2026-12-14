#!/usr/bin/env bash
# Установка Graphiten в ~/.local (команда graphiten + пункт меню приложений).
#
# То же, что делает приложение из окна настроек («Установить в GNOME»);
# здесь — для установки без запуска. Файлы ярлыка и иконки берутся из
# папки проекта: ярлык — единственный (io.mogged.notes.desktop в корне).
set -e

APP_DIR="$(cd "$(dirname "$0")" && pwd)"
SRC_DIR="$APP_DIR/src"
PREFIX="${PREFIX:-$HOME/.local}"

BIN_DIR="$PREFIX/bin"
APPS_DIR="$PREFIX/share/applications"
ICONS_DIR="$PREFIX/share/icons/hicolor/scalable/apps"
LIB_DIR="$PREFIX/lib/graphiten"

if ! python3 -c "import gi; gi.require_version('Gtk', '4.0'); gi.require_version('Adw', '1')" >/dev/null 2>&1; then
    echo "Нет GTK4/Libadwaita для Python. Установите:" >&2
    echo "  sudo apt install python3-gi gir1.2-gtk-4.0 gir1.2-adw-1 gir1.2-pango-1.0" >&2
    exit 1
fi

mkdir -p "$BIN_DIR" "$APPS_DIR" "$ICONS_DIR" "$LIB_DIR"

# Тот же список файлов, что и APP_FILES в src/installer.py.
for f in info.py main.py settings.py themes.py installer.py; do
    install -m 644 "$SRC_DIR/$f" "$LIB_DIR/$f"
done

cat > "$BIN_DIR/graphiten" <<LAUNCH
#!/usr/bin/env bash
exec python3 "$LIB_DIR/main.py" "\$@"
LAUNCH
chmod 755 "$BIN_DIR/graphiten"

install -m 644 "$APP_DIR/io.mogged.notes.desktop" "$APPS_DIR/io.mogged.notes.desktop"
install -m 644 "$APP_DIR/build/deb_build/io.mogged.notes.svg" \
    "$ICONS_DIR/io.mogged.notes.svg"

if command -v update-desktop-database >/dev/null 2>&1; then
    update-desktop-database "$APPS_DIR" >/dev/null 2>&1 || true
fi
if command -v gtk-update-icon-cache >/dev/null 2>&1; then
    gtk-update-icon-cache -q -t -f "$PREFIX/share/icons/hicolor" >/dev/null 2>&1 || true
fi

echo "Graphiten установлен:"
echo "  Команда:   $BIN_DIR/graphiten"
echo "  Меню:      $APPS_DIR/io.mogged.notes.desktop"
echo "  Заметки:   ~/.local/share/mogged_notes/"
echo "  Настройки: ~/.config/mogged_notes/settings.json"
