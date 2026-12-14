#!/usr/bin/env bash
# Установка Graphiten в ~/.local (команда graphiten + пункт меню приложений).
#
# То же, что делает приложение из окна настроек («Установить в GNOME»);
# здесь — для установки без запуска. Файлы ярлыка и иконки берутся из
# папки проекта: ярлык — единственный (io.graphiten.notes.desktop в корне).
set -eu

APP_DIR="$(cd "$(dirname "$0")" && pwd)"
SRC_DIR="$APP_DIR/src"
PREFIX="${PREFIX:-$HOME/.local}"

BIN_DIR="$PREFIX/bin"
APPS_DIR="$PREFIX/share/applications"
ICONS_DIR="$PREFIX/share/icons/hicolor/scalable/apps"
LIB_DIR="$PREFIX/lib/graphiten"

# Проверка тех же библиотек, что требуются приложению при импорте
# (Gtk, Adw и PangoCairo — через него работает разметка и печать).
if ! python3 -c "import gi; gi.require_version('Gtk', '4.0'); gi.require_version('Adw', '1'); gi.require_version('PangoCairo', '1.0'); from gi.repository import Gtk, Adw, PangoCairo" >/dev/null 2>&1; then
    echo "Нет GTK4/Libadwaita/PangoCairo для Python. Установите:" >&2
    echo "  sudo apt install python3-gi gir1.2-gtk-4.0 gir1.2-adw-1 gir1.2-pango-1.0" >&2
    exit 1
fi

mkdir -p "$BIN_DIR" "$APPS_DIR" "$ICONS_DIR" "$LIB_DIR"

# Тот же список файлов, что и APP_FILES в src/installer.py.
for f in info.py main.py settings.py themes.py installer.py; do
    install -m 644 "$SRC_DIR/$f" "$LIB_DIR/$f"
done

# Путь экранируется %q: кавычки/пробелы в PREFIX не ломают обёртку.
printf '#!/usr/bin/env bash\nexec python3 %q "$@"\n' "$LIB_DIR/main.py" > "$BIN_DIR/graphiten"
chmod 755 "$BIN_DIR/graphiten"

install -m 644 "$APP_DIR/io.graphiten.notes.desktop" "$APPS_DIR/io.graphiten.notes.desktop"
install -m 644 "$APP_DIR/build/deb_build/io.graphiten.notes.svg" \
    "$ICONS_DIR/io.graphiten.notes.svg"

if command -v update-desktop-database >/dev/null 2>&1; then
    update-desktop-database "$APPS_DIR" >/dev/null 2>&1 || true
fi
if command -v gtk-update-icon-cache >/dev/null 2>&1; then
    gtk-update-icon-cache -q -t -f "$PREFIX/share/icons/hicolor" >/dev/null 2>&1 || true
fi

echo "Graphiten установлен:"
echo "  Команда:   $BIN_DIR/graphiten"
echo "  Меню:      $APPS_DIR/io.graphiten.notes.desktop"
echo "  Заметки:   ~/.local/share/graphiten/"
echo "  Настройки: ~/.config/graphiten/settings.json"
