#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-only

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
SYSTEM_DATA_DIR = "/usr/share/graphiten"

APP_FILES = ("info.py", "settings.py", "themes.py", "installer.py", "main.py")

LAUNCHER = """#!/usr/bin/env bash
exec python3 {main} "$@"
"""


def _source_dir():
    return os.path.dirname(os.path.abspath(__file__))


def _system_install():
    return _source_dir() == SYSTEM_DATA_DIR


def _desktop_source():
    for candidate in (
        os.path.join(info.SYSTEM_APPS_DIR, info.APP_DESKTOP_NAME),
        os.path.join(os.path.dirname(_source_dir()), info.APP_DESKTOP_NAME),
    ):
        if os.path.exists(candidate):
            return candidate
    return None


def available():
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
    if _system_install():
        return False, "Системную установку удаляют пакетным менеджером"
    try:
        for path in (BIN_PATH, DESKTOP_PATH):
            if os.path.lexists(path):
                os.remove(path)
        if os.path.islink(DATA_DIR):
            os.unlink(DATA_DIR)
        elif os.path.isdir(DATA_DIR):
            shutil.rmtree(DATA_DIR)
        _refresh_caches()
        return True, "Graphiten удалён из меню приложений"
    except OSError as exc:
        return False, exc.strerror or str(exc) or type(exc).__name__


def _refresh_caches():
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
