#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-only

import os

from gi.repository import GLib

APP_ID = "io.graphiten.notes"
APP_NAME = "Graphiten"
APP_VERSION = "1.2.3"
APP_DESKTOP_NAME = APP_ID + ".desktop"

SYSTEM_APPS_DIR = "/usr/share/applications"

DATA_DIRNAME = "graphiten"
BACKUP_DIRNAME = "graphiten_notes"

MAX_TITLE = 37
MAX_SNIPPET = 60
AUTOSAVE_SECONDS = 5
PRINT_MARGIN = 40
FONT_FAMILY_MAX = 128
MARKDOWN_MAX_BYTES = 256 * 1024
MARKDOWN_MAX_TAGS = 800
EXPORT_NAME_MAX = 80

FONT_MIN, FONT_MAX = 10, 24
SIDEBAR_MIN, SIDEBAR_MAX = 160, 620
ANIMATION_MIN, ANIMATION_MAX = 100, 1000
SIDEBAR_WIDTH_DEFAULT = 315
EDITOR_MIN_WIDTH = 360

RENAME_DIALOG_WIDTH = 520
INFO_DIALOG_WIDTH = 546
RENAME_DIALOG_PADDING_V = 24
RENAME_DIALOG_PADDING_H = 22
RENAME_DIALOG_TOP_PADDING = 36
INFO_DIALOG_TOP_PADDING = 16
DIALOG_BUTTON_WIDTH = 112
DIALOG_BUTTON_HEIGHT = 36
INFO_COPY_BUTTON_SIZE = 34
INFO_VALUE_CHARS = 48
ANIM_DURATION_FACTOR = 1.5
ANIM_FRAME_MS = 16
EDITOR_MARGIN_INNER = 12
EDITOR_MARGIN_OUTER = 8
VIEWER_MARGIN_X = 24
VIEWER_MARGIN_Y = 16
VIEWER_DIALOG_WIDTH = 900
VIEWER_DIALOG_HEIGHT = 700

WINDOW_DEFAULT_WIDTH = 1000
WINDOW_DEFAULT_HEIGHT = 640
PREFS_WINDOW_WIDTH = 680
PREFS_WINDOW_HEIGHT = 640

PRINT_FG = (0.0, 0.0, 0.0)
PRINT_BG = (1.0, 1.0, 1.0)
LINE_HIGHLIGHT_FALLBACK = "rgba(128, 128, 128, 0.15)"

_notes_dir = None


def notes_dir():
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
