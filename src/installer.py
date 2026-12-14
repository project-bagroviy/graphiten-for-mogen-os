#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Установка в профиль пользователя: ~/.local (команда + пункт меню).

Отдельный установщик существует только для запуска из папки проекта
(`./run.sh`). В системной установке (deb в /usr/share) меню и команду даёт
пакет, и эта установка отключена — два установщика не должны спорить за один
и тот же файл ярлыка.

В C этот модуль не переносится: установку делает пакет (deb/meson install).
"""

import os
import shlex
import shutil
import subprocess

import info

PREFIX = os.path.join(os.path.expanduser("~"), ".local")
BIN_PATH = os.path.join(PREFIX, "bin", "graphiten")
DATA_DIR = os.path.join(PREFIX, "lib", "graphiten")
APPS_DIR = os.path.join(PREFIX, "share", "applications")
DESKTOP_PATH = os.path.join(APPS_DIR, info.APP_DESKTOP_NAME)
SYSTEM_DATA_DIR = "/usr/share/mogged-notes"

APP_FILES = ("info.py", "settings.py", "themes.py", "installer.py", "main.py")

# Обёртка запуска: путь к main.py экранируется shlex.quote(), чтобы путь
# с пробелами или кавычками не ломал скрипт.
LAUNCHER = """#!/usr/bin/env bash
exec python3 {main} "$@"
"""


def _source_dir():
    return os.path.dirname(os.path.abspath(__file__))


def _system_install():
    """True, если код запущен из системной установки (пакет deb)."""
    return _source_dir() == SYSTEM_DATA_DIR


def _desktop_source():
    """Готовый .desktop пакета — единственный источник ярлыка."""
    for candidate in (
        os.path.join(info.SYSTEM_APPS_DIR, info.APP_DESKTOP_NAME),
        os.path.join(os.path.dirname(_source_dir()), info.APP_DESKTOP_NAME),
    ):
        if os.path.exists(candidate):
            return candidate
    return None


def available():
    """Можно ли управлять установкой из приложения.

    Нужны ВСЕ файлы приложения: установка неполного набора дала бы
    неработающую команду. В системной установке (deb) установка из
    приложения отключена.
    """
    if _system_install():
        return False
    return all(
        os.path.exists(os.path.join(_source_dir(), name)) for name in APP_FILES
    )


def is_installed():
    return os.path.exists(BIN_PATH) and os.path.exists(DESKTOP_PATH)


def _write(path, content, mode=0o644):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as fh:
        fh.write(content)
    os.chmod(tmp, mode)
    os.replace(tmp, path)


def install():
    """Копирует приложение в ~/.local. Возвращает (ok, сообщение)."""
    if not available():
        return False, "Эта версия установлена системно, меню и команда у неё уже есть"
    try:
        source = _source_dir()
        desktop = _desktop_source()
        if desktop is None:
            return False, "не найден файл ярлыка приложения"
        os.makedirs(DATA_DIR, exist_ok=True)
        for name in APP_FILES:
            src = os.path.join(source, name)
            if not os.path.exists(src):
                return False, f"не найден файл приложения: {name}"
            shutil.copy2(src, os.path.join(DATA_DIR, name))
        main_path = os.path.join(DATA_DIR, "main.py")
        _write(BIN_PATH, LAUNCHER.format(main=shlex.quote(main_path)), 0o755)
        os.makedirs(APPS_DIR, exist_ok=True)
        shutil.copy2(desktop, DESKTOP_PATH)
        _refresh_caches()
        return True, "Graphiten установлен в меню приложений"
    except OSError as exc:
        return False, exc.strerror or str(exc) or type(exc).__name__


def uninstall():
    """Удаляет установленную копию, не трогая заметки и настройки."""
    if _system_install():
        return False, "Системную установку удаляют пакетным менеджером"
    try:
        for path in (BIN_PATH, DESKTOP_PATH):
            if os.path.lexists(path):
                os.remove(path)
        # Каталог данных — только настоящий каталог: симлинк (например,
        # в ~/.local/lib) не можно удалить через rmtree — отвязываем сам
        # симлинк, не трогая цель.
        if os.path.islink(DATA_DIR):
            os.unlink(DATA_DIR)
        elif os.path.isdir(DATA_DIR):
            shutil.rmtree(DATA_DIR)
        _refresh_caches()
        return True, "Graphiten удалён из меню приложений"
    except OSError as exc:
        return False, exc.strerror or str(exc) or type(exc).__name__


def _refresh_caches():
    """Обновление кэшей меню. Без оболочки: путь — аргумент, не команда."""
    desktop_db = shutil.which("update-desktop-database")
    if desktop_db:
        subprocess.run(
            [desktop_db, APPS_DIR],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            check=False,
        )


if __name__ == "__main__":
    ok, message = install()
    print(message)
    raise SystemExit(0 if ok else 1)
