#!/usr/bin/env bash
# Сборка .deb пакета Graphiten.
# Использование: ./build_deb.sh
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
APP_SRC_DIR="$(cd "$SCRIPT_DIR/../../src" && pwd)"   # src/

PKG_NAME="graphiten"
# Версия берётся из единственного источника — src/info.py. Читаем строкой
# (без импорта и без подстановки пути в Python-код: путь с апострофом не
# ломает сборку).
VERSION="$(sed -n 's/^APP_VERSION = "\(.*\)"$/\1/p' "$APP_SRC_DIR/info.py" | head -1)"
if [ -z "$VERSION" ]; then
    echo "Ошибка: не удалось прочитать APP_VERSION из $APP_SRC_DIR/info.py" >&2
    exit 1
fi
ARCH="all"

BUILD_DIR="$SCRIPT_DIR/build"
ROOT="$BUILD_DIR/root"
DEBIAN_DIR="$ROOT/DEBIAN"
OUT_DIR="$SCRIPT_DIR"

echo "==> Очистка предыдущей сборки"
rm -rf "$BUILD_DIR"
mkdir -p "$DEBIAN_DIR" \
         "$ROOT/usr/bin" \
         "$ROOT/usr/share/applications" \
         "$ROOT/usr/share/icons/hicolor/scalable/apps" \
         "$ROOT/usr/share/graphiten"

echo "==> Копирование кода приложения"
for name in info.py settings.py themes.py installer.py main.py; do
    install -m 644 "$APP_SRC_DIR/$name" "$ROOT/usr/share/graphiten/$name"
done

echo "==> Копирование ярлыка, иконки и обёртки"
install -m 644 "$SCRIPT_DIR/io.graphiten.notes.desktop" "$ROOT/usr/share/applications/io.graphiten.notes.desktop"
install -m 644 "$SCRIPT_DIR/io.graphiten.notes.svg"     "$ROOT/usr/share/icons/hicolor/scalable/apps/io.graphiten.notes.svg"
install -m 755 "$SCRIPT_DIR/graphiten"               "$ROOT/usr/bin/graphiten"

echo "==> Метаданные и скрипты пакета"
install -m 644 "$SCRIPT_DIR/control"  "$DEBIAN_DIR/control"
sed -i "s/^Version:.*/Version: $VERSION/" "$DEBIAN_DIR/control"
install -m 755 "$SCRIPT_DIR/postinst" "$DEBIAN_DIR/postinst"
install -m 755 "$SCRIPT_DIR/prerm"    "$DEBIAN_DIR/prerm"

# Точный Installed-Size в КиБ
SIZE_KIB="$(du -sk "$ROOT" | cut -f1)"
sed -i "s/^Installed-Size:.*/Installed-Size: $SIZE_KIB/" "$DEBIAN_DIR/control"

echo "==> Сборка .deb"
DEB_FILE="$OUT_DIR/${PKG_NAME}_${VERSION}_${ARCH}.deb"
dpkg-deb --build --root-owner-group "$ROOT" "$DEB_FILE"

echo "Готово: $DEB_FILE"
