#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Единый источник идентичности приложения и мест хранения данных.

В C этот модуль — один заголовок (`app-info.h`) с определёнными константами
`#define` и функцией `app_paths_get(AppPath)`. Никаких других мест, где
записаны APP_ID, имя папки заметок или путь к настройкам, быть не должно.
"""

import os

from gi.repository import GLib

# --- Идентичность -----------------------------------------------------------
APP_ID = "io.mogged.notes"
APP_NAME = "Graphiten"
APP_VERSION = "1.2.3"
APP_DESKTOP_NAME = APP_ID + ".desktop"

# Папка в XDG_DATA_HOME и XDG_CONFIG_HOME. Не переводить: это часть пути к
# данным пользователя, и переименование потеряет существующие заметки.
DATA_DIRNAME = "mogged_notes"
BACKUP_DIRNAME = "graphiten_notes"

# --- Пределы и размеры ------------------------------------------------------
MAX_TITLE = 37
MAX_SNIPPET = 60
AUTOSAVE_SECONDS = 5
PRINT_MARGIN = 40

FONT_MIN, FONT_MAX = 10, 24
SIDEBAR_MIN, SIDEBAR_MAX = 160, 620
ANIMATION_MIN, ANIMATION_MAX = 100, 1000

# Печатные документы: всегда чёрное на белом — PDF не зависит от темы.
PRINT_FG = (0.0, 0.0, 0.0)
PRINT_BG = (1.0, 1.0, 1.0)
MONO_FONT = "Monospace 11"

# --- Пути -------------------------------------------------------------------
_notes_dir = None


def notes_dir():
    """Папка заметок (создаётся в load_notes())."""
    global _notes_dir
    if _notes_dir is None:
        _notes_dir = os.path.join(GLib.get_user_data_dir(), DATA_DIRNAME)
    return _notes_dir


def settings_path():
    return os.path.join(GLib.get_user_config_dir(), DATA_DIRNAME, "settings.json")


def backup_dir():
    return os.path.join(GLib.get_user_cache_dir(), BACKUP_DIRNAME)


def shortcut_marker():
    return os.path.join(
        GLib.get_user_config_dir(), DATA_DIRNAME, ".desktop_shortcut_done"
    )
